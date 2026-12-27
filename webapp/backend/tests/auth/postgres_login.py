"""Connexion HTTP sur des copies jetables de la base migrée."""

import secrets

import pytest
from fastapi.testclient import TestClient

from app.auth import passwords, queries, sessions
from app.main import create_app
from tests.postgres_roles import connect, copy_for_writes

PATH = "/api/auth/login"


@pytest.fixture
def database():
    return copy_for_writes("stats_test")


@pytest.fixture
def client(database, local_config, monkeypatch):
    monkeypatch.setenv("DB_NAME", database)
    monkeypatch.setenv("DB_PORT", "55432")
    monkeypatch.setenv("DB_PASSWORD", "test-dns_backend")
    with TestClient(create_app()) as http:
        yield http


@pytest.fixture
def credentials(database):
    password = " é😀" + secrets.token_urlsafe() + " "
    with connect("dns_admin_cli", database) as cli:
        queries.insert_admin(cli, "operateur", passwords.hash_password(password))
    return {"username": "  Operateur ", "password": password}


def session_count(database):
    with connect("dns_backend", database) as db:
        return db.execute("SELECT count(*) FROM auth.admin_sessions").fetchone()[0]


def test_login_returns_usable_token_after_commit(client, database, credentials, caplog):
    response = client.post(PATH, json=credentials)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    token = body.pop("access_token")
    assert body == {
        "username": "operateur", "role": "ADMIN", "token_type": "Bearer", "expires_in": 900,
    }
    assert session_count(database) == 1
    identity = sessions.verify_session(client.app.state.pool, token)
    assert identity is not None
    assert (identity.username, identity.role) == ("operateur", "ADMIN")
    if any(secret in caplog.text for secret in (token, credentials["password"], "$argon2", "test-dns_backend")):
        pytest.fail("Donnée de connexion journalisée", pytrace=False)


def test_identical_rejections_and_rate_limit(client, database, credentials, caplog):
    with connect("dns_admin_cli", database) as cli:
        queries.insert_admin(cli, "disabled", passwords.hash_password(credentials["password"]))
    with connect("postgres", database) as owner:
        owner.execute("UPDATE auth.admin_users SET is_active = false WHERE username = 'disabled'")
    for name in ("operateur", "unknown", "disabled"):
        password = credentials["password"]
        if name == "operateur":
            password = password.strip()
        for _ in range(5):
            result = client.post(PATH, json={"username": name, "password": password})
            assert result.status_code == 401
            assert result.json() == {"detail": "Identifiants invalides."}
            assert result.headers["cache-control"] == "no-store"
        denied = client.post(PATH, json={**credentials, "username": name.upper()})
        assert denied.status_code == 429
        assert 1 <= int(denied.headers["retry-after"]) <= 60
    assert session_count(database) == 0
    if credentials["password"].strip() in caplog.text or "$argon2" in caplog.text:
        pytest.fail("Saisie ou empreinte journalisée", pytrace=False)


@pytest.mark.parametrize("change", ["password", "disabled", "renamed", "deleted"])
def test_change_during_verification(client, database, credentials, monkeypatch, change):
    original = passwords.verify_password
    checked = False

    def verify_then_change(password, encoded):
        nonlocal checked
        stats = client.app.state.pool.get_stats()
        assert stats["pool_size"] == stats["pool_available"]
        checked = original(password, encoded)
        with connect("postgres", database) as owner:
            if change == "password":
                # Même mot de passe, nouvelle empreinte grâce au nouveau sel.
                owner.execute("UPDATE auth.admin_users SET password_hash = %s", (passwords.hash_password(password),))
            elif change == "disabled":
                owner.execute("UPDATE auth.admin_users SET is_active = false")
            elif change == "renamed":
                owner.execute("UPDATE auth.admin_users SET username = 'renamed'")
            else:
                owner.execute("DELETE FROM auth.admin_users")
        return checked

    monkeypatch.setattr(passwords, "verify_password", verify_then_change)
    response = client.post(PATH, json=credentials)
    assert checked
    assert response.status_code == 401
    assert response.json() == {"detail": "Identifiants invalides."}
    assert session_count(database) == 0


def test_login_commit_failure(client, database, credentials, caplog):
    # L'insertion réussit, seule la validation de la transaction échoue.
    with connect("postgres", database) as owner:
        owner.execute("CREATE TABLE public.test_empty_admins (id bigint PRIMARY KEY)")
        owner.execute("""
            ALTER TABLE auth.admin_sessions ADD FOREIGN KEY (admin_id)
            REFERENCES public.test_empty_admins(id) DEFERRABLE INITIALLY DEFERRED
        """)
    result = client.post(PATH, json=credentials)
    assert result.status_code == 500
    assert result.json() == {"detail": "Erreur interne"}
    assert result.headers["cache-control"] == "no-store"
    assert "test_empty_admins" not in caplog.text
    assert session_count(database) == 0


def test_unavailable_pool(client, database, credentials):
    client.app.state.pool.close()
    response = client.post(PATH, json=credentials)
    assert response.status_code == 503
    assert response.json() == {"detail": "Service indisponible"}
    assert response.headers["cache-control"] == "no-store"
    assert session_count(database) == 0
