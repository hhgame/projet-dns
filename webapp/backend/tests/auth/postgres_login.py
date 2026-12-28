"""Connexion et déconnexion HTTP sur des copies jetables de la base migrée."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.auth import passwords, queries, sessions
from app.main import create_app
from tests.postgres_roles import connect, copy_for_writes

PATH = "/api/auth/login"
LOGOUT = "/api/auth/logout"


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


def test_successes_consume_quota(client, database, credentials):
    for _ in range(5):
        assert client.post(PATH, json=credentials).status_code == 200
    sixth = client.post(PATH, json={**credentials, "username": "OPERATEUR"})
    assert sixth.status_code == 429
    assert 1 <= int(sixth.headers["retry-after"]) <= 60
    assert session_count(database) == 5


def test_corrupt_hash_is_internal_error(client, database, credentials, caplog):
    with connect("postgres", database) as owner:
        owner.execute("UPDATE auth.admin_users SET password_hash = '$argon2id$invalid'")
    response = client.post(PATH, json=credentials)
    assert response.status_code == 500
    assert response.json() == {"detail": "Erreur interne"}
    assert session_count(database) == 0
    if "$argon2" in caplog.text or credentials["password"] in caplog.text:
        pytest.fail("Erreur non confidentielle", pytrace=False)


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


def login_headers(client, credentials):
    result = client.post(PATH, json=credentials)
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def test_logout_only_revokes_current_session(client, credentials, protected_app, database, caplog):
    first = login_headers(client, credentials)
    second = login_headers(client, credentials)
    protected_app.state.pool = client.app.state.pool
    with TestClient(protected_app) as protected:
        assert protected.get("/protected", headers=first).status_code == 200
        response = client.post(LOGOUT, headers=first)
        assert response.status_code == 204
        assert response.content == b"" and "content-type" not in response.headers
        assert response.headers["cache-control"] == "no-store"
        protected_app.state.business.reset_mock()
        for result in (protected.get("/protected", headers=first), client.post(LOGOUT, headers=first)):
            assert result.status_code == 401
            assert result.headers["www-authenticate"] == "Bearer"
            assert result.headers["cache-control"] == "no-store"
        protected_app.state.business.assert_not_called()
        assert protected.get("/protected", headers=second).status_code == 200
        protected_app.state.business.assert_called_once()
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT count(*), count(revoked_at) FROM auth.admin_sessions").fetchone() == (2, 1)
    if any(h["Authorization"].split()[1] in caplog.text for h in (first, second)):
        pytest.fail("Jeton journalisé pendant la déconnexion", pytrace=False)


@pytest.mark.parametrize("reason", ["unknown", "expired", "disabled"])
def test_session_refused_for_access_and_logout(client, credentials, protected_app, database, reason):
    headers = login_headers(client, credentials)
    if reason == "unknown":
        headers = {"Authorization": "Bearer " + secrets.token_urlsafe(32)}
    else:
        with connect("postgres", database) as owner:
            if reason == "expired":
                owner.execute("""
                    UPDATE auth.admin_sessions SET created_at = now() - interval '900 seconds',
                                                   expires_at = now()
                """)
            else:
                owner.execute("UPDATE auth.admin_users SET is_active = false")
    protected_app.state.pool = client.app.state.pool
    with TestClient(protected_app) as protected:
        for result in (
            protected.get("/protected", headers=headers),
            client.get("/api/admin/stats", headers=headers),
            client.get("/api/admin/logs?limit=10&offset=0&order=desc", headers=headers),
            client.post(LOGOUT, headers=headers),
        ):
            assert result.status_code == 401
            assert result.headers["www-authenticate"] == "Bearer"
            assert result.headers["cache-control"] == "no-store"
            assert result.json() == {"detail": "Session invalide."}
        protected_app.state.business.assert_not_called()
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT count(revoked_at) FROM auth.admin_sessions").fetchone() == (0,)


def test_concurrent_logout(client, credentials, monkeypatch):
    headers = login_headers(client, credentials)
    barrier = Barrier(2, timeout=5)
    update = queries.mark_session_revoked

    def synchronized_update(connection, digest):
        barrier.wait()
        return update(connection, digest)

    monkeypatch.setattr(queries, "mark_session_revoked", synchronized_update)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(client.post, LOGOUT, headers=headers) for _ in range(2)]
        results = sorted((f.result(timeout=10) for f in futures), key=lambda r: r.status_code)
    assert [r.status_code for r in results] == [204, 401]
    assert results[0].content == b""
    assert results[1].headers["www-authenticate"] == "Bearer"
    assert all(r.headers["cache-control"] == "no-store" for r in results)


def test_logout_commit_failure(client, credentials, database, caplog):
    headers = login_headers(client, credentials)
    token = headers["Authorization"].split()[1]
    with connect("postgres", database) as owner:
        # La clé NULL est permise. Seule la validation du nouvel horodatage échoue.
        owner.execute("CREATE TABLE forbidden_times (instant timestamptz PRIMARY KEY)")
        owner.execute("""
            ALTER TABLE auth.admin_sessions ADD FOREIGN KEY (revoked_at)
            REFERENCES forbidden_times(instant) DEFERRABLE INITIALLY DEFERRED
        """)
    result = client.post(LOGOUT, headers=headers)
    assert result.status_code == 500
    assert result.json() == {"detail": "Erreur interne"}
    assert result.headers["cache-control"] == "no-store"
    if token in caplog.text or "forbidden_times" in caplog.text:
        pytest.fail("Diagnostic de révocation divulgué", pytrace=False)
    assert sessions.verify_session(client.app.state.pool, token) is not None


def test_logout_unavailable_does_not_confirm_revocation(client, credentials, database):
    headers = login_headers(client, credentials)
    client.app.state.pool.close()
    response = client.post(LOGOUT, headers=headers)
    assert response.status_code == 503
    assert response.json() == {"detail": "Service indisponible"}
    assert response.headers["cache-control"] == "no-store"
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT revoked_at FROM auth.admin_sessions").fetchone() == (None,)
