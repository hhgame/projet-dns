import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DB_HOST = os.getenv("DB_HOST", "database")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "dnsfilter")
DB_USER = os.getenv("DB_USER", "dns_proxy")
DB_PASSWORD = os.getenv("DB_PASSWORD")

_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    if _pool is None or _pool.closed:
        raise RuntimeError("Database connection pool is not initialized")
    return _pool


def init_db() -> None:
    global _pool

    if not DB_PASSWORD:
        raise RuntimeError("DB_PASSWORD must be set")

    if _pool is None:
        _pool = ConnectionPool(
            conninfo="",
            min_size=1,
            max_size=10,
            timeout=10,
            kwargs={
                "host": DB_HOST,
                "port": DB_PORT,
                "dbname": DB_NAME,
                "user": DB_USER,
                "password": DB_PASSWORD,
                "row_factory": dict_row,
            },
            open=False,
        )

    if _pool.closed:
        _pool.open(wait=True)

    with _pool.connection() as conn:
        schema_ready = conn.execute(
            "SELECT to_regclass('public.dns_groups') AS groups_table"
        ).fetchone()
        if (
            not schema_ready
            or schema_ready["groups_table"] is None
        ):
            raise RuntimeError(
                "PostgreSQL schema or default group is missing; "
                "run the database migrations first"
            )
        has_default_group = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM dns_groups WHERE is_default = TRUE) "
            "AS has_default_group"
        ).fetchone()
        if not has_default_group["has_default_group"]:
            raise RuntimeError(
                "PostgreSQL schema or default group is missing; "
                "run the database migrations first"
            )


def get_connection():
    return _get_pool().connection()


def close_db() -> None:
    if _pool is not None and not _pool.closed:
        _pool.close()


def _domain_variants(domain: str) -> list[str]:
    """Return a domain and each parent domain for suffix-based matching."""
    normalized = domain.lower().strip(".")
    parts = normalized.split(".")
    return [".".join(parts[index:]) for index in range(len(parts) - 1)] or [
        normalized
    ]


def evaluate_query(
    client_ip: str, domain: str
) -> tuple[bool, str, int | None, str, int | None, str | None]:
    """Return the decision, reason, group, and matching list details."""
    variants = _domain_variants(domain)

    with _get_pool().connection() as conn:
        row = conn.execute(
            """
            SELECT g.id, g.name, g.mode
            FROM clients c
            JOIN dns_groups g ON c.group_id = g.id
            WHERE c.ip_address = %s::inet
            """,
            (client_ip,),
        ).fetchone()

        if not row:
            row = conn.execute(
                """
                SELECT id, name, mode
                FROM dns_groups
                WHERE is_default = TRUE
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return True, "no-default-group", None, "none", None, None

        group_id, group_name, mode = row["id"], row["name"], row["mode"]

        if mode == "whitelist":
            allowed = conn.execute(
                """
                SELECT l.id, l.name
                FROM domains d
                JOIN lists l ON d.list_id = l.id
                JOIN group_lists gl ON gl.list_id = l.id
                WHERE gl.group_id = %s
                  AND l.list_type = 'whitelist'
                  AND l.enabled = TRUE
                  AND d.domain = ANY(%s)
                LIMIT 1
                """,
                (group_id, variants),
            ).fetchone()
            if allowed:
                return (
                    False,
                    f"whitelist:{allowed['name']}",
                    group_id,
                    group_name,
                    allowed["id"],
                    allowed["name"],
                )
            return True, "whitelist:not-allowed", group_id, group_name, None, None

        blocked_lists = conn.execute(
            """
            SELECT l.id, l.name
            FROM domains d
            JOIN lists l ON d.list_id = l.id
            JOIN group_lists gl ON gl.list_id = l.id
            WHERE gl.group_id = %s
              AND l.list_type = 'blacklist'
              AND l.enabled = TRUE
              AND d.domain = ANY(%s)
            """,
            (group_id, variants),
        ).fetchall()

        exempted_list = None
        for blocked_list in blocked_lists:
            exception = conn.execute(
                """
                SELECT id
                FROM exceptions
                WHERE (list_id = %s OR list_id IS NULL)
                  AND domain = ANY(%s)
                LIMIT 1
                """,
                (blocked_list["id"], variants),
            ).fetchone()
            if not exception:
                return (
                    True,
                    f"blacklist:{blocked_list['name']}",
                    group_id,
                    group_name,
                    blocked_list["id"],
                    blocked_list["name"],
                )
            exempted_list = blocked_list

        if exempted_list:
            return (
                False,
                f"exception:{exempted_list['name']}",
                group_id,
                group_name,
                exempted_list["id"],
                exempted_list["name"],
            )
        return False, "allowed", group_id, group_name, None, None


def log_query(
    client_ip: str,
    domain: str,
    qtype: str,
    blocked: bool,
    reason: str,
    group_id: int | None,
    group_name: str,
    matched_list_id: int | None,
    matched_list_name: str | None,
) -> None:
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO query_logs
                (client_ip, domain, qtype, action, reason, group_id, group_name,
                 matched_list_id, matched_list_name)
            VALUES (%s::inet, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                client_ip,
                domain.lower().strip("."),
                qtype,
                "BLOCKED" if blocked else "ALLOWED",
                reason,
                group_id,
                group_name,
                matched_list_id,
                matched_list_name,
            ),
        )
