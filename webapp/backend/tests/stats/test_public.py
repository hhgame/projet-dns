from unittest.mock import MagicMock, Mock

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.main import create_app
from app.stats import routes

PATH = "/api/public/stats"
COUNTS = {"total", "allowed", "blocked", "active_lists", "total_domains"}


@pytest.fixture
def client(local_config, monkeypatch):
    app = create_app()
    with TestClient(app) as http:
        # Conserver le vrai cycle de vie, remplacer uniquement l'emprunt SQL.
        monkeypatch.setattr(app.state.pool, "connection", MagicMock())
        yield http


@pytest.fixture
def counts(monkeypatch):
    row = dict(total=2000, allowed=1750, blocked=250, active_lists=4, total_domains=64200)
    monkeypatch.setattr(routes, "read_public_counts", lambda connection: row)
    return row


@pytest.mark.parametrize(
    ("allowed", "blocked", "percent"),
    [
        (1750, 250, 12.5),
        (0, 0, None),
        (10, 0, 0),
        (0, 10, 100),
        (2, 1, 33.33),
        (1, 2, 66.67),
        (31, 1, 3.13),  # 3,125 % exactement
        (2499, 1, 0.04),
    ],
)
def test_public_contract(client, counts, allowed, blocked, percent):
    counts.update(total=allowed + blocked, allowed=allowed, blocked=blocked)
    response = client.get(PATH)
    assert response.status_code == 200
    assert "authorization" not in response.request.headers
    assert response.headers["cache-control"] == "no-store"
    expected = counts.copy()
    if percent is not None:
        expected["block_rate"] = percent
    data = response.json()
    assert data == expected
    assert all(type(data[key]) is int for key in COUNTS)
    if percent is not None:
        assert type(data["block_rate"]) in (int, float)


@pytest.mark.parametrize(
    "invalid",
    [
        {"total": 1999},
        {"blocked": -1},
        {"allowed": True},
        {"total_domains": "64200"},
        {"active_lists": 1.5},
        {"total_domains": 2**53},
        {"client_ip": "private-marker", "logs": ["private-marker"]},
    ],
)
def test_invalid_or_private_data_fails_closed(client, counts, caplog, invalid):
    counts.update(invalid)
    response = client.get(PATH)
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"detail": "Erreur interne"}
    assert "private-marker" not in caplog.text


@pytest.mark.parametrize(
    ("error", "status"),
    [(psycopg.OperationalError, 503), (PoolTimeout, 503), (RuntimeError, 500)],
)
def test_generic_errors(client, monkeypatch, caplog, error, status):
    monkeypatch.setattr(routes, "read_public_counts", Mock(side_effect=error("private-marker")))
    response = client.get(PATH)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"detail": "Service indisponible" if status == 503 else "Erreur interne"}
    assert "private-marker" not in caplog.text


def test_unavailable_database(local_config):
    with TestClient(create_app()) as http:
        response = http.get(PATH)
        assert response.status_code == 503
        assert response.json() == {"detail": "Service indisponible"}
        assert response.headers["cache-control"] == "no-store"
        assert http.get("/api/health/live").status_code == 200


def test_openapi_contract(client):
    spec = client.get("/api/openapi.json").json()
    operation = spec["paths"][PATH]["get"]
    assert not operation.get("security")
    assert not operation.get("parameters")
    assert "requestBody" not in operation
    assert set(operation["responses"]) == {"200", "500", "503"}
    schema = spec["components"]["schemas"]["PublicStats"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == COUNTS
    assert set(schema["properties"]) == COUNTS | {"block_rate"}
    rate = schema["properties"]["block_rate"]
    assert (rate["type"], rate["minimum"], rate["maximum"]) == ("number", 0, 100)
