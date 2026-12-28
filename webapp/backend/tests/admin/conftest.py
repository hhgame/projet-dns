import secrets
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_admin
from app.auth.sessions import AdminIdentity
from app.main import create_app
from tests.auth.postgres_cli import run_cli
from tests.auth.postgres_http import running_api
from tests.postgres_roles import copy_for_writes


@pytest.fixture
def client(local_config, monkeypatch):
    with TestClient(create_app()) as http:
        monkeypatch.setattr(http.app.state.pool, "connection", MagicMock())
        yield http


@pytest.fixture
def admin(client):
    client.app.dependency_overrides[get_current_admin] = lambda: AdminIdentity(1, "operator")
    return client


@pytest.fixture
def api():
    database = copy_for_writes("stats_test")
    password = secrets.token_urlsafe()
    code, _ = run_cli(database, "operator", password, password)
    assert code == 0
    private = [password, "$argon2", "Traceback", "192.0.2.17", "secret.example", "query_logs"]
    with running_api(database, private) as client:
        login = client.post("auth/login", json={"username": "operator", "password": password})
        assert login.status_code == 200
        token = login.json()["access_token"]
        private.append(token)
        yield client, database, {"Authorization": "Bearer " + token}
