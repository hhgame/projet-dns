"""Réception multipart commune à l’aperçu et au remplacement."""

from asyncio import timeout
from dataclasses import dataclass
from email.message import Message
from threading import BoundedSemaphore

from fastapi import HTTPException, Request
from multipart import MultipartError, MultipartSegment, PushMultipartParser, parse_options_header
from starlette.requests import ClientDisconnect

from .list_models import ListType

MAX_FILE = 1024 * 1024
MAX_BODY = MAX_FILE + 16 * 1024
slots = BoundedSemaphore(2)


@dataclass(frozen=True, slots=True, repr=False)
class Upload:
    content: bytes
    filename: str
    list_type: ListType
    group_id: int | None


def source_name(filename: str) -> str:
    # N’ouvrir aucun chemin local, quelle que soit la plateforme du client.
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip(" ")
    if not name or name in (".", "..") or ":" in name or not name.isprintable():
        raise ValueError
    return name


def too_large() -> HTTPException:
    return HTTPException(413, "Envoi trop volumineux.", headers={"Cache-Control": "no-store"})


def check_parameters(header: str, value: str, expected: set[str]) -> None:
    # multipart réduit les options en dictionnaire. Examiner les noms avant
    # réduction, en respectant les points-virgules dans les valeurs citées.
    message = Message()
    message[header] = value
    params = message.get_params(header=header, unquote=False)[1:]
    names = [name.lower() for name, _ in params]
    if len(names) != len(expected) or set(names) != expected:
        raise ValueError
    # Les paramètres étendus ou découpés (RFC 2231) ont une valeur tuple.
    if any(isinstance(option, tuple) for _, option in params):
        raise ValueError


def form_boundary(content_type: str) -> bytes:
    check_parameters("Content-Type", content_type, {"boundary"})
    media, options = parse_options_header(content_type)
    boundary = options.get("boundary", "")
    if media != "multipart/form-data" or not 1 <= len(boundary) <= 70 or not boundary.isprintable():
        raise ValueError
    return boundary.encode("ascii")


def parse_upload(boundary: bytes, body: bytearray, *, confirm: bool) -> Upload:
    try:
        return _parse_upload(boundary, body, confirm=confirm)
    except MultipartError as error:
        # multipart 2.0.2 conserve son exception. Détacher les cadres qui
        # retiennent le parseur, le corps et ses copies jusqu'au prochain GC.
        error.with_traceback(None)
        error.__context__ = error.__cause__ = None
    raise ValueError


def _parse_upload(boundary: bytes, body: bytearray, *, confirm: bool) -> Upload:
    closing = b"\r\n--" + boundary + b"--"
    if not body.endswith((closing, closing + b"\r\n")) or body.count(closing) != 1:
        raise ValueError
    limits = {"file": MAX_FILE, "list_type": 9}
    if confirm:
        limits.update(group_id=16, confirm_replace=4)
    parts = {}
    filename = ""
    with PushMultipartParser(boundary, max_segment_count=len(limits), strict=True) as parser:
        for event in parser.parse(body):
            if isinstance(event, MultipartSegment):
                name = event.name
                if sum(key == "Content-Disposition" for key, _ in event.headerlist) != 1:
                    raise ValueError
                if event.disposition != "form-data" or name not in limits or name in parts:
                    raise ValueError
                expected = {"name", "filename"} if name == "file" else {"name"}
                check_parameters("Content-Disposition", event["Content-Disposition"], expected)
                if name == "file":
                    if not event.filename:
                        raise ValueError
                    filename = source_name(event.filename)
                elif event.filename is not None:
                    raise ValueError
                parts[name] = bytearray()
            elif event is not None:
                size = len(parts[name]) + len(event)
                if size > limits[name]:
                    if name == "file":
                        raise too_large()
                    raise ValueError
                parts[name].extend(event)
    if parts.keys() != limits.keys() or not parts["file"] or parts["list_type"] not in (b"blacklist", b"whitelist"):
        raise ValueError
    group_id = None
    if confirm:
        if parts["confirm_replace"] != b"true" or not parts["group_id"].isdigit():
            raise ValueError
        group_id = int(parts["group_id"])
        if not 0 < group_id < 2**53:
            raise ValueError
    return Upload(bytes(parts["file"]), filename, parts["list_type"].decode("ascii"), group_id)


async def receive_upload(request: Request, *, confirm: bool = False) -> Upload:
    # Le routeur a déjà vérifié le Bearer. Ne pas déclencher le décodage
    # automatique du formulaire avant l'autorisation et le contrôle de taille.
    try:
        headers = request.headers
        if len(headers.getlist("content-type")) != 1 or len(headers.getlist("content-length")) > 1:
            raise ValueError
        length = headers.get("content-length")
        if length is not None:
            if not length.isascii() or not length.isdecimal():
                raise ValueError
            if int(length) > MAX_BODY:
                raise too_large()
        boundary = form_boundary(headers["content-type"])
        body = bytearray()
        async with timeout(30):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY:
                    raise too_large()
                body.extend(chunk)
        if length is not None and len(body) != int(length):
            raise ValueError
        return parse_upload(boundary, body, confirm=confirm)
    except (ValueError, ClientDisconnect, TimeoutError):
        pass
    raise HTTPException(422, "Envoi invalide.", headers={"Cache-Control": "no-store"})
