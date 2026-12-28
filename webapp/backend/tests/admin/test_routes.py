import secrets
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.admin import routes
from app.admin.schema import LogsPage
from app.auth import sessions
from app.auth.dependencies import get_current_admin
from app.main import create_app

STATS = "/api/admin/stats"
LOGS = "/api/admin/logs"
PAGE = {"limit": 10, "offset": 0, "order": "desc"}
ADMIN = sessions.AdminIdentity(1, "operator")


@pytest.fixture
def client(local_config, monkeypatch):
    with TestClient(create_app()) as http:
        monkeypatch.setattr(http.app.state.pool, "connection", MagicMock())
        yield http


@pytest.mark.parametrize("path", [STATS, LOGS])
@pytest.mark.parametrize("reason", ["missing", "malformed", "unknown", "role", "unavailable"])
def test_refusal_precedes_query_validation_and_read(client, monkeypatch, path, reason):
    headers = {"Authorization": "Bearer " + secrets.token_urlsafe(32)}
    status = 401
    if reason == "missing":
        headers.clear()
    elif reason == "malformed":
        headers["Authorization"] = "Basic invalid"
    elif reason == "unknown":
        monkeypatch.setattr(sessions, "verify_session", Mock(return_value=None))
    elif reason == "role":
        client.app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role="READER")
        status = 403
    else:
        monkeypatch.setattr(sessions, "verify_session", Mock(side_effect=sessions.SessionUnavailable))
        status = 503
    for params in ([PAGE, {}] if path == LOGS else [{}]):
        response = client.get(path, headers=headers, params=params)
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
        if status == 401:
            assert response.headers["www-authenticate"] == "Bearer"
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("path,params", [
    (STATS, {"ip": "192.0.2.1"}), (LOGS, {}),
    (LOGS, {**PAGE, "limit": 11}), (LOGS, {**PAGE, "offset": -1}),
    (LOGS, {**PAGE, "order": "invalid"}), (LOGS, {**PAGE, "action": "allow"}),
    (LOGS, {**PAGE, "from": "2026-01-01T10:00:00+02:00"}),
    (LOGS, {**PAGE, "from": "2026-01-01T10:00:00Z", "to": "2026-01-01T09:00:00Z"}),
    (LOGS, {**PAGE, "domain": ["first.example", "other.example"]}),
    (LOGS, {**PAGE, "unexpected": "private.example"}),
])
def test_invalid_parameters_are_private(client, path, params):
    client.app.dependency_overrides[get_current_admin] = lambda: ADMIN
    response = client.get(path, params=params)
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    client.app.state.pool.connection.assert_not_called()


def test_each_page_requires_one_verification(client, monkeypatch):
    verify = Mock(return_value=ADMIN)
    monkeypatch.setattr(sessions, "verify_session", verify)
    reader = Mock(return_value=LogsPage(total=0, items=[]))
    monkeypatch.setattr(routes, "read_logs", reader)
    headers = {"Authorization": "Bearer " + secrets.token_urlsafe(32)}
    params = {**PAGE, "from": "2026-01-01T00:00:00.000Z"}
    for _ in range(2):
        response = client.get(LOGS, params=params, headers=headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
    assert verify.call_count == reader.call_count == 2
    assert reader.call_args.args[1].from_.year == 2026


@pytest.mark.parametrize("path,reader", [(STATS, "read_dashboard"), (LOGS, "read_logs")])
@pytest.mark.parametrize("error,status", [
    (PoolTimeout, 503), (psycopg.OperationalError, 503),
    (psycopg.ProgrammingError, 500), (RuntimeError, 500),
])
def test_read_failure_is_private(client, monkeypatch, caplog, path, reader, error, status):
    token = secrets.token_urlsafe(32)
    marker = "sql-private-marker"
    monkeypatch.setattr(sessions, "verify_session", Mock(return_value=ADMIN))
    monkeypatch.setattr(routes, reader, Mock(side_effect=error(f"{marker} {token}")))
    response = client.get(path, params=PAGE if path == LOGS else {},
                          headers={"Authorization": "Bearer " + token})
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"detail": "Erreur interne" if status == 500 else "Service indisponible"}
    if marker in caplog.text or token in caplog.text:
        pytest.fail("Diagnostic divulgué", pytrace=False)


def test_admin_openapi(client):
    paths = client.app.openapi()["paths"]
    for path, model in ((STATS, "AdminStats"), (LOGS, "LogsPage")):
        operation = paths[path]["get"]
        assert "requestBody" not in operation
        assert set(operation["responses"]) == {"200", "401", "403", "422", "500", "503"}
        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema["$ref"] == f"#/components/schemas/{model}"
    params = paths[LOGS]["get"]["parameters"]
    assert {p["name"] for p in params if p["required"]} == set(PAGE)
    assert {p["name"] for p in params if not p["required"]} == {
        "ip", "domain", "group_name", "action", "from", "to",
    }
