"""Groupes de filtrage, promotion et associations avec les listes."""

from typing import Annotated

from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import AfterValidator, BaseModel, Field, with_config
from typing_extensions import TypedDict

from . import lists
from .configuration import NON_EMPTY_PATCH, Conflict, InvalidChange, ResourceNotFound
from .list_models import STRICT, DnsList, ListType
from .schema import PositiveCount, Text


class UnusableGroup(Conflict):
    """Un groupe en mode whitelist ne peut pas encore être mis en service."""


MAX_GROUP_NAME = 255
# Espaces de String.trim() en JavaScript. str.strip() retirerait aussi
# certains contrôles interdits par le formulaire, notamment U+001C.
TRIM = (" \t\n\v\f\r\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
        "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")


def normalize_group_name(value: str) -> str:
    value = value.strip(TRIM)
    if not value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("Nom de groupe invalide")
    return value


GroupName = Annotated[str, AfterValidator(normalize_group_name), Field(
    description="Nom sans caractères de contrôle ASCII, 255 points de code après retrait des espaces externes."
)]


class GroupCreate(BaseModel):
    model_config = STRICT
    name: Annotated[GroupName, Field(max_length=MAX_GROUP_NAME)]
    mode: ListType


@with_config(STRICT)
class GroupPatch(TypedDict, total=False):
    name: GroupName
    mode: ListType
    is_default: bool


Change = Annotated[GroupPatch, NON_EMPTY_PATCH]


class DnsGroup(BaseModel):
    model_config = STRICT
    id: PositiveCount
    name: Text
    mode: ListType
    is_default: bool


def read_all(db: Connection) -> list[DnsGroup]:
    with db.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT id, name, mode, is_default FROM dns_groups ORDER BY id")
        return [DnsGroup.model_validate(row) for row in cursor]


def create(db: Connection, fields: GroupCreate) -> DnsGroup:
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            INSERT INTO dns_groups (name, mode) VALUES (%s, %s)
            ON CONFLICT (name) DO NOTHING RETURNING id, name, mode, is_default
        """, (fields.name, fields.mode)).fetchone()
    if row is None:
        raise Conflict
    return DnsGroup.model_validate(row)


def check_usable(db: Connection, key: int, mode: ListType) -> None:
    # Le groupe est déjà verrouillé. Relire les listes après toute attente.
    if mode == "whitelist" and not db.execute("""
        SELECT 1 FROM group_lists gl JOIN lists l ON gl.list_id = l.id
        WHERE gl.group_id = %s AND l.list_type = 'whitelist' AND l.enabled
          AND EXISTS (SELECT 1 FROM domains WHERE list_id = l.id)
        LIMIT 1
    """, (key,)).fetchone():
        raise UnusableGroup


def has_clients(db: Connection, key: int) -> bool:
    return db.execute("SELECT 1 FROM clients WHERE group_id = %s LIMIT 1", (key,)).fetchone() is not None


def update(db: Connection, key: int, change: Change) -> DnsGroup:
    if change.get("is_default"):
        # Les promotions, rares, prennent les groupes par ID comme les retraits
        # de whitelist. Relire le défaut APRÈS l'attente, dans une nouvelle requête.
        db.execute("SELECT id FROM dns_groups ORDER BY id FOR NO KEY UPDATE")
    with db.cursor(row_factory=dict_row) as cursor:
        current = cursor.execute("""
            SELECT name, mode, is_default FROM dns_groups WHERE id=%s FOR NO KEY UPDATE
        """, (key,)).fetchone()
        if current is None:
            raise ResourceNotFound
        fields = current | change
        if fields["name"] != current["name"] and len(fields["name"]) > MAX_GROUP_NAME:
            raise InvalidChange
        if current["is_default"] and not fields["is_default"]:
            raise Conflict
        if fields["mode"] != current["mode"]:
            if current["is_default"] or db.execute(
                "SELECT 1 FROM group_lists WHERE group_id=%s LIMIT 1", (key,)
            ).fetchone():
                raise Conflict
            if fields["mode"] == "whitelist" and has_clients(db, key):
                raise Conflict
        if fields["is_default"] and not current["is_default"]:
            check_usable(db, key, fields["mode"])
            db.execute("""
                UPDATE dns_groups SET is_default=false, updated_at=statement_timestamp()
                WHERE is_default
            """)
        row = cursor.execute("""
            UPDATE dns_groups SET name=%(name)s, mode=%(mode)s, is_default=%(is_default)s,
                updated_at=statement_timestamp()
            WHERE id=%(id)s RETURNING id, name, mode, is_default
        """, {**fields, "id": key}).fetchone()
    return DnsGroup.model_validate(row)


def delete(db: Connection, key: int) -> None:
    row = db.execute("SELECT is_default FROM dns_groups WHERE id=%s FOR UPDATE", (key,)).fetchone()
    if row is None:
        raise ResourceNotFound
    if row[0] or has_clients(db, key):
        raise Conflict
    db.execute("DELETE FROM dns_groups WHERE id=%s", (key,))


def linked_lists(db: Connection, group_id: int) -> list[DnsList]:
    if not db.execute("SELECT id FROM dns_groups WHERE id=%s FOR KEY SHARE", (group_id,)).fetchone():
        raise ResourceNotFound
    # Une seule requête de comptage pour les listes associées, même inactives.
    with db.cursor(row_factory=dict_row) as cursor:
        cursor.execute("""
            SELECT l.id, l.name, l.list_type, l.source_type, l.source_url, l.enabled,
                   (SELECT count(*) FROM domains d WHERE d.list_id=l.id) AS domain_count
            FROM group_lists gl JOIN lists l ON gl.list_id=l.id
            WHERE gl.group_id=%s ORDER BY l.id
        """, (group_id,))
        return [DnsList.model_validate(row) for row in cursor]


def set_link(db: Connection, group_id: int, list_id: int, *, linked: bool) -> None:
    # Liste puis groupe, comme les imports et les retraits individuels.
    item = db.execute(
        "SELECT list_type, enabled FROM lists WHERE id=%s FOR NO KEY UPDATE", (list_id,)
    ).fetchone()
    if item is None:
        raise lists.ListNotFound
    group = db.execute("SELECT mode FROM dns_groups WHERE id=%s FOR NO KEY UPDATE", (group_id,)).fetchone()
    if group is None:
        raise ResourceNotFound
    if linked:
        if group[0] != item[0]:
            raise Conflict
        db.execute("""
            INSERT INTO group_lists (group_id, list_id) VALUES (%s, %s)
            ON CONFLICT (group_id, list_id) DO NOTHING
        """, (group_id, list_id))
    else:
        if group[0] == item[0] == "whitelist" and item[1]:
            lists.protect_last_whitelist(db, list_id, group_id)
        db.execute("DELETE FROM group_lists WHERE group_id=%s AND list_id=%s", (group_id, list_id))
