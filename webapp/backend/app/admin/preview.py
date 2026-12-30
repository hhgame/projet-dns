"""Lecture des groupes compatibles et construction de l’aperçu."""

from psycopg import Connection
from pydantic import BaseModel, Field

from ..stats.schema import Count
from .import_analysis import MAX_ERRORS, ImportIssue, analyze_domains
from .list_models import STRICT, ListType
from .lists import ListConflict, ListNotFound
from .schema import PositiveCount, Text

SAMPLE_SIZE = 8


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
