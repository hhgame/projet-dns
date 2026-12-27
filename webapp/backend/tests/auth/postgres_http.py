"""Parcours réel sur la boucle locale du lanceur PostgreSQL jetable."""

import hashlib
import os
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx2
import pytest

from app.auth.sessions import verify_session
from tests.auth.postgres_cli import run_cli
from tests.auth.postgres_sessions import backend_pool
from tests.postgres_roles import connect, copy_for_writes


@contextmanager
def running_api(database, private):
    env = dict(os.environ, APP_ENV="development", DB_HOST="127.0.0.1", DB_PORT="55432",
               DB_NAME=database, DB_USER="dns_backend", DB_PASSWORD="test-dns_backend")
    with subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory",
         "--no-access-log", "--no-proxy-headers"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    ) as process:
        try:
            with httpx2.Client(base_url="http://127.0.0.1:8000/api/", trust_env=False) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        pytest.fail("Démarrage Uvicorn impossible")
                    try:
                        if client.get("health/ready").status_code == 200:
                            break
                    except httpx2.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    pytest.fail("API indisponible")
                yield client
        finally:
            process.terminate()
            try:
                output, _ = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                pytest.fail("Arrêt Uvicorn impossible")
            if any(value in output for value in private):
                pytest.fail("Trace Uvicorn non confidentielle", pytrace=False)


def test_real_login_logout_restart_and_expiry():
    database = copy_for_writes("stats_test")
    password = secrets.token_urlsafe()
    code, _ = run_cli(database, "Operator", password, password)
    assert code == 0
    private = [password, "$argon2", "test-dns_backend", "Traceback"]

    def login(client):
        response = client.post("auth/login", json={"username": "operator", "password": password})
        assert response.status_code == 200
        data = response.json()
        token = data.pop("access_token")
        private.extend([token, hashlib.sha256(token.encode()).hexdigest()])
        assert data == {"username": "operator", "role": "ADMIN", "token_type": "Bearer", "expires_in": 900}
        return token

    def logout(client, token, status):
        response = client.post("auth/logout", headers={"Authorization": "Bearer " + token})
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
        if status == 204:
            assert not response.content
        else:
            assert response.headers["www-authenticate"] == "Bearer"
            assert response.json() == {"detail": "Session invalide."}

    with backend_pool(database) as pool:
        with running_api(database, private) as client:
            first = login(client)
            assert verify_session(pool, first).username == "operator"
            second = login(client)
            logout(client, first, 204)
            logout(client, first, 401)
            assert verify_session(pool, first) is None
            assert verify_session(pool, second).username == "operator"
            assert client.get("public/stats").status_code == 200

        with running_api(database, private) as client:
            logout(client, first, 401)
            assert verify_session(pool, second).username == "operator"
            with connect("postgres", database) as owner:
                changed = owner.execute("""
                    UPDATE auth.admin_sessions SET created_at = now() - interval '900 seconds',
                                                   expires_at = now()
                    WHERE revoked_at IS NULL
                """)
                assert changed.rowcount == 1
            assert verify_session(pool, second) is None
            logout(client, second, 401)
            assert client.get("public/stats").status_code == 200
