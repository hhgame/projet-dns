from types import SimpleNamespace

import psycopg
import pytest

from app.admin import uploads
from app.auth.dependencies import get_current_admin

PATH = "/api/admin/lists/1/import"
FILE = ("file", ("private.txt", b"secret.example"))
TYPE = ("list_type", (None, "blacklist"))
GROUP = ("group_id", (None, "1"))
CONFIRM = ("confirm_replace", (None, "true"))
FORM = [FILE, TYPE, GROUP, CONFIRM]


def test_admin_required_before_import(client):
    assert client.post(PATH, files=FORM).status_code == 401
    client.app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role="USER")
    assert client.post(PATH, files=FORM).status_code == 403
    client.app.state.pool.connection.assert_not_called()


def test_exact_fields(admin):
    for part in FORM:
        for fields in ([p for p in FORM if p != part], [*FORM, part]):
            assert admin.post(PATH, files=fields).status_code == 422
    for extra in ("sample", "valid_count", "performed_by"):
        assert admin.post(PATH, files=[*FORM, (extra, (None, "1"))]).status_code == 422
    assert admin.post(PATH, json={"confirm_replace": True}).status_code == 422
    assert admin.post(PATH + "?group_id=1", files=FORM).status_code == 422
    assert admin.post(PATH.replace("/1/", "/0/"), files=FORM).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("part", [
    ("confirm_replace", (None, "false")), ("confirm_replace", (None, "True")),
    ("confirm_replace", (None, "1")), ("confirm_replace", ("confirm.txt", "true")),
    ("group_id", (None, "0")), ("group_id", (None, "+1")), ("group_id", (None, "1.0")),
    ("group_id", (None, " 1")), ("group_id", (None, "１")), ("group_id", (None, str(2**53))),
    ("list_type", (None, "black")), ("file", ("../..", b"ok")),
    ("file", ("secret%0Aname", b"ok")), ("file", ("empty", b"")),
])
def test_invalid_fields(admin, part, caplog):
    fields = [part if p[0] == part[0] else p for p in FORM]
    response = admin.post(PATH, files=fields)
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"
    assert "secret" not in response.text + caplog.text
    admin.app.state.pool.connection.assert_not_called()


def test_size_and_content_before_sql(admin):
    for data, status in (
        (b"#" * (uploads.MAX_FILE + 1), 413), (b"#" * uploads.MAX_FILE, 422),
        (b"ok\nbad_name\n", 422), (b"ok\n\xff", 422), (b"::1\n# comment", 422),
    ):
        result = admin.post(PATH, files=[("file", ("list", data)), TYPE, GROUP, CONFIRM])
        assert result.status_code == status
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("failure,status", [(psycopg.OperationalError, 503), (psycopg.ProgrammingError, 500)])
def test_private_failure(admin, caplog, failure, status):
    admin.app.state.pool.connection.side_effect = failure("private-diagnostic")
    response = admin.post(PATH, files=FORM)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    for marker in ("secret.example", "private.txt", "private-diagnostic"):
        assert marker not in response.text + caplog.text


def test_openapi(admin):
    operation = admin.app.openapi()["paths"]["/api/admin/lists/{id}/import"]["post"]
    assert operation["security"] == [{"HTTPBearer": []}]
    body = operation["requestBody"]
    assert body["required"] and set(body["content"]) == {"multipart/form-data"}
    schema = body["content"]["multipart/form-data"]["schema"]
    assert not schema["additionalProperties"]
    assert set(schema["required"]) == set(schema["properties"]) == {key for key, _ in FORM}
    assert schema["properties"]["confirm_replace"]["const"] == "true"
    group = schema["properties"]["group_id"]
    assert group["maxLength"] == 16 and str(2**53 - 1) in group["description"]
    assert "sans chemin" in schema["properties"]["file"]["description"]
    assert set(operation["responses"]) == {"200", "401", "403", "404", "409", "413", "422", "500", "503"}
    response = operation["responses"]["200"]["content"]["application/json"]
    assert response["schema"]["$ref"].endswith("/DnsList")
