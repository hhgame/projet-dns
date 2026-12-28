"""Réception bornée de l'aperçu et lecture de la configuration compatible."""

from asyncio import timeout
from threading import BoundedSemaphore

from fastapi import HTTPException, Request
from multipart import MultipartSegment, PushMultipartParser, parse_options_header
from psycopg import Connection
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from ..stats.schema import Count
from .import_analysis import MAX_ERRORS, ImportIssue, analyze_domains
from .list_models import STRICT, ListType
from .lists import ListConflict, ListNotFound
from .schema import PositiveCount, Text

MAX_FILE = 1024 * 1024
MAX_BODY = MAX_FILE + 16 * 1024
SAMPLE_SIZE = 8
slots = BoundedSemaphore(2)


class ImportGroup(BaseModel):
    model_config = STRICT
    id: PositiveCount
    name: Text
    mode: ListType


class ImportPreview(BaseModel):
    model_config = STRICT
    valid_count: Count
    duplicate_count: Count
    error_count: Count
    sample: list[str] = Field(max_length=SAMPLE_SIZE)
    errors: list[ImportIssue] = Field(max_length=MAX_ERRORS)
    groups: list[ImportGroup]


def too_large() -> HTTPException:
    return HTTPException(413, "Envoi trop volumineux.", headers={"Cache-Control": "no-store"})


def form_boundary(content_type: str) -> bytes:
    media, options = parse_options_header(content_type)
    boundary = options.get("boundary", "")
    if media != "multipart/form-data" or not 1 <= len(boundary) <= 70 or not boundary.isprintable():
        raise ValueError
    return boundary.encode("ascii")


def parse_upload(boundary: bytes, body: bytearray) -> tuple[bytes, ListType]:
    closing = b"\r\n--" + boundary + b"--"
    if not body.endswith((closing, closing + b"\r\n")):
        raise ValueError
    parts = {}
    with PushMultipartParser(boundary, max_segment_count=2, strict=True) as parser:
        for event in parser.parse(body):
            if isinstance(event, MultipartSegment):
                name = event.name
                if sum(key == "Content-Disposition" for key, _ in event.headerlist) != 1:
                    raise ValueError
                if event.disposition != "form-data" or name not in ("file", "list_type") or name in parts:
                    raise ValueError
                if name == "file" and not event.filename:
                    raise ValueError
                if name == "list_type" and event.filename is not None:
                    raise ValueError
                parts[name] = bytearray()
            elif event is not None:
                size = len(parts[name]) + len(event)
                if name == "file" and size > MAX_FILE:
                    raise too_large()
                if name == "list_type" and size > len("blacklist"):
                    raise ValueError
                parts[name].extend(event)
    if not parts.get("file") or parts.get("list_type") not in (b"blacklist", b"whitelist"):
        raise ValueError
    return bytes(parts["file"]), parts["list_type"].decode("ascii")


async def receive_upload(request: Request) -> tuple[bytes, ListType]:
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
        return parse_upload(boundary, body)
    except (ValueError, ClientDisconnect, TimeoutError):
        raise HTTPException(422, "Envoi invalide.", headers={"Cache-Control": "no-store"}) from None


def compatible_groups(db: Connection, list_id: int, list_type: ListType) -> list[ImportGroup]:
    db.execute("SET TRANSACTION READ ONLY")
    row = db.execute("""
        SELECT l.list_type, ARRAY(
            SELECT jsonb_build_object('id', g.id, 'name', g.name, 'mode', g.mode)
            FROM dns_groups g WHERE g.mode = l.list_type ORDER BY g.id
        )
        FROM lists l WHERE l.id = %s
    """, (list_id,)).fetchone()
    if row is None:
        raise ListNotFound
    if row[0] != list_type:
        raise ListConflict
    return [ImportGroup.model_validate(group) for group in row[1]]


def build_preview(content: bytes, groups: list[ImportGroup]) -> ImportPreview:
    result = analyze_domains(content)
    return ImportPreview(
        valid_count=len(result.domains), duplicate_count=result.duplicate_count,
        error_count=result.error_count, sample=result.domains[:SAMPLE_SIZE],
        errors=result.errors, groups=groups,
    )
