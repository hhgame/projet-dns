import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import psycopg
import pytest
from fastapi import HTTPException

from app.admin.routes import MAX_CONFIGURATION_JSON, ConfigurationRequest
from app.auth.dependencies import get_current_admin

from tests.admin.operations import OPERATIONS

BASE = "/api/admin"


def test_configuration_openapi(client):
    spec = client.app.openapi()
    paths = spec["paths"]
    for resource in ("exceptions", "groups", "clients"):
        patch = paths[f"{BASE}/{resource}/{{id}}"]["patch"]
        schema = patch["requestBody"]["content"]["application/json"]["schema"]
        assert schema["minProperties"] == 1 and "minLength" not in schema
        fields = spec["components"]["schemas"][schema["$ref"].split("/")[-1]]
        assert fields["additionalProperties"] is False and not fields.get("required")
    for methods in paths.values():
        for operation in methods.values():
            for param in operation.get("parameters", []):
                if param["in"] == "path":
                    assert param["schema"]["exclusiveMinimum"] == 0
                    assert param["schema"]["maximum"] == 2**53 - 1


@pytest.mark.parametrize("method,path", OPERATIONS)
def test_authorization_and_strict_request(client, method, path):
    url = f"{BASE}/{path}"
    assert client.request(method, url).status_code == 401
    client.app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role="USER")
    assert client.request(method, url).status_code == 403
    client.app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role="ADMIN")
    for target, body in [(url + "?unexpected=1", {}), (url, {"id": 2}), (url, {})]:
        response = client.request(method, target, json=body)
        assert response.status_code == 422
        assert response.headers["cache-control"] == "no-store"
    if "/1" in path:
        for bad in ("0", "-1", "1.5", str(2**53)):
            assert client.request(method, url.replace("/1", "/" + bad)).status_code == 422
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("error,status", [(psycopg.OperationalError, 503), (psycopg.ProgrammingError, 500)])
def test_config_errors(admin, caplog, error, status):
    admin.app.state.pool.connection.side_effect = error("private-diagnostic")
    bodies = {
        "clients": {"ip_address": "192.0.2.1", "group_id": 1},
        "groups": {"name": "Campus", "mode": "blacklist"},
        "exceptions": {"domain": "secret.example", "list_id": None},
    }
    for method, path in OPERATIONS:
        kwargs = {"json": bodies[path.split("/")[0]]} if method in ("POST", "PATCH") else {}
        response = admin.request(method, f"{BASE}/{path}", **kwargs)
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
        for marker in ("private-diagnostic", "192.0.2.1", "secret.example"):
            assert marker not in response.text + caplog.text


def test_group_input(admin):
    fields = {"name": "Campus", "mode": "blacklist"}
    for patch in ({"lists": []}, {"is_default": False}, {"mode": "other"}, {"name": " \ufeff"}, {"name": 1}):
        assert admin.post(BASE + "/groups", json=fields | patch).status_code == 422
    for change in ({"name": None}, {"mode": None}, {"is_default": "true"}, {"is_default": 1}, {"lists": []}):
        assert admin.patch(BASE + "/groups/1", json=change).status_code == 422
    for link in ("1/lists/0", "1/lists/-1", "1/lists/9007199254740992", "abc/lists/1"):
        assert admin.put(BASE + "/groups/" + link).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


def test_new_group_name_limits(admin):
    for name in ("😀" * 256, "A\x01B", "A\tB", "A\nB", "\x1cName", "Name\x7f"):
        response = admin.post(BASE + "/groups", json={"name": name, "mode": "blacklist"})
        assert response.status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("method,path,body", [
    ("POST", "exceptions", '{"domain":"secret.example","list_id":1,"list_id":null}'),
    ("PATCH", "exceptions/1", r'{"list_id":null,"list_\u0069d":2}'),
    ("POST", "clients", '{"ip_address":"192.0.2.17","group_id":1,"group_id":2}'),
    ("PATCH", "groups/1", '{"is_default":false,"is_default":true}'),
    ("PATCH", "lists/1", '{"enabled":true,"enabled":false}'),
    ("POST", "lists/1/domains", '{"domain":"secret.example","domain":"other.example"}'),
])
def test_duplicate_json_keys(admin, method, path, body, caplog):
    response = admin.request(method, f"{BASE}/{path}", content=body,
                             headers={"Content-Type": "application/json; charset=utf-8"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    assert "secret.example" not in caplog.text and "192.0.2.17" not in caplog.text
    admin.app.state.pool.connection.assert_not_called()


def test_configuration_body_limit_and_authentication(client):
    path = BASE + "/clients/1"
    headers = {"Content-Type": "application/json"}
    body = b'{"name":"lab"}'.ljust(MAX_CONFIGURATION_JSON)
    assert client.patch(path, headers=headers, content=body).status_code == 401
    response = client.patch(path, headers=headers, content=body + b" ")
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("headers", [[], [(b"content-length", b"2")]])
def test_stream_limit_precedes_json_decode(headers):
    chunks = iter((b" " * MAX_CONFIGURATION_JSON, b"{}"))

    async def receive():
        return {"type": "http.request", "body": next(chunks), "more_body": True}

    request = ConfigurationRequest({"type": "http", "headers": headers}, receive)
    with patch("app.admin.routes.json.loads") as decode, pytest.raises(HTTPException) as error:
        asyncio.run(request.json())
    assert error.value.status_code == 422
    decode.assert_not_called()


def test_concurrent_database_conflict_is_generic(admin):
    admin.app.state.pool.connection.side_effect = psycopg.errors.SerializationFailure("private")
    response = admin.patch(BASE + "/clients/1", json={"name": "lab"})
    assert response.status_code == 409
    assert response.json() == {"detail": "Conflit de configuration."}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("body", [
    {"domain": "secret.example"}, {"domain": "a", "list_id": True},
    {"domain": "a", "list_id": "1"}, {"domain": "a", "list_id": 2**53},
    {"domain": "a", "list_id": 0}, {"domain": "a", "list_id": None, "enabled": True},
    {"domain": "secret_example", "list_id": None}, {"domain": "界" * 129, "list_id": None},
])
def test_invalid_exception(admin, body, caplog):
    response = admin.post(BASE + "/exceptions", json=body)
    assert response.status_code == 422
    assert "secret" not in response.text + caplog.text
    assert admin.patch(BASE + "/exceptions/1", json={"domain": None}).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("ip", [
    "192.0.2.01", "192.0.2", "0xC0000201", "192.0.2.1/32", "192.0.2.1:53", "2001:db8::/64",
    "[::1]", "[::1]:53", "fe80::1%eth0", "1::2::3", "::ffff:00.1.2.3", "::ffff:300.1.2.3",
    "2001:db8::1\n:3", 42, False, None, "",
])
def test_invalid_client_address(admin, ip, caplog):
    response = admin.post(BASE + "/clients", json={"ip_address": ip, "group_id": 1})
    assert response.status_code == 422 and response.json() == {"detail": "Paramètres invalides."}
    assert "192.0." not in caplog.text
    admin.app.state.pool.connection.assert_not_called()


def test_client_input(admin):
    fields = {"ip_address": "192.0.2.1", "group_id": 1}
    for change in ({"group_id": None}, {"group_id": True}, {"group_id": "1"}, {"group_id": 2**53},
                   {"group_id": 0}, {"name": None}, {"name": "\x00"}, {"name": 5}, {"created_at": "now"}):
        assert admin.post(BASE + "/clients", json=fields | change).status_code == 422
        assert admin.patch(BASE + "/clients/1", json=change).status_code == 422
    for missing in fields:
        assert admin.post(BASE + "/clients", json={missing: fields[missing]}).status_code == 422
    admin.app.state.pool.connection.assert_not_called()
