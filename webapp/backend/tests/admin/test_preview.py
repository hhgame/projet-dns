import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace

import psycopg
import pytest
from fastapi import HTTPException, Request

from app.admin import preview, uploads
from app.admin.import_analysis import analyze_domains
from app.auth.dependencies import get_current_admin

PATH = "/api/admin/lists/1/import/preview"
FILE = ("file", ("private.txt", b"secret.example"))
TYPE = ("list_type", (None, "blacklist"))


def test_hosts_and_normalization():
    content = ("\ufeff# entête\r\n127.0.0.1\tMünich.Example... A # commentaire\r"
               "::1 a XN--MNICH-KVA.EXAMPLE alias\n\nstraße.DE strasse.de\n::1\n192.0.2.1")
    result = analyze_domains(content.encode())
    assert result.domains == ["a", "alias", "strasse.de", "xn--mnich-kva.example"]
    assert result.duplicate_count == 3 and result.error_count == 0


def test_full_counts_bounded_samples_and_line_numbers():
    content = "#\n\n::1 bad_ https://bad.test\n" + "a..b\r" * 24
    content += " ".join(f"d{i:02}" for i in reversed(range(13))) + " D00. d00"
    result = preview.build_preview(content.encode(), []).model_dump()
    assert result == {
        "valid_count": 13, "duplicate_count": 2, "error_count": 26,
        "sample": [f"d{i:02}" for i in range(8)], "groups": [],
        "errors": [{"line": n, "code": "invalid_domain"} for n in [3, 3, *range(4, 22)]],
    }


def test_empty_analysis():
    assert preview.build_preview(b"\n# test\r\n ::1\n", []).model_dump() == {
        "valid_count": 0, "duplicate_count": 0, "error_count": 0,
        "sample": [], "groups": [], "errors": [],
    }


def test_auth_before_upload(client):
    assert client.post(PATH).status_code == 401
    client.app.dependency_overrides[get_current_admin] = lambda: SimpleNamespace(role="USER")
    assert client.post(PATH).status_code == 403
    client.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("parts", [
    [FILE], [TYPE], [FILE, FILE, TYPE], [FILE, TYPE, TYPE],
    [FILE, TYPE, ("group_id", (None, "1"))], [FILE, ("list_type", (None, "BLACKLIST"))],
    [FILE, ("list_type", ("type.txt", "blacklist"))], [TYPE, ("file", (None, "example"))],
    [TYPE, ("file", ("empty.txt", b""))],
])
def test_bad_parts(admin, parts, caplog):
    response = admin.post(PATH, files=parts)
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"
    assert "secret.example" not in response.text + caplog.text
    assert "private.txt" not in response.text + caplog.text
    admin.app.state.pool.connection.assert_not_called()


def test_invalid_envelope_and_parameters(admin):
    assert admin.post(PATH, json={}).status_code == 422
    assert admin.post(PATH, files=[FILE, TYPE], params={"q": "x"}).status_code == 422
    assert admin.post(PATH.replace("/1/", "/0/"), files=[FILE, TYPE]).status_code == 422
    for media in ("multipart/form-data", "multipart/form-data; boundary=broken"):
        assert admin.post(PATH, content=b"--broken\r\n", headers={"Content-Type": media}).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


def test_ambiguous_or_unfinished_form(admin):
    headers = {"Content-Type": "multipart/form-data; boundary=example"}
    body = (b'--example\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\nok'
            b'\r\n--example\r\nContent-Disposition: form-data; name="list_type"\r\n\r\nblacklist'
            b'\r\n--example--')
    ambiguous = body.replace(b'name="list_type"', b'name="other"\r\nContent-Disposition: form-data; name="list_type"')
    for data in (body[:-2], body + b"junk", ambiguous):
        assert admin.post(PATH, headers=headers, content=data).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


def test_file_size_boundary(admin, monkeypatch):
    monkeypatch.setattr(preview, "compatible_groups", lambda *_: [])
    content = b"#" * uploads.MAX_FILE
    for extra, status in ((b"x", 413), (b"", 200)):
        response = admin.post(PATH, files=[TYPE, ("file", ("data", content + extra))])
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
    admin.app.state.pool.connection.assert_called_once()


@pytest.mark.parametrize("length", [None, 1, uploads.MAX_BODY + 1])
def test_request_limit_before_buffering_remainder(length):
    headers = [(b"content-type", b"multipart/form-data; boundary=test")]
    if length is not None:
        headers.append((b"content-length", str(length).encode()))
    chunks = iter([] if length and length > uploads.MAX_BODY else [b"x" * uploads.MAX_BODY, b"x"])

    async def receive():
        return {"type": "http.request", "body": next(chunks), "more_body": True}

    request = Request({"type": "http", "headers": headers}, receive)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(uploads.receive_upload(request))
    assert exc.value.status_code == 413


def test_capacity_released_after_analysis(admin, monkeypatch):
    entered, finish = Barrier(3, timeout=5), Event()

    def hold(*_):
        entered.wait()
        assert finish.wait(5)
        return []

    monkeypatch.setattr(preview, "compatible_groups", hold)
    with ThreadPoolExecutor(2) as workers:
        pending = [workers.submit(admin.post, PATH, files=[FILE, TYPE]) for _ in range(2)]
        try:
            entered.wait()
            assert admin.post(PATH, files=[FILE, TYPE]).status_code == 503
            assert admin.post(PATH.removesuffix("/preview")).status_code == 503
        finally:
            finish.set()
        assert all(job.result(timeout=5).status_code == 200 for job in pending)
    monkeypatch.setattr(preview, "compatible_groups", lambda *_: [])
    assert admin.post(PATH, files=[FILE, TYPE]).status_code == 200


@pytest.mark.parametrize("error,status", [(psycopg.OperationalError, 503), (psycopg.ProgrammingError, 500)])
def test_private_failure(admin, error, status, caplog):
    admin.app.state.pool.connection.side_effect = error("private-diagnostic")
    response = admin.post(PATH, files=[FILE, TYPE])
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    for marker in ("secret.example", "private.txt", "private-diagnostic"):
        assert marker not in response.text + caplog.text


def test_openapi(admin):
    paths = admin.app.openapi()["paths"]
    op = paths["/api/admin/lists/{id}/import/preview"]["post"]
    assert op["security"] == [{"HTTPBearer": []}]
    assert op["requestBody"]["required"]
    form = op["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert set(form["required"]) == set(form["properties"]) == {"file", "list_type"}
    assert form["properties"]["file"]["format"] == "binary"
    assert set(op["responses"]) == {"200", "401", "403", "404", "409", "413", "422", "500", "503"}
    assert op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/ImportPreview")
    assert paths["/api/admin/lists/{id}/import"]["post"]["security"] == op["security"]
