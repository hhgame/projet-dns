import psycopg


def insert_admin(connection: psycopg.Connection, username: str, password_hash: str) -> None:
    # Le rôle de création n'a aucun droit de lecture, même sur l'identifiant généré.
    connection.execute(
        "INSERT INTO auth.admin_users (username, password_hash) VALUES (%s, %s)",
        (username, password_hash),
    )


def insert_session(
    connection: psycopg.Connection, admin_id: int, digest: bytes, lifetime_seconds: int,
) -> bool:
    # created_at prend par défaut le même CURRENT_TIMESTAMP dans la migration 002.
    cursor = connection.execute("""
        INSERT INTO auth.admin_sessions (token_digest, admin_id, expires_at)
        SELECT %s, id, CURRENT_TIMESTAMP + %s * INTERVAL '1 second'
        FROM auth.admin_users
        WHERE id = %s AND is_active
        ON CONFLICT (token_digest) DO NOTHING
    """, (digest, lifetime_seconds, admin_id))
    return cursor.rowcount == 1


def find_session_admin(connection: psycopg.Connection, digest: bytes) -> tuple[int, str] | None:
    return connection.execute("""
        SELECT a.id, a.username
        FROM auth.admin_sessions AS s
        JOIN auth.admin_users AS a ON a.id = s.admin_id
        WHERE s.token_digest = %s AND s.revoked_at IS NULL
          AND s.expires_at > CURRENT_TIMESTAMP AND a.is_active
    """, (digest,)).fetchone()


def mark_session_revoked(connection: psycopg.Connection, digest: bytes) -> bool:
    cursor = connection.execute("""
        UPDATE auth.admin_sessions AS s
        SET revoked_at = CURRENT_TIMESTAMP
        FROM auth.admin_users AS a
        WHERE a.id = s.admin_id AND s.token_digest = %s AND s.revoked_at IS NULL
          AND s.expires_at > CURRENT_TIMESTAMP AND a.is_active
    """, (digest,))
    return cursor.rowcount == 1
