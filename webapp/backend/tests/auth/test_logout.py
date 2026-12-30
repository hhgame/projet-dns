import hashlib
import secrets
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.auth import sessions
from app.auth.dependencies import get_current_admin
from app.main import create_app

PATH = "/api/auth/logout"


@pytest.fixture
def client(local_config, monkeypatch):
    with TestClient(create_app()) as http:
        acquire = MagicMock()
        acquire.return_value.__enter__.return_value.info.user = "dns_backend"
        monkeypatch.setattr(http.app.state.pool, "connection", acquire)
        yield http


def assert_unauthorized(response):
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"detail": "Session invalide."}


@pytest.mark.parametrize("header", [
    None, "", "Basic invalid", "Bearer", "Bearer ", "Bearer too-short",
    "Bearer " + "x" * 44, "Bearer " + "x" * 42 + "!", "Bearer " + "x" * 43 + " extra",
])
def test_invalid_bearer_never_queries_database(client, header):
    headers = {} if header is None else {"Authorization": header}
    assert_unauthorized(client.post(PATH, headers=headers))
    client.app.state.pool.connection.assert_not_called()


def test_ambiguous_authorization_rejected(client):
    headers = [("Authorization", "Bearer " + secrets.token_urlsafe(32)) for _ in range(2)]
    assert_unauthorized(client.post(PATH, headers=headers))
    client.app.state.pool.connection.assert_not_called()


def test_login_validation_is_scoped_to_login(client):
    for path, status in (("/api/auth/login", 422), (PATH, 401)):
        result = client.post(path, content=b"{", headers={"Content-Type": "application/json"})
        assert result.status_code == status
        if status == 401:
            assert_unauthorized(result)
        else:
            assert result.json() == {"detail": "Corps de connexion invalide."}
            assert "www-authenticate" not in result.headers


def test_single_conditional_update_and_no_body(client, caplog):
    token = secrets.token_urlsafe(32)
    acquire = client.app.state.pool.connection
    execute = acquire.return_value.__enter__.return_value.execute
    execute.return_value.rowcount = 1
    result = client.post(PATH, headers={"Authorization": "Bearer " + token})
    assert result.status_code == 204
    assert result.content == b""
    assert "content-type" not in result.headers
    assert result.headers["cache-control"] == "no-store"
    assert acquire.call_count == execute.call_count == 1
    assert execute.call_args.args[0].strip().startswith("UPDATE auth.admin_sessions")
    if token in caplog.text:
        pytest.fail("Jeton journalisé", pytrace=False)


@pytest.mark.parametrize(("exception", "status"), [
    (psycopg.OperationalError, 503), (PoolTimeout, 503),
    (psycopg.DatabaseError, 500), (RuntimeError, 500),
])
def test_logout_errors_are_confidential(client, caplog, exception, status):
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    client.app.state.pool.connection.side_effect = exception(f"private-sql {token} {digest}")
    response = client.post(PATH, headers={"Authorization": "Bearer " + token})
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    diagnostic = response.text + str(response.headers) + caplog.text
    if any(value in diagnostic for value in (token, digest, "private-sql", "Traceback")):
        pytest.fail("Information sensible divulguée", pytrace=False)
    assert response.json() == {"detail": "Service indisponible" if status == 503 else "Erreur interne"}


def test_protected_operation_checks_identity_once(protected_app, monkeypatch):
    identity = sessions.AdminIdentity(42, "operator")
    verify = Mock(return_value=identity)
    monkeypatch.setattr(sessions, "verify_session", verify)
    protected_app.state.pool = Mock()
    with TestClient(protected_app) as http:
        result = http.get("/protected", headers={"Authorization": "Bearer " + secrets.token_urlsafe(32)})
        assert result.status_code == 200 and result.json() == {"role": "ADMIN"}
        assert verify.call_count == 1
        protected_app.state.business.assert_called_once_with(identity)
        assert protected_app.openapi()["paths"]["/protected"]["get"]["security"] == [{"HTTPBearer": []}]


def test_missing_invalid_or_unavailable_session_stops_business(protected_app, monkeypatch):
    protected_app.state.pool = Mock()
    verify = Mock(return_value=None)
    monkeypatch.setattr(sessions, "verify_session", verify)
    headers = {"Authorization": "Bearer " + secrets.token_urlsafe(32)}
    with TestClient(protected_app) as http:
        assert_unauthorized(http.get("/protected"))
        verify.assert_not_called()
        assert_unauthorized(http.get("/protected", headers=headers))
        verify.side_effect = sessions.SessionUnavailable()
        result = http.get("/protected", headers=headers)
        assert result.status_code == 503
        assert result.headers["cache-control"] == "no-store"
    protected_app.state.business.assert_not_called()


@pytest.mark.parametrize("role", ["READER", "admin"])
def test_role_must_be_exactly_admin(protected_app, role):
    protected_app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role=role)
    with TestClient(protected_app) as http:
        response = http.get("/protected")
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
        assert "www-authenticate" not in response.headers
    protected_app.state.business.assert_not_called()


def test_logout_and_admin_operations_require_bearer(client):
    spec = client.get("/api/openapi.json").json()
    assert not spec.get("security")
    scheme = spec["components"]["securitySchemes"]["HTTPBearer"]
    assert (scheme["type"], scheme["scheme"]) == ("http", "bearer")
    expected = {
        "/api/health/live": {"get"}, "/api/health/ready": {"get"}, "/api/public/stats": {"get"},
        "/api/me/activity": {"get"},
        "/api/auth/login": {"post"}, PATH: {"post"},
        "/api/admin/stats": {"get"}, "/api/admin/logs": {"get"},
        "/api/admin/lists": {"get", "post"}, "/api/admin/lists/{id}": {"patch", "delete"},
        "/api/admin/lists/{id}/domains": {"get", "post"},
        "/api/admin/lists/{id}/domains/{domain_id}": {"delete"},
        "/api/admin/lists/{id}/import/preview": {"post"},
        "/api/admin/lists/{id}/import": {"post"},
        "/api/admin/clients": {"get", "post"},
        "/api/admin/clients/{id}": {"patch", "delete"},
        "/api/admin/groups": {"get", "post"},
        "/api/admin/groups/{id}": {"patch", "delete"},
        "/api/admin/groups/{group_id}/lists": {"get"},
        "/api/admin/groups/{group_id}/lists/{list_id}": {"put", "delete"},
        "/api/admin/exceptions": {"get", "post"},
        "/api/admin/exceptions/{id}": {"patch", "delete"},
    }
    assert set(spec["paths"]) == set(expected)
    for path, methods in expected.items():
        assert set(spec["paths"][path]) == methods
        for method in methods:
            protected = path == PATH or path.startswith("/api/admin/")
            expected_security = [{"HTTPBearer": []}] if protected else []
            assert spec["paths"][path][method].get("security", []) == expected_security
    operation = spec["paths"][PATH]["post"]
    assert "requestBody" not in operation
    assert not operation.get("parameters")
    assert set(operation["responses"]) == {"204", "401", "500", "503"}
    assert "content" not in operation["responses"]["204"]
    assert "WWW-Authenticate" in operation["responses"]["401"]["headers"]
