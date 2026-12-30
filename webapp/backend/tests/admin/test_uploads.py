"""Réception commune aux deux opérations d'import."""

import asyncio
import gc
import weakref
from threading import BoundedSemaphore

import pytest
from starlette.requests import ClientDisconnect, Request

from app.admin import preview, uploads

BASE = "/api/admin/lists/1/import"
MEDIA = "multipart/form-data; boundary=b"


def form(confirm, *, filename="hosts.txt", data=b"ok.example", extra=False):
    def part(key, content):
        return b'--b\r\nContent-Disposition: form-data; ' + key.encode() + b'\r\n\r\n' + content + b'\r\n'

    body = bytearray(part(f'name="file"; filename="{filename}"', data))
    body.extend(part('name="list_type"', b"blacklist"))
    if confirm:
        body.extend(part('name="group_id"', b"1"))
        body.extend(part('name="confirm_replace"', b"true"))
    if extra:
        body.extend(part('name="other"', b"private"))
    return body + b"--b--\r\n"


def send(admin, confirm, body, media=MEDIA):
    path = BASE if confirm else BASE + "/preview"
    return admin.post(path, content=bytes(body), headers={"Content-Type": media})


@pytest.mark.parametrize("filename,expected", [
    ("test.txt", "test.txt"), (r"C:\fakepath\exemple.txt", "exemple.txt"),
    ("../dossier/école;name=été.txt", "école;name=été.txt"), ("  a b.txt  ", "a b.txt"),
    ("liste-10:30.txt", None), ("secret%0Aname", None), ("secret%0D", None),
    ("/tmp/", None), ("  ", None), (".", None), ("dir/..", None),
])
def test_same_filename_policy(filename, expected):
    for confirm in (False, True):
        body = form(confirm, filename=filename)
        if expected is None:
            with pytest.raises(ValueError):
                uploads.parse_upload(b"b", body, confirm=confirm)
        else:
            assert uploads.parse_upload(b"b", body, confirm=confirm).filename == expected


@pytest.mark.parametrize("old,new", [
    (b'name="file"', b'NAME="other"; name="file"'),
    (b'name="file"', b'name="file"; name="file"'),
    (b'filename="hosts.txt"', b'filename="other"; filename="hosts.txt"'),
    (b'filename="hosts.txt"', b'filename="hosts.txt"; filename*=UTF-8\'\'extra'),
    (b'name="list_type"', b'name="list_type"; name*=UTF-8\'\'other'),
])
def test_ambiguous_disposition(admin, old, new):
    for confirm in (False, True):
        response = send(admin, confirm, form(confirm).replace(old, new))
        assert response.status_code == 422
    admin.app.state.pool.connection.assert_not_called()


def test_ambiguous_boundary(admin):
    for confirm in (False, True):
        for media in (MEDIA + "; BOUNDARY=b", "multipart/form-data; boundary=other; boundary=b"):
            assert send(admin, confirm, form(confirm), media).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


def test_group_id_text_boundaries():
    body = form(True)
    for raw, expected in ((b"0000000000000001", 1), (b"9007199254740991", 2**53 - 1)):
        data = body.replace(b"\r\n1\r\n", b"\r\n" + raw + b"\r\n")
        assert uploads.parse_upload(b"b", data, confirm=True).group_id == expected
    with pytest.raises(ValueError):
        uploads.parse_upload(b"b", body.replace(b"\r\n1\r\n", b"\r\n00000000000000001\r\n"), confirm=True)


def test_idna_error_in_preview_and_confirmation(admin, monkeypatch):
    monkeypatch.setattr(preview, "compatible_groups", lambda *_: [])
    content = ("ok\n" + "界" * 256 + "\nsafe").encode()
    report = send(admin, False, form(False, data=content), MEDIA.replace("=b", '="b"')).json()
    assert report["sample"] == ["ok", "safe"]
    assert report["errors"] == [{"line": 2, "code": "invalid_domain"}]
    assert send(admin, True, form(True, data=content)).status_code == 422
    admin.app.state.pool.connection.assert_called_once()


def test_rejected_bodies_released_before_cyclic_collection():
    class Body(bytearray):
        pass

    def reject(confirm):
        body = Body(form(confirm, data=b"x" * uploads.MAX_FILE, extra=True))
        reference = weakref.ref(body)
        try:
            uploads.parse_upload(b"b", body, confirm=confirm)
        except ValueError:
            return reference
        pytest.fail("Partie supplémentaire acceptée")

    enabled = gc.isenabled()
    gc.disable()
    try:
        for confirm in (False, True) * 3:
            assert reject(confirm)() is None
    finally:
        if enabled:
            gc.enable()


@pytest.mark.parametrize("interruption", ["disconnect", "timeout", "parser"])
def test_failed_reception_releases_slots(admin, monkeypatch, caplog, interruption):
    slots = BoundedSemaphore(2)
    monkeypatch.setattr(uploads, "slots", slots)

    async def interrupted_stream(request):
        yield b"secret.example"
        if interruption == "disconnect":
            raise ClientDisconnect()
        await asyncio.sleep(0)
        pytest.fail("La réception aurait dû expirer")

    def immediate_timeout(seconds):
        assert seconds == 30
        return asyncio.timeout(0)

    if interruption != "parser":
        monkeypatch.setattr(Request, "stream", interrupted_stream)
    if interruption == "timeout":
        monkeypatch.setattr(uploads, "timeout", immediate_timeout)
    for confirm in (False, True) * 2:
        response = send(admin, confirm, form(confirm, filename="secret.example", extra=True))
        assert response.status_code == 422
        assert response.headers["cache-control"] == "no-store"
        assert "secret.example" not in response.text + caplog.text
        assert slots.acquire(False) and slots.acquire(False)
        slots.release()
        slots.release()
    admin.app.state.pool.connection.assert_not_called()


def test_cancel_during_upload(admin, monkeypatch):
    slots = BoundedSemaphore(2)
    monkeypatch.setattr(uploads, "slots", slots)

    async def cancel_request():
        started = asyncio.Event()

        async def receive():
            started.set()
            await asyncio.Event().wait()

        async def send_message(message):
            pytest.fail("Réponse inattendue après annulation")

        scope = {
            "type": "http", "method": "POST", "path": BASE, "query_string": b"",
            "headers": [(b"content-type", MEDIA.encode())],
        }
        task = asyncio.create_task(admin.app(scope, receive, send_message))
        try:
            await asyncio.wait_for(started.wait(), 2)
            assert slots.acquire(False) and not slots.acquire(False)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert slots.acquire(False)
        slots.release()
        slots.release()

    asyncio.run(cancel_request())
    admin.app.state.pool.connection.assert_not_called()
