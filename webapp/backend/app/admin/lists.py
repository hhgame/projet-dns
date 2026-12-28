"""Accès aux listes. Les écritures s'exécutent dans la transaction de la route."""

from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import ValidationError

from .list_models import DnsList, ListChange, ListFields


class ListNotFound(Exception):
    pass


class ListConflict(Exception):
    pass


class InvalidChange(Exception):
    pass


def read_lists(db: Connection) -> list[DnsList]:
    with db.cursor(row_factory=dict_row) as cursor:
        cursor.execute("""
            SELECT l.id, l.name, l.list_type, l.source_type, l.source_url, l.enabled,
                   count(d.id) AS domain_count
            FROM lists l LEFT JOIN domains d ON d.list_id = l.id
            GROUP BY l.id ORDER BY l.id
        """)
        return [DnsList.model_validate(row) for row in cursor]


def create_list(db: Connection, fields: ListFields) -> DnsList:
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            INSERT INTO lists (name, list_type, source_type, source_url, enabled)
            VALUES (%(name)s, %(list_type)s, %(source_type)s, %(source_url)s, %(enabled)s)
            RETURNING id, name, list_type, source_type, source_url, enabled, 0 AS domain_count
        """, fields.model_dump()).fetchone()
    return DnsList.model_validate(row)


def lock_list(db: Connection, list_id: int) -> ListFields:
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            SELECT name, list_type, source_type, source_url, enabled
            FROM lists WHERE id = %s FOR UPDATE
        """, (list_id,)).fetchone()
    if row is None:
        raise ListNotFound
    return ListFields.model_validate(row)


def check_type_change(db: Connection, list_id: int, new_type: str) -> None:
    incompatible = db.execute("""
        SELECT EXISTS (
            SELECT 1 FROM group_lists gl JOIN dns_groups g ON g.id = gl.group_id
            WHERE gl.list_id = %s AND g.mode <> %s
        ) OR (%s = 'whitelist' AND EXISTS (
            SELECT 1 FROM exceptions WHERE list_id = %s
        ))
    """, (list_id, new_type, new_type, list_id)).fetchone()[0]
    if incompatible:
        raise ListConflict


def protect_last_whitelist(db: Connection, list_id: int) -> None:
    # Deux listes distinctes du même groupe peuvent être retirées en concurrence.
    # Verrouiller les groupes dans le même ordre, puis relire après toute attente.
    db.execute("""
        SELECT g.id FROM dns_groups g JOIN group_lists gl ON gl.group_id = g.id
        WHERE gl.list_id = %s AND g.mode = 'whitelist'
        ORDER BY g.id FOR UPDATE OF g
    """, (list_id,))
    loses_filter = db.execute("""
        SELECT EXISTS (
            SELECT 1 FROM dns_groups g JOIN group_lists gl ON gl.group_id = g.id
            WHERE gl.list_id = %(id)s AND g.mode = 'whitelist'
              AND (g.is_default OR EXISTS (SELECT 1 FROM clients WHERE group_id = g.id))
              AND EXISTS (SELECT 1 FROM domains WHERE list_id = %(id)s)
              AND NOT EXISTS (
                  SELECT 1 FROM group_lists other JOIN lists l ON l.id = other.list_id
                  WHERE other.group_id = g.id AND l.id <> %(id)s
                    AND l.list_type = 'whitelist' AND l.enabled
                    AND EXISTS (SELECT 1 FROM domains WHERE list_id = l.id)
              )
        )
    """, {"id": list_id}).fetchone()[0]
    if loses_filter:
        raise ListConflict


def update_list(db: Connection, list_id: int, change: ListChange) -> DnsList:
    current = lock_list(db, list_id)
    try:
        fields = ListFields.model_validate(current.model_dump() | change)
    except ValidationError:
        raise InvalidChange from None
    if fields.list_type != current.list_type:
        check_type_change(db, list_id, fields.list_type)
    if current.list_type == "whitelist" and current.enabled and not fields.enabled:
        protect_last_whitelist(db, list_id)
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            UPDATE lists SET name = %(name)s, list_type = %(list_type)s,
                source_type = %(source_type)s, source_url = %(source_url)s,
                enabled = %(enabled)s, updated_at = statement_timestamp()
            WHERE id = %(id)s
            RETURNING id, name, list_type, source_type, source_url, enabled,
                (SELECT count(*) FROM domains WHERE list_id = %(id)s) AS domain_count
        """, {"id": list_id, **fields.model_dump()}).fetchone()
    return DnsList.model_validate(row)


def delete_list(db: Connection, list_id: int) -> None:
    current = lock_list(db, list_id)
    if current.list_type == "whitelist" and current.enabled:
        protect_last_whitelist(db, list_id)
    # Les clés étrangères de 001 définissent les cascades et la conservation des historiques.
    db.execute("DELETE FROM lists WHERE id = %s", (list_id,))
