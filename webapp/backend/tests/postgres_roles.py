"""Contrat de 002 sur PostgreSQL jetable, avec les identités réelles et des secrets fictifs."""

import os
import subprocess
import sys
from uuid import uuid4

import psycopg
import pytest
from psycopg import errors, sql


def connect(role, database="stats_test", password=None):
    return psycopg.connect(
        host="127.0.0.1", port=55432, dbname=database, connect_timeout=3,
        user=role, password=password or f"test-{role}", autocommit=True,
    )


def copy_for_writes(template):
    # Les scénarios à plusieurs connexions doivent valider leurs écritures.
    # Leurs copies disparaissent avec le PostgreSQL jetable du lanceur.
    name = "test_" + uuid4().hex
    target = sql.Identifier(name)
    with connect("postgres", "postgres") as owner:
        owner.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(target, sql.Identifier(template)))
        owner.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(target))
        owner.execute(sql.SQL(
            "GRANT CONNECT ON DATABASE {} TO dns_backend, dns_admin_cli, dns_proxy, dns_importer"
        ).format(target))
    return name


@pytest.mark.parametrize("database", ["stats_test", "upgrade_test"])
def test_versions_and_initial_state(database):
    with connect("postgres", database) as db:
        assert db.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall() == [
            ("001_initial_schema",), ("002_admin_auth",)
        ]
        assert db.execute("SELECT * FROM auth.admin_users").fetchall() == []
        assert db.execute("SELECT * FROM auth.admin_sessions").fetchall() == []
        assert db.execute("SELECT count(*) FROM dns_groups WHERE is_default").fetchone() == (1,)
        if database == "upgrade_test":
            assert db.execute("SELECT domain FROM query_logs").fetchall() == [("legacy.example",)]
            assert db.execute("SELECT performed_by FROM list_imports").fetchall() == [("dns_backend",)]
    with connect("dns_importer", database) as db:
        assert db.execute("SELECT name FROM dns_groups WHERE is_default").fetchone() == ("Default",)
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT username FROM auth.admin_users").fetchall() == []


@pytest.mark.parametrize("database", ["stats_test", "upgrade_test"])
def test_importer_has_no_log_column_access(database):
    # Un simple refus de SELECT * ne suffit pas à exclure un droit sur une seule colonne.
    with connect("dns_importer", database) as db:
        assert db.execute("""
            SELECT has_any_column_privilege('public.query_logs', 'SELECT, INSERT, UPDATE')
        """).fetchone() == (False,)
        with pytest.raises(errors.InsufficientPrivilege):
            db.execute("SELECT client_ip FROM public.query_logs")


@pytest.mark.parametrize("role", ["dns_backend", "dns_admin_cli", "dns_proxy", "dns_importer"])
def test_login_and_no_administrative_rights(role):
    with pytest.raises(psycopg.OperationalError, match="password authentication failed"):
        connect(role, password="test-wrong")
    with connect(role) as db:
        assert db.execute("""
            SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
                   has_database_privilege(current_database(), 'TEMPORARY')
            FROM pg_roles WHERE rolname = current_user
        """).fetchone() == (role, False, False, False, False, False, False)
        for statement in (
            "CREATE TABLE public.forbidden (id int)",
            "CREATE TABLE auth.forbidden (id int)",
            "DELETE FROM schema_migrations",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                db.execute(statement)


@pytest.mark.parametrize("role", ["dns_importer", "dns_proxy"])
def test_dns_roles_cannot_access_auth(role):
    with connect(role) as db:
        assert db.execute("SELECT has_schema_privilege('auth', 'USAGE')").fetchone() == (False,)
        for statement in (
            "SELECT password_hash FROM auth.admin_users",
            "INSERT INTO auth.admin_users DEFAULT VALUES",
            "UPDATE auth.admin_users SET is_active = false",
            "DELETE FROM auth.admin_users",
            "SELECT token_digest FROM auth.admin_sessions",
            "INSERT INTO auth.admin_sessions DEFAULT VALUES",
            "UPDATE auth.admin_sessions SET revoked_at = now()",
            "DELETE FROM auth.admin_sessions",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                db.execute(statement)


@pytest.mark.parametrize(("role", "statement"), [
    ("dns_importer", "SELECT * FROM query_logs"),
    ("dns_importer", "SELECT * FROM clients"),
    ("dns_importer", "SELECT * FROM exceptions"),
    ("dns_importer", "UPDATE dns_groups SET is_default = false"),
    ("dns_importer", "DELETE FROM lists"),
    ("dns_importer", "UPDATE lists SET name = 'other'"),
    ("dns_importer", "INSERT INTO list_imports (performed_by) VALUES ('other')"),
    ("dns_importer", "SELECT nextval('public.query_logs_id_seq')"),
    ("dns_proxy", "DELETE FROM domains"),
    ("dns_proxy", "SELECT * FROM query_logs"),
    ("dns_backend", "INSERT INTO query_logs DEFAULT VALUES"),
    ("dns_backend", "UPDATE query_logs SET reason = 'other'"),
    ("dns_backend", "DELETE FROM query_logs"),
    ("dns_backend", "INSERT INTO auth.admin_users (username, password_hash) VALUES ('abc', 'fake')"),
    ("dns_backend", "UPDATE auth.admin_users SET is_active = false"),
    ("dns_backend", "DELETE FROM auth.admin_users"),
    ("dns_backend", "UPDATE auth.admin_sessions SET expires_at = now()"),
    ("dns_backend", "DELETE FROM auth.admin_sessions"),
    ("dns_backend", "SELECT nextval('auth.admin_users_id_seq')"),
    ("dns_admin_cli", "SELECT password_hash FROM auth.admin_users"),
    ("dns_admin_cli", "UPDATE auth.admin_users SET password_hash = 'other'"),
    ("dns_admin_cli", "INSERT INTO auth.admin_users (is_active) VALUES (false)"),
    ("dns_admin_cli", "SELECT * FROM auth.admin_sessions"),
    ("dns_admin_cli", "INSERT INTO auth.admin_sessions DEFAULT VALUES"),
    ("dns_admin_cli", "SELECT * FROM dns_groups"),
    ("dns_admin_cli", "SELECT * FROM query_logs"),
])
def test_denied_operations(role, statement):
    with connect(role) as db, pytest.raises(errors.InsufficientPrivilege):
        db.execute(statement)


def test_account_and_session_grants_and_constraints():
    database = copy_for_writes("stats_test")
    insert_user = "INSERT INTO auth.admin_users (username, password_hash) VALUES (%s, %s)"
    with connect("dns_admin_cli", database) as cli:
        for name in ("ab", "a" * 65, "Mixed", " abc", "abc ", "a/b"):
            with pytest.raises(errors.CheckViolation):
                cli.execute(insert_user, (name, "fake-hash"))
        with pytest.raises(errors.CheckViolation):
            cli.execute(insert_user, ("valid", ""))
        cli.execute(insert_user, ("operator_01", "fake-hash"))
        with pytest.raises(errors.UniqueViolation):
            cli.execute(insert_user, ("operator_01", "another"))

    with connect("dns_backend", database) as db:
        admin_id, digest, active = db.execute("""
            SELECT id, password_hash, is_active FROM auth.admin_users WHERE username = 'operator_01'
        """).fetchone()
        assert (digest, active) == ("fake-hash", True)
        insert_session = """
            INSERT INTO auth.admin_sessions (token_digest, admin_id, expires_at)
            VALUES (%s, %s, CURRENT_TIMESTAMP + %s * interval '1 second')
        """
        token = bytes(32)
        with pytest.raises(errors.CheckViolation):
            db.execute(insert_session, (bytes(31), admin_id, 900))
        with pytest.raises(errors.CheckViolation):
            db.execute(insert_session, (token, admin_id, 0))
        with pytest.raises(errors.ForeignKeyViolation):
            db.execute(insert_session, (token, -1, 900))
        db.execute(insert_session, (token, admin_id, 900))
        with pytest.raises(errors.UniqueViolation):
            db.execute(insert_session, (token, admin_id, 900))
        with pytest.raises(errors.CheckViolation):
            db.execute("UPDATE auth.admin_sessions SET revoked_at = created_at - interval '1 second'")
        assert db.execute("""
            UPDATE auth.admin_sessions SET revoked_at = CURRENT_TIMESTAMP
            WHERE token_digest = %s AND revoked_at IS NULL RETURNING admin_id
        """, (token,)).fetchone() == (admin_id,)
    with connect("postgres", database) as owner, pytest.raises(errors.ForeignKeyViolation):
        owner.execute("DELETE FROM auth.admin_users WHERE id = %s", (admin_id,))


def test_real_importer_and_proxy(tmp_path, monkeypatch):
    # Les deux modules d'Hugo sont montés en lecture seule par le lanceur.
    database = copy_for_writes("upgrade_test")
    for key, value in {
        "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": database,
        "DB_USER": "dns_proxy", "DB_PASSWORD": "test-dns_proxy",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.syspath_prepend("/proxy")
    import db as proxy

    source = tmp_path / "test.txt"
    for data in ("old.example", "0.0.0.0 TEST.example.\ntest.example"):
        source.write_text(data, encoding="utf-8")
        subprocess.run(
            [sys.executable, "/proxy/import_lists.py", "--file", str(source),
             "--name", "Test", "--type", "blacklist", "--group", "Default"],
            env=dict(os.environ, DB_USER="dns_importer", DB_PASSWORD="test-dns_importer"),
            check=True, timeout=15,
        )
    proxy.init_db()
    try:
        ip = "192.0.2.2"
        assert not proxy.evaluate_query(ip, "old.example")[0]
        decision = proxy.evaluate_query(ip, "www.test.example")
        assert decision[0] and decision[-1] == "Test"
        proxy.log_query(ip, "www.test.example", "A", *decision)
    finally:
        proxy.close_db()
    with connect("dns_backend", database) as db:
        assert db.execute("""
            SELECT performed_by, imported_domains FROM list_imports WHERE source_name = 'test.txt'
        """).fetchall() == [("dns_importer", 1)] * 2
        row = db.execute("SELECT action FROM query_logs WHERE domain = 'www.test.example'").fetchone()
        assert row == ("BLOCKED",)
