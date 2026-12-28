from types import SimpleNamespace

import psycopg
import pytest
from pydantic import ValidationError

from app.admin.list_models import DnsList, ListCreate, ListFields
from app.auth.dependencies import get_current_admin

PATH = "/api/admin/lists"
FIELDS = dict(name="Campus", list_type="blacklist", source_type="local", source_url=None, enabled=True)
ITEM = dict(**FIELDS, id=1, domain_count=0)


def test_name_limit_after_trimming(admin):
    name = "é" * 254 + "😀"
    fields = ListCreate.model_validate({**FIELDS, "name": "\ufeff  " + name + " \t"})
    assert fields.name == name
    response = admin.post(PATH, json={**FIELDS, "name": name + "a"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    admin.app.state.pool.connection.assert_not_called()
    assert DnsList.model_validate({**ITEM, "name": name + "a"}).name == name + "a"


@pytest.mark.parametrize("method,path,body", [
    ("GET", PATH, None), ("POST", PATH, FIELDS),
    ("PATCH", PATH + "/1", {"enabled": False}), ("DELETE", PATH + "/1", None),
    ("GET", PATH + "/1/domains?limit=10&offset=0", None),
    ("POST", PATH + "/1/domains", {"domain": "example.org"}),
    ("DELETE", PATH + "/1/domains/1", None),
])
def test_authorization_before_list_access(client, method, path, body):
    for role, expected in [(None, 401), ("READER", 403)]:
        if role:
            client.app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role="READER")
        response = client.request(method, path, json=body)
        assert response.status_code == expected
        assert response.headers["cache-control"] == "no-store"
        if expected == 401:
            assert response.headers["www-authenticate"] == "Bearer"
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("url", [
    "https://example.org", "HTTP://exemple.fr/a?x=3#test", "http://[2001:db8::1]:8080/a",
    "https://école.example/liste.txt",
])
def test_preserve_remote_provenance(url):
    model = ListFields.model_validate({**FIELDS, "name": "  École  ", "source_type": "remote", "source_url": url})
    assert model.name == "École" and model.source_url == url


@pytest.mark.parametrize("url", [
    None, "", "ftp://example.org", "//example.org", "https:example.org", "https:///path",
    "https://a b", "https://a\\b", "http://[::1", "https://example.org:65536",
    "https://user:private-marker@example.org", "http://user@example.org", "http://:pw@example.org",
])
def test_invalid_provenance_not_echoed(admin, url, caplog):
    response = admin.post(PATH, json={**FIELDS, "source_type": "remote", "source_url": url})
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    assert "private-marker" not in caplog.text
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("change", [
    {"name": " \t "}, {"name": "\ufeff"}, {"name": "x\x00y"}, {"name": 2},
    {"list_type": "other"}, {"enabled": 1}, {"enabled": "true"}, {"source_type": "file"},
    {"id": 3}, {"domain_count": 1}, {"updated_at": "yesterday"},
    {"source_url": "https://example.org"},
])
def test_invalid_creation(admin, change):
    assert admin.post(PATH, json={**FIELDS, **change}).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("field", FIELDS)
def test_required_on_creation(admin, field):
    assert admin.post(PATH, json={k: v for k, v in FIELDS.items() if k != field}).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("body", [
    {}, None, {"enabled": None}, {"enabled": 0}, {"name": None}, {"list_type": None},
    {"source_type": None}, {"id": 1}, {"domain_count": 1}, {"other": 1},
])
def test_invalid_patch(admin, body):
    assert admin.patch(PATH + "/1", json=body).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("value", ["-1", "0", "not-an-id", "1.5", "1.0", "1_2", str(2**53)])
def test_invalid_id(admin, value):
    for method in ("PATCH", "DELETE"):
        response = admin.request(method, f"{PATH}/{value}", json=FIELDS if method == "PATCH" else None)
        assert response.status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("change", [
    {"id": 0}, {"id": 2**53}, {"domain_count": -1}, {"domain_count": True}, {"extra": 1},
])
def test_output_invariants(change):
    with pytest.raises(ValidationError):
        DnsList.model_validate({**ITEM, **change})


@pytest.mark.parametrize("error,status", [
    (psycopg.OperationalError, 503), (psycopg.ProgrammingError, 500),
    (psycopg.errors.DeadlockDetected, 409), (psycopg.errors.SerializationFailure, 409),
])
def test_sql_errors_are_private(admin, caplog, error, status):
    admin.app.state.pool.connection.side_effect = error("private-diagnostic")
    response = admin.post(PATH, json=FIELDS)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert "private-diagnostic" not in response.text + caplog.text


def test_list_openapi(admin):
    spec = admin.app.openapi()
    schema = spec["components"]["schemas"]["DnsList"]
    assert set(schema["properties"]) == set(schema["required"]) == set(ITEM)
    resource = spec["paths"][PATH + "/{id}"]
    assert resource["patch"]["parameters"][0]["in"] == "path"
    assert resource["patch"]["parameters"][0]["name"] == "id"
    assert "content" not in resource["delete"]["responses"]["204"]
    assert "201" in spec["paths"][PATH]["post"]["responses"]
