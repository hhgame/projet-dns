"""Remplacement des domaines dans la transaction ouverte par la route."""

from itertools import batched

from psycopg import Connection
from psycopg.rows import dict_row

from .configuration import InvalidChange
from .list_models import DnsList, ListType
from .lists import ListConflict, ListNotFound


def replace_domains(
    db: Connection, list_id: int, list_type: ListType, group_id: int,
    filename: str, domains: list[str],
) -> DnsList:
    if not domains:
        raise InvalidChange

    # Même ordre que les écritures individuelles. La clé de liste reste stable,
    # les références des journaux DNS peuvent donc être vérifiées sans attendre.
    current = db.execute(
        "SELECT list_type FROM lists WHERE id = %s FOR NO KEY UPDATE", (list_id,)
    ).fetchone()
    if current is None:
        raise ListNotFound
    if current[0] != list_type:
        raise ListConflict
    group = db.execute("SELECT mode FROM dns_groups WHERE id = %s FOR SHARE", (group_id,)).fetchone()
    if group is None or group[0] != list_type:
        raise ListConflict

    # Même une dernière whitelist reste utilisable avant et après le COMMIT.
    db.execute("DELETE FROM domains WHERE list_id = %s", (list_id,))
    for batch in batched(domains, 10_000):
        inserted = db.execute("""
            INSERT INTO domains (list_id, domain)
            SELECT %s, unnest(%s::text[])
        """, (list_id, list(batch)))
        if inserted.rowcount != len(batch):
            raise ListConflict

    db.execute("""
        INSERT INTO group_lists (group_id, list_id) VALUES (%s, %s)
        ON CONFLICT (group_id, list_id) DO NOTHING
    """, (group_id, list_id))
    # performed_by conserve le DEFAULT CURRENT_USER de la migration 001.
    db.execute("""
        INSERT INTO list_imports (list_id, source_name, imported_domains)
        VALUES (%s, %s, %s)
    """, (list_id, filename, len(domains)))
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            UPDATE lists SET source_type = 'local', source_url = NULL, enabled = TRUE,
                updated_at = statement_timestamp()
            WHERE id = %s
            RETURNING id, name, list_type, source_type, source_url, enabled, %s::int AS domain_count
        """, (list_id, len(domains))).fetchone()
    return DnsList.model_validate(row)
