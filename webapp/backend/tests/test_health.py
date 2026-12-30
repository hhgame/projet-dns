from time import monotonic
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

from app.main import create_app

pytestmark = pytest.mark.usefixtures("local_config")


def test_start_live_without_database_and_close(monkeypatch):
    app = create_app()
    with TestClient(app) as client:
        assert not app.state.pool.closed
        acquire = MagicMock()
        monkeypatch.setattr(app.state.pool, "connection", acquire)
        response = client.get("/api/health/live")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        acquire.assert_not_called()
    assert app.state.pool.closed


def test_unreachable_database(caplog):
    with TestClient(create_app()) as client:
        start = monotonic()
        response = client.get("/api/health/ready")
        assert monotonic() - start < 7
        assert response.status_code == 503
        assert response.json() == {"detail": "Service indisponible"}
        assert client.get("/api/health/live").status_code == 200
    assert "fake-test-marker" not in caplog.text
    assert "127.0.0.1" not in caplog.text


def test_probe_returns_connection(monkeypatch):
    app = create_app()
    with TestClient(app) as client:
        context = MagicMock()
        monkeypatch.setattr(app.state.pool, "connection", lambda: context)
        response = client.get("/api/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
        context.__enter__.return_value.execute.assert_called_once_with("SELECT 1")
        context.__exit__.assert_called_once_with(None, None, None)


@pytest.mark.parametrize(
    ("exception", "status"),
    [
        (psycopg.OperationalError, 503),
        (PoolTimeout, 503),
        (PoolClosed, 503),
        (TooManyRequests, 503),
        (RuntimeError, 500),
    ],
)
def test_errors_are_sanitized(monkeypatch, caplog, exception, status):
    app = create_app()
    with TestClient(app) as client:
        failure = MagicMock(side_effect=exception("private-diagnostic"))
        monkeypatch.setattr(app.state.pool, "connection", failure)
        response = client.get("/api/health/ready")
        assert response.status_code == status
        assert "private-diagnostic" not in response.text + caplog.text
        assert "fake-test-marker" not in response.text + caplog.text
        assert "Traceback" not in response.text


def test_openapi_development():
    with TestClient(create_app()) as client:
        assert client.get("/api/docs").status_code == 200
        schema = client.get("/api/openapi.json").json()
        assert set(schema["paths"]) == {
            "/api/health/live", "/api/health/ready", "/api/public/stats",
            "/api/me/activity",
            "/api/auth/login", "/api/auth/logout",
            "/api/admin/stats", "/api/admin/logs",
            "/api/admin/lists", "/api/admin/lists/{id}",
            "/api/admin/lists/{id}/domains", "/api/admin/lists/{id}/domains/{domain_id}",
            "/api/admin/lists/{id}/import/preview",
            "/api/admin/lists/{id}/import",
            "/api/admin/clients",
            "/api/admin/clients/{id}",
            "/api/admin/groups",
            "/api/admin/groups/{id}",
            "/api/admin/groups/{group_id}/lists",
            "/api/admin/groups/{group_id}/lists/{list_id}",
            "/api/admin/exceptions",
            "/api/admin/exceptions/{id}",
        }
        assert "503" in schema["paths"]["/api/health/ready"]["get"]["responses"]


def test_production_defaults(monkeypatch):
    monkeypatch.delenv("APP_ENV")
    with TestClient(create_app()) as client:
        for path in ["/api/docs", "/api/openapi.json", "/docs", "/openapi.json", "/redoc"]:
            assert client.get(path).status_code == 404
        response = client.get("/api/health/live", headers={"Origin": "https://example.org"})
        assert "access-control-allow-origin" not in response.headers
