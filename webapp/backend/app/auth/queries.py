from dataclasses import dataclass

import psycopg


def insert_admin(connection: psycopg.Connection, username: str, password_hash: str) -> None:
    # Le rôle de création n'a aucun droit de lecture, même sur l'identifiant généré.
    connection.execute(
        "INSERT INTO auth.admin_users (username, password_hash) VALUES (%s, %s)",
        (username, password_hash),
    )


@dataclass(frozen=True, slots=True, repr=False)
class LoginAccount:
    admin_id: int
    username: str
    password_hash: str


def find_login_account(connection: psycopg.Connection, username: str) -> LoginAccount | None:
    row = connection.execute("""
        SELECT id, username, password_hash
        FROM auth.admin_users
        WHERE username = %s AND is_active
    """, (username,)).fetchone()
    return LoginAccount(*row) if row is not None else None


def insert_session(
    connection: psycopg.Connection, account: LoginAccount, digest: bytes, lifetime_seconds: int,
) -> bool:
    # created_at prend par défaut le même CURRENT_TIMESTAMP dans la migration 002.
    # Revérifier dans l'INSERT l'état lu avant de libérer la connexion pour Argon2id.
    cursor = connection.execute("""
        INSERT INTO auth.admin_sessions (token_digest, admin_id, expires_at)
        SELECT %s, id, CURRENT_TIMESTAMP + %s * INTERVAL '1 second'
        FROM auth.admin_users
        WHERE id = %s AND username = %s AND password_hash = %s AND is_active
        ON CONFLICT (token_digest) DO NOTHING
    """, (digest, lifetime_seconds, account.admin_id, account.username, account.password_hash))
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
