"""Consultation et modification individuelle des domaines d'une liste."""

from psycopg import Connection
from psycopg.rows import dict_row

from .domain_models import DomainPage, DomainQuery
from .list_models import DnsList
from .lists import ListConflict, ListNotFound, lock_list, protect_last_whitelist


class DomainNotFound(Exception):
    pass


def read_domains(db: Connection, list_id: int, query: DomainQuery) -> DomainPage:
    # Le SELECT externe distingue la liste absente de la liste vide.
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            WITH filtered AS NOT MATERIALIZED (
                SELECT id, domain FROM domains
                WHERE list_id = %(id)s AND strpos(domain, %(q)s) > 0
            )
            SELECT (SELECT count(*) FROM filtered) AS total,
                   ARRAY(SELECT to_jsonb(d) FROM filtered d
                         ORDER BY domain COLLATE "C", id
                         LIMIT %(limit)s OFFSET %(offset)s) AS items
            FROM lists WHERE id = %(id)s
        """, {"id": list_id, **query.model_dump()}).fetchone()
    if row is None:
        raise ListNotFound
    return DomainPage.model_validate(row, context={"offset": query.offset})


def updated_list(db: Connection, list_id: int) -> DnsList:
    with db.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute("""
            UPDATE lists SET updated_at = statement_timestamp() WHERE id = %(id)s
            RETURNING id, name, list_type, source_type, source_url, enabled,
                (SELECT count(*) FROM domains WHERE list_id = %(id)s) AS domain_count
        """, {"id": list_id}).fetchone()
    return DnsList.model_validate(row)


def add_domain(db: Connection, list_id: int, domain: str) -> DnsList:
    lock_list(db, list_id)
    inserted = db.execute("""
        INSERT INTO domains (list_id, domain) VALUES (%s, %s)
        ON CONFLICT (list_id, domain) DO NOTHING
    """, (list_id, domain))
    if inserted.rowcount == 0:
        raise ListConflict
    return updated_list(db, list_id)


def remove_domain(db: Connection, list_id: int, domain_id: int) -> DnsList:
    current = lock_list(db, list_id)
    params = {"list": list_id, "domain": domain_id}
    if current.list_type == "whitelist" and current.enabled:
        # La protection 6A vérifie une liste encore non vide. L'appeler avant
        # le DELETE et seulement si la ligne demandée est son dernier domaine.
        last = db.execute("""
            SELECT NOT EXISTS (
                SELECT 1 FROM domains WHERE list_id = %(list)s AND id <> %(domain)s
            ) FROM domains WHERE list_id = %(list)s AND id = %(domain)s
        """, params).fetchone()
        if last is None:
            raise DomainNotFound
        if last[0]:
            protect_last_whitelist(db, list_id)
    deleted = db.execute("DELETE FROM domains WHERE list_id = %(list)s AND id = %(domain)s", params)
    if deleted.rowcount != 1:
        raise DomainNotFound
    return updated_list(db, list_id)
