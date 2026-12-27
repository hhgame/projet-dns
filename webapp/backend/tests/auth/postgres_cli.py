"""Vérification de la commande complète dans un terminal Linux et une base jetable."""

import os
import pty
import secrets
import select
import subprocess
import sys
import termios
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest

from app.auth.passwords import verify_password
from tests.postgres_roles import connect, copy_for_writes


def run_cli(database, username, password, confirmation, barrier=None):
    master, slave = pty.openpty()
    output = bytearray()
    env = dict(
        os.environ, DB_HOST="127.0.0.1", DB_PORT="55432", DB_NAME=database,
        DB_USER="dns_admin_cli", DB_PASSWORD="test-dns_admin_cli",
    )
    try:
        with subprocess.Popen(
            [sys.executable, "-m", "app.cli.create_admin", "--username", username],
            env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
        ) as process:
            try:
                for prompt, answer in ((b"Mot de passe", password), (b"Confirmation", confirmation)):
                    while prompt not in output:
                        if not select.select([master], [], [], 5)[0]:
                            pytest.fail("Invite de saisie absente", pytrace=False)
                        output.extend(os.read(master, 4096))
                    if termios.tcgetattr(slave)[3] & termios.ECHO:
                        pytest.fail("Écho du terminal actif", pytrace=False)
                    if barrier and prompt == b"Confirmation":
                        barrier.wait(timeout=10)
                    os.write(master, answer.encode() + b"\n")
                code = process.wait(timeout=10)
                while select.select([master], [], [], 0)[0]:
                    output.extend(os.read(master, 4096))
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        os.close(master)
        os.close(slave)
    if any(value.encode() in output for value in (
        password, confirmation, env["DB_PASSWORD"], "$argon2", "Traceback",
    )):
        pytest.fail("Sortie de la CLI non confidentielle", pytrace=False)
    return code, output.decode()


def test_real_cli_and_verification():
    database = copy_for_writes("stats_test")
    password = " é😀" + secrets.token_urlsafe() + " "
    code, output = run_cli(database, "  Operateur-01  ", password, password)
    assert code == 0 and "Administrateur créé" in output

    replacement = secrets.token_urlsafe()
    code, output = run_cli(database, "OPERATEUR-01", replacement, replacement)
    assert code != 0 and "existe déjà" in output
    with connect("dns_backend", database) as api:
        row = api.execute("""
            SELECT is_active, password_hash FROM auth.admin_users WHERE username = 'operateur-01'
        """).fetchone()
        assert row is not None
        active, encoded = row
        assert active
        if not verify_password(password, encoded) or verify_password(replacement, encoded):
            pytest.fail("Vérification interne incorrecte", pytrace=False)
        assert api.execute("SELECT count(*) FROM auth.admin_sessions").fetchone() == (0,)


def test_concurrent_cli_same_username():
    database = copy_for_writes("stats_test")
    barrier = Barrier(2)

    def create(name):
        password = secrets.token_urlsafe()
        return run_cli(database, name, password, password, barrier)

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(create, ["operator", " OPERATOR "]))
    assert sum(code == 0 for code, _ in results) == 1
    assert any(code != 0 and "existe déjà" in output for code, output in results)
    with connect("dns_backend", database) as api:
        assert api.execute("SELECT username FROM auth.admin_users").fetchall() == [("operator",)]


def test_confirmation_failure_leaves_no_account():
    database = copy_for_writes("stats_test")
    code, output = run_cli(database, "operator", secrets.token_urlsafe(), secrets.token_urlsafe())
    assert code != 0 and "confirmation ne correspond pas" in output
    with connect("dns_backend", database) as api:
        assert api.execute("SELECT count(*) FROM auth.admin_users").fetchone() == (0,)


def test_cli_has_only_two_insertable_columns_and_no_read_access():
    with connect("dns_admin_cli") as cli:
        assert cli.execute("""
            SELECT column_name FROM information_schema.column_privileges
            WHERE table_schema = 'auth' AND table_name = 'admin_users'
              AND grantee = current_user AND privilege_type = 'INSERT'
            ORDER BY column_name
        """).fetchall() == [("password_hash",), ("username",)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cli.execute("SELECT id FROM auth.admin_users")
