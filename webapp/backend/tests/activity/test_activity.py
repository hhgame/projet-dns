"""Contrat public et décision d'accès avant tout emprunt SQL."""

import asyncio
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout
from starlette.requests import ClientDisconnect

from app.activity import routes
from app.activity.schema import PersonalActivity
from app.main import create_app

PATH = "/api/me/activity"
IP = "192.0.2.17"
DENIED = {"detail": "Activité personnelle indisponible."}
pytestmark = pytest.mark.usefixtures("local_config")


@pytest.fixture
def direct(monkeypatch):
    monkeypatch.setenv("ACTIVITY_MODE", "direct")
    monkeypatch.setenv("ACTIVITY_DIRECT_IPS", IP + ", 2001:db8::2")


@pytest.fixture
def proxied(monkeypatch):
    monkeypatch.setenv("ACTIVITY_MODE", "proxy")
    monkeypatch.setenv("ACTIVITY_PROXY_IPS", "172.30.0.2")
    monkeypatch.setenv("ACTIVITY_DIRECT_IPS", IP)


def assert_denied(response):
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == DENIED


@pytest.mark.parametrize("env", ["development", "production"])
@pytest.mark.parametrize("mode,addresses", [(None, None), ("disabled", IP), ("direct", None)])
def test_closed_by_default(monkeypatch, env, mode, addresses):
    monkeypatch.setenv("APP_ENV", env)
    if mode:
        monkeypatch.setenv("ACTIVITY_MODE", mode)
    if addresses:
        monkeypatch.setenv("ACTIVITY_DIRECT_IPS", addresses)
    with TestClient(create_app(), client=(IP, 1234)) as client:
        client.app.state.pool.connection = MagicMock()
        assert_denied(client.get(PATH, headers={"Authorization": "Bearer ignored"}))
        client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("value", ["*", "192.0.2.0/24", "192.0.2.1:42", "host", "fe80::1%1", "192.0.2.3,"])
def test_no_broad_or_ambiguous_configuration(monkeypatch, value):
    monkeypatch.setenv("ACTIVITY_DIRECT_IPS", value)
    with pytest.raises(RuntimeError) as error:
        create_app()
    assert str(error.value) == "Configuration invalide pour ACTIVITY_DIRECT_IPS"


@pytest.mark.parametrize("peer", [
    None, ("", 1), ("testclient", 1), ("192.0.2.017", 1), ("2001:db8::2%4", 1),
    (IP, 0), ("172.19.0.1", 1), ("10.0.0.2", 1), ("192.0.2.18", 1), ("::ffff:192.0.2.17", 1),
])
def test_unverified_source(direct, peer):
    with TestClient(create_app(), client=peer) as client:
        client.app.state.pool.connection = MagicMock()
        assert_denied(client.get(PATH))
        client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("host", [
    "127.0.0.1", "::1", "::ffff:127.0.0.1", "0.0.0.0", "::", "169.254.1.1", "fe80::1", "224.0.0.1", "ff02::1",
])
def test_invalid_even_if_configured(direct, monkeypatch, host):
    monkeypatch.setenv("ACTIVITY_DIRECT_IPS", host)
    with TestClient(create_app(), client=(host, 1234)) as client:
        client.app.state.pool.connection = MagicMock()
        assert_denied(client.get(PATH))
        client.app.state.pool.connection.assert_not_called()


@pytest.fixture
def client(direct):
    with TestClient(create_app(), client=(IP, 1234)) as http:
        http.app.state.pool.connection = MagicMock()
        yield http


@pytest.mark.parametrize("name", ["X-Forwarded-For", "X-Real-IP", "Forwarded", "Via", "X-Forwarded-Proto"])
def test_no_forwarding_headers(client, name):
    assert_denied(client.get(PATH, headers={name: "2001:db8::2"}))
    client.app.state.pool.connection.assert_not_called()


def test_trusted_proxy_source_is_accepted(proxied, monkeypatch):
    expected = PersonalActivity(
        client_ip=IP,
        group_name="Default",
        group_mode="blacklist",
        total=0,
        allowed=0,
        blocked=0,
        logs=[],
    )
    monkeypatch.setattr(routes, "read_activity", lambda connection, source: expected)
    with TestClient(create_app(), client=("172.30.0.2", 443)) as client:
        client.app.state.pool.connection = MagicMock()
        response = client.get(
            PATH,
            headers={
                "X-Forwarded-For": IP,
                "X-Real-IP": IP,
                "X-Forwarded-Proto": "https",
            },
        )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["client_ip"] == IP


def test_untrusted_peer_cannot_spoof_an_allowed_source(proxied):
    with TestClient(create_app(), client=(IP, 1234)) as client:
        client.app.state.pool.connection = MagicMock()
        response = client.get(
            PATH,
            headers={
                "X-Forwarded-For": IP,
                "X-Real-IP": IP,
                "X-Forwarded-Proto": "https",
            },
        )
        assert_denied(response)
        client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Forwarded-For": "192.0.2.17, 192.0.2.18", "X-Real-IP": IP, "X-Forwarded-Proto": "https"},
        {"X-Forwarded-For": IP, "X-Real-IP": "192.0.2.18", "X-Forwarded-Proto": "https"},
        {"X-Forwarded-For": IP, "X-Real-IP": IP, "X-Forwarded-Proto": "http"},
        {
            "X-Forwarded-For": IP,
            "X-Real-IP": IP,
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "forged.example",
        },
        {"X-Forwarded-For": IP, "X-Real-IP": IP, "X-Forwarded-Proto": "https", "Via": "proxy"},
    ],
)
def test_invalid_proxy_headers_fail_closed(proxied, headers):
    with TestClient(create_app(), client=("172.30.0.2", 443)) as client:
        client.app.state.pool.connection = MagicMock()
        assert_denied(client.get(PATH, headers=headers))
        client.app.state.pool.connection.assert_not_called()


def test_no_query_or_body(client, caplog):
    for query in ("ip=192.0.2.9", "client_ip=192.0.2.9", "offset=0&limit=10", "page=1", "unknown", "ip="):
        response = client.get(PATH + "?" + query)
        assert response.status_code == 422
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"detail": "Paramètres invalides."}
    for body in (b"{}", b" ", iter([b'{"ip":', b'"192.0.2.9"}'])):
        response = client.request("GET", PATH, content=body)
        assert response.status_code == 422
        assert response.json() == {"detail": "Paramètres invalides."}
        assert response.headers["cache-control"] == "no-store"
    client.app.state.pool.connection.assert_not_called()
    assert "192.0.2.9" not in caplog.text


def test_source_denied_before_body_or_parameters(client, monkeypatch):
    def unexpected_stream(request):
        pytest.fail("Lecture du corps avant autorisation")

    monkeypatch.setattr(Request, "stream", unexpected_stream)
    assert_denied(client.get(PATH, headers={"Forwarded": "for=192.0.2.18"}))
    client.app.state.activity_sources = frozenset()
    assert_denied(client.get(PATH))
    assert_denied(client.get(PATH + "?ip=192.0.2.18", headers={"Content-Length": "10"}))
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("headers", [
    {"Content-Length": "1"}, {"Transfer-Encoding": "chunked"},
    [("Content-Length", "0"), ("Content-Length", "1")],
])
def test_announced_body_rejected_without_receiving(client, monkeypatch, headers):
    def unexpected_stream(request):
        pytest.fail("Attente du corps annoncé")

    monkeypatch.setattr(Request, "stream", unexpected_stream)
    response = client.get(PATH, headers=headers)
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("case", ["disconnect", "timeout", "unexpected_body"])
def test_incomplete_or_undeclared_body(client, monkeypatch, caplog, case):
    async def stream(request):
        if case == "disconnect":
            raise ClientDisconnect("private.example")
        if case == "timeout":
            await asyncio.sleep(0)
            pytest.fail("Le délai devait interrompre la réception")
        yield b"private.example"

    def expire_immediately(seconds):
        assert seconds == 1
        return asyncio.timeout(0)

    monkeypatch.setattr(Request, "stream", stream)
    if case == "timeout":
        monkeypatch.setattr(routes, "timeout", expire_immediately)
    response = client.get(PATH, headers={"Content-Length": "0"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    assert "private.example" not in caplog.text + response.text
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("error,status", [
    (psycopg.OperationalError, 503), (psycopg.InterfaceError, 503), (PoolTimeout, 503),
    (psycopg.ProgrammingError, 500), (RuntimeError, 500),
])
def test_generic_errors(client, error, status, caplog):
    client.app.state.pool.connection.side_effect = error("private.example 192.0.2.17 SELECT query_logs")
    response = client.get(PATH)
    assert response.status_code == status
    assert response.json() == {"detail": "Service indisponible" if status == 503 else "Erreur interne"}
    assert response.headers["cache-control"] == "no-store"
    for marker in ("private.example", IP, "SELECT", "query_logs", "Traceback"):
        assert marker not in response.text + caplog.text


def test_unavailable_database(direct):
    with TestClient(create_app(), client=(IP, 1234)) as client:
        response = client.get(PATH)
        assert response.status_code == 503
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"detail": "Service indisponible"}


def test_activity_openapi(client):
    spec = client.app.openapi()
    operation = spec["paths"][PATH]["get"]
    assert not operation.get("security") and not operation.get("parameters")
    assert "requestBody" not in operation
    assert set(operation["responses"]) == {"200", "403", "422", "500", "503"}
    schemas = spec["components"]["schemas"]
    profile = schemas["PersonalActivity"]
    required = {"client_ip", "group_name", "group_mode", "total", "allowed", "blocked", "logs"}
    assert set(profile["required"]) == required
    assert set(profile["properties"]) == required | {"block_rate"}
    assert profile["properties"]["logs"]["maxItems"] == 100
    assert not profile["additionalProperties"]
    entry = schemas["ActivityEntry"]
    assert set(entry["properties"]) == set(entry["required"]) == {"timestamp", "domain", "qtype", "action"}
    assert not entry["additionalProperties"]


def test_activity_openapi_json_errors(client):
    spec = client.app.openapi()
    responses = spec["paths"][PATH]["get"]["responses"]
    for status in ("403", "422", "500", "503"):
        schema = responses[status]["content"]["application/json"]["schema"]
        assert schema == {"$ref": "#/components/schemas/AuthError"}
    error = spec["components"]["schemas"]["AuthError"]
    assert set(error["properties"]) == set(error["required"]) == {"detail"}
    assert error["properties"]["detail"]["type"] == "string"
    assert not error["additionalProperties"]
