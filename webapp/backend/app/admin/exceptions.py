"""Exceptions globales ou limitées à une seule blacklist."""

from typing import Annotated

from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import AfterValidator, BaseModel, Field, with_config
from typing_extensions import TypedDict

from .configuration import NON_EMPTY_PATCH, Conflict, InvalidChange, ResourceNotFound, reserve_target
from .domain_models import canonical_domain, normalize_domain
from .list_models import STRICT
from .schema import PositiveCount

Domain = Annotated[str, AfterValidator(normalize_domain), Field(
    description="Domaine normalisé en ASCII par IDNA, 63 caractères par label et 253 au total."
)]


class ExceptionCreate(BaseModel):
    model_config = STRICT
    domain: Domain
    list_id: PositiveCount | None


@with_config(STRICT)
class ExceptionPatch(TypedDict, total=False):
    domain: Domain
    list_id: PositiveCount | None


Change = Annotated[ExceptionPatch, NON_EMPTY_PATCH]


class DnsException(BaseModel):
    model_config = STRICT
    id: PositiveCount
    domain: Annotated[str, AfterValidator(canonical_domain)]
    list_id: PositiveCount | None


def read_all(db: Connection) -> list[DnsException]:
    with db.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT id, domain, list_id FROM exceptions ORDER BY id")
        return [DnsException.model_validate(row) for row in cursor]


def check_target(db: Connection, key: int | None) -> None:
    if key is None:
        return
    row = db.execute("SELECT list_type FROM lists WHERE id=%s FOR SHARE", (key,)).fetchone()
    if row is None:
        raise ResourceNotFound
    if row[0] != "blacklist":
        raise InvalidChange


def create(db: Connection, fields: ExceptionCreate) -> DnsException:
    check_target(db, fields.list_id)
    reserve_target(db, f"exception:{fields.list_id}:{fields.domain}")
    with db.cursor(row_factory=dict_row) as cursor:
        # Les deux arbitres de 001 sont la contrainte du couple et l'index
        # partiel sur domain pour les exceptions globales.
        row = cursor.execute("""
            INSERT INTO exceptions (domain, list_id) VALUES (%s, %s)
            ON CONFLICT DO NOTHING RETURNING id, domain, list_id
        """, (fields.domain, fields.list_id)).fetchone()
    if row is None:
        raise Conflict
    return DnsException.model_validate(row)


def update(db: Connection, key: int, change: Change) -> DnsException:
    # Verrouiller toute nouvelle cible avant l'exception (ordre de la cascade).
    # Un rattachement conservé interdit déjà le passage de la liste en whitelist.
    check_target(db, change.get("list_id"))
    current = db.execute(
        "SELECT domain, list_id FROM exceptions WHERE id=%s FOR UPDATE", (key,)
    ).fetchone()
    if current is None:
        raise ResourceNotFound
    domain = change.get("domain", current[0])
    target = change.get("list_id", current[1])
    reserve_target(db, f"exception:{target}:{domain}")
    # IS NOT DISTINCT FROM couvre aussi l'index partiel des portées globales.
    if db.execute("""
        SELECT 1 FROM exceptions
        WHERE domain=%s AND list_id IS NOT DISTINCT FROM %s::bigint AND id<>%s
    """, (domain, target, key)).fetchone():
        raise Conflict
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            UPDATE exceptions SET domain = %s, list_id = %s
            WHERE id = %s RETURNING id, domain, list_id
        """, (domain, target, key)).fetchone()
    if row is None:
        raise ResourceNotFound
    return DnsException.model_validate(row)


def delete(db: Connection, key: int) -> None:
    if not db.execute("DELETE FROM exceptions WHERE id=%s", (key,)).rowcount:
        raise ResourceNotFound
