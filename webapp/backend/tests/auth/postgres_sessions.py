"""Transactions de session sur des copies du PostgreSQL 17 jetable uniquement."""

import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest

from app.auth import queries, sessions
from app.config import Settings
from app.database import create_pool
from tests.postgres_roles import connect, copy_for_writes


@pytest.fixture
def database():
    name = copy_for_writes("stats_test")
    with connect("dns_admin_cli", name) as cli:
        queries.insert_admin(cli, "operator", "test-only")
    return name


def backend_pool(database):
    return create_pool(Settings(
        db_host="127.0.0.1", db_port=55432, db_name=database,
        db_user="dns_backend", db_password="test-dns_backend",
    ))


@pytest.fixture
def pool(database):
    with backend_pool(database) as pool:
        yield pool


@pytest.fixture
def admin_id(pool):
    with pool.connection() as connection:
        return connection.execute("SELECT id FROM auth.admin_users").fetchone()[0]


def account(admin_id):
    return queries.LoginAccount(admin_id, "operator", "test-only")


def issue(pool, admin_id):
    issued = sessions.create_session(pool, account(admin_id))
    if issued is None:
        pytest.fail("Création refusée", pytrace=False)
    return issued.get_secret_value()


def test_storage_lifetime_and_reconnection(database):
    with backend_pool(database) as first:
        with first.connection() as connection:
            admin_id = connection.execute("SELECT id FROM auth.admin_users").fetchone()[0]
        token = issue(first, admin_id)

    with backend_pool(database) as second:
        with second.connection() as connection:
            digest, created, expires = connection.execute("""
                SELECT token_digest, created_at, expires_at FROM auth.admin_sessions
            """).fetchone()
        if digest != hashlib.sha256(token.encode()).digest() or token.encode() in digest:
            pytest.fail("Stockage du jeton incorrect", pytrace=False)
        assert expires - created == timedelta(seconds=900)
        identity = sessions.verify_session(second, token)
        assert identity == sessions.AdminIdentity(admin_id, "operator")
        with second.connection() as connection:
            assert connection.execute("""
                SELECT created_at, expires_at FROM auth.admin_sessions
            """).fetchone() == (created, expires)


def test_unknown_token_and_missing_admin(pool):
    token = secrets.token_urlsafe(32)
    assert sessions.verify_session(pool, token) is None
    assert sessions.revoke_session(pool, token) is False
    assert sessions.create_session(pool, account(-1)) is None


def test_independent_sessions_and_no_reactivation(pool, admin_id, monkeypatch):
    first = issue(pool, admin_id)
    second = issue(pool, admin_id)
    assert sessions.revoke_session(pool, first)
    assert not sessions.revoke_session(pool, first)
    assert sessions.verify_session(pool, first) is None
    # Même une collision forcée ne doit ni restituer ni réactiver le jeton révoqué.
    monkeypatch.setattr(sessions.secrets, "token_urlsafe", lambda _: first)
    assert sessions.create_session(pool, account(admin_id)) is None
    assert sessions.verify_session(pool, first) is None
    assert sessions.verify_session(pool, second) is not None
    with pool.connection() as connection:
        assert connection.execute("""
            SELECT count(*), count(revoked_at) FROM auth.admin_sessions
        """).fetchone() == (2, 1)


def test_inactive_admin(database, pool, admin_id):
    token = issue(pool, admin_id)
    with connect("postgres", database) as setup:
        setup.execute("UPDATE auth.admin_users SET is_active = false WHERE id = %s", (admin_id,))
    assert sessions.verify_session(pool, token) is None
    assert not sessions.revoke_session(pool, token)
    assert sessions.create_session(pool, account(admin_id)) is None


@pytest.mark.parametrize("delta_us", [-1, 0, 1])
def test_exact_expiry_for_lookup_and_revocation(database, pool, admin_id, delta_us):
    token = issue(pool, admin_id)
    digest = hashlib.sha256(token.encode()).digest()
    # CURRENT_TIMESTAMP reste identique pour les deux requêtes de cette transaction.
    with pool.connection() as connection:
        now = connection.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]
        with connect("postgres", database) as setup:
            setup.execute("""
                UPDATE auth.admin_sessions SET created_at = %s, expires_at = %s
            """, (now - timedelta(seconds=900), now + timedelta(microseconds=delta_us)))
        row = queries.find_session_admin(connection, digest)
        assert (row is not None) == (delta_us > 0)
        assert queries.mark_session_revoked(connection, digest) == (delta_us > 0)
    assert sessions.verify_session(pool, token) is None
    assert not sessions.revoke_session(pool, token)


def test_two_concurrent_revocations(pool, admin_id, monkeypatch):
    token = issue(pool, admin_id)
    barrier = Barrier(2, timeout=5)
    update = queries.mark_session_revoked

    def synchronized_update(connection, digest):
        # Les deux appels ont déjà emprunté deux connexions distinctes au pool.
        barrier.wait()
        return update(connection, digest)

    monkeypatch.setattr(queries, "mark_session_revoked", synchronized_update)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(sessions.revoke_session, pool, token) for _ in range(2)]
        assert sorted(f.result(timeout=10) for f in futures) == [False, True]
    assert sessions.verify_session(pool, token) is None


def test_commit_failure_never_issues_a_usable_session(database, pool, admin_id, monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.setattr(sessions.secrets, "token_urlsafe", lambda _: token)
    # La contrainte différée laisse réussir l'INSERT, puis échoue au COMMIT.
    with connect("postgres", database) as setup:
        setup.execute("CREATE TABLE public.test_empty_admins (id bigint PRIMARY KEY)")
        setup.execute("""
            ALTER TABLE auth.admin_sessions ADD FOREIGN KEY (admin_id)
            REFERENCES public.test_empty_admins(id) DEFERRABLE INITIALLY DEFERRED
        """)
    with pytest.raises(sessions.SessionStoreError) as caught:
        sessions.create_session(pool, account(admin_id))
    assert not isinstance(caught.value, sessions.SessionUnavailable)
    with backend_pool(database) as other:
        assert sessions.verify_session(other, token) is None
        with other.connection() as connection:
            assert connection.execute("SELECT count(*) FROM auth.admin_sessions").fetchone() == (0,)


def test_closed_pool_is_an_outage(database):
    with backend_pool(database) as closed:
        pass
    with pytest.raises(sessions.SessionUnavailable):
        sessions.verify_session(closed, secrets.token_urlsafe(32))
