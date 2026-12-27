import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock
from unittest.mock import Mock

import psycopg
import pytest
from argon2.exceptions import VerificationError
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.auth import passwords, service, sessions
from app.auth.models import LoginRequest
from app.main import create_app

PATH = "/api/auth/login"


@pytest.fixture
def client(local_config):
    with TestClient(create_app()) as http:
        yield http


def check_error(response, status, *private):
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    if any(value in response.text for value in private):
        pytest.fail("Réponse contenant des données privées", pytrace=False)
    assert set(response.json()) == {"detail"}
    assert isinstance(response.json()["detail"], str)


@pytest.mark.parametrize("body", [
    None, [], {}, {"username": "abc"}, {"password": "abcdefgh"},
    {"username": 123, "password": "abcdefgh"},
    {"username": "abc", "password": 12345678},
    {"username": "abc", "password": True},
    {"username": "abc", "password": "abcdefgh", "role": "ADMIN"},
    {"username": "  ab ", "password": "abcdefgh"},
    {"username": "école", "password": "abcdefgh"},
    {"username": "a" * 65, "password": "abcdefgh"},
    {"username": "abc", "password": "1234567"},
    {"username": "abc", "password": "a" * 129},
    {"username": "abc", "password": "😀" * 64 + "a"},
    {"username": "abc", "password": "😀" * 3 + "a"},
])
def test_invalid_body(client, monkeypatch, body):
    authenticate = Mock()
    monkeypatch.setattr(client.app.state.login_service, "authenticate", authenticate)
    check_error(client.post(PATH, json=body), 422)
    authenticate.assert_not_called()


@pytest.mark.parametrize("kind", ["extra", "malformed", "binary", "form", "surrogate"])
def test_no_validation_echo(client, caplog, kind):
    marker = secrets.token_urlsafe()
    if kind == "extra":
        response = client.post(PATH, json={"username": "admin", "password": marker, marker: marker})
    elif kind == "form":
        response = client.post(PATH, data={"username": "admin", "password": marker})
    else:
        suffix = {"binary": b'\xff"}', "malformed": b'', "surrogate": b'\\ud800"}'}[kind]
        content = b'{"username":"admin","password":"' + marker.encode() + suffix
        response = client.post(PATH, content=content, headers={"Content-Type": "application/json"})
    check_error(response, 422, marker)
    if marker in caplog.text:
        pytest.fail("Saisie présente dans les journaux", pytrace=False)


@pytest.mark.parametrize("value", [" abcdef ", "a" * 128, "😀" * 4, "😀" * 64, " e\u0301 é 😀 "])
def test_angular_lengths_and_preservation(client, monkeypatch, value):
    def authenticate(pool, credentials):
        assert credentials.username == "operateur"
        assert credentials.password.get_secret_value() == value
        assert value not in repr(credentials)
        return None

    monkeypatch.setattr(client.app.state.login_service, "authenticate", authenticate)
    result = client.post(PATH, json={"username": "  OPERATEUR ", "password": value})
    check_error(result, 401)


@pytest.mark.parametrize(("error", "status"), [
    (psycopg.OperationalError, 503), (PoolTimeout, 503),
    (psycopg.DatabaseError, 500), (RuntimeError, 500),
])
def test_sanitized_failure(client, monkeypatch, caplog, error, status):
    marker = secrets.token_urlsafe()
    failure = Mock(side_effect=error("private-sql " + marker))
    monkeypatch.setattr(client.app.state.pool, "connection", failure)
    result = client.post(PATH, json={"username": "operator", "password": marker})
    check_error(result, status, marker, "private-sql", "Traceback")
    if marker in caplog.text or "private-sql" in caplog.text:
        pytest.fail("Diagnostic SQL journalisé", pytrace=False)


def test_unknown_user_verifies_dummy_even_if_it_matches(client, monkeypatch):
    monkeypatch.setattr(sessions, "find_login_account", lambda *_: None)
    insert = Mock()
    monkeypatch.setattr(sessions, "create_session", insert)
    verify = Mock(return_value=True)
    monkeypatch.setattr(passwords, "verify_password", verify)
    result = client.post(PATH, json={"username": "missing", "password": secrets.token_urlsafe()})
    check_error(result, 401)
    assert verify.call_count == 1
    assert verify.call_args.args[1].startswith("$argon2id$")
    insert.assert_not_called()


def test_sliding_window_and_retry_after(client, monkeypatch):
    now = 0.0
    monkeypatch.setattr(service, "monotonic", lambda: now)
    lookup = Mock(return_value=None)
    monkeypatch.setattr(sessions, "find_login_account", lookup)
    monkeypatch.setattr(passwords, "verify_password", lambda *_: False)

    def attempt(username):
        return client.post(PATH, json={"username": username, "password": secrets.token_urlsafe()})

    for now in (0, 1, 2, 3, 4):
        check_error(attempt("Operator"), 401)
    now = 4.2
    limited = attempt(" OPERATOR ")
    check_error(limited, 429)
    assert limited.headers["retry-after"] == "56"
    assert lookup.call_count == 5
    check_error(attempt("another"), 401)
    now = 60
    check_error(attempt("operator"), 401)
    assert attempt("Operator").headers["retry-after"] == "1"


def test_capacity_does_not_evict_active_counters(monkeypatch):
    now = 0
    monkeypatch.setattr(service, "monotonic", lambda: now)
    attempts = service.LoginAttempts(capacity=2)
    for _ in range(5):
        attempts.register("first")
    now = 10
    attempts.register("second")
    with pytest.raises(service.LoginLimited) as full:
        attempts.register("third")
    assert full.value.retry_after == 50
    with pytest.raises(service.LoginLimited):
        attempts.register("first")
    now = 60
    attempts.register("third")
    attempts.register("second")


def test_full_capacity_order_and_retry_after(monkeypatch):
    now = 0
    monkeypatch.setattr(service, "monotonic", lambda: now)
    attempts = service.LoginAttempts()
    attempts.register("first")
    now = 10
    attempts.register("second")
    now = 20
    for i in range(1022):
        attempts.register(f"user{i}")
    now = 30.25
    attempts.register("first")  # Son compteur reste actif jusqu’à 90,25.
    with pytest.raises(service.LoginLimited) as full:
        attempts.register("new")
    assert full.value.retry_after == 40
    now = 69.99
    with pytest.raises(service.LoginLimited) as almost:
        attempts.register("new")
    assert almost.value.retry_after == 1
    now = 70
    attempts.register("new")
    with pytest.raises(service.LoginLimited) as full_again:
        attempts.register("second")
    assert full_again.value.retry_after == 10


def test_verification_failure_is_private(client, monkeypatch, caplog):
    password = secrets.token_urlsafe()
    monkeypatch.setattr(sessions, "find_login_account", lambda *_: None)

    def broken_verify(self, encoded, supplied):
        raise VerificationError(f"{encoded} {supplied}")

    monkeypatch.setattr(passwords.PasswordHasher, "verify", broken_verify)
    response = client.post(PATH, json={"username": "operator", "password": password})
    check_error(response, 500, password, "$argon2")
    assert response.json() == {"detail": "Erreur interne"}
    if password in caplog.text or "$argon2" in caplog.text:
        pytest.fail("Diagnostic Argon2id divulgué", pytrace=False)


def test_concurrent_requests_share_one_counter(client, monkeypatch):
    monkeypatch.setattr(sessions, "find_login_account", lambda *_: None)
    monkeypatch.setattr(passwords, "verify_password", lambda *_: False)
    start = Barrier(10, timeout=5)

    def attempt(index):
        name = "operator" if index % 2 else " OPERATOR "
        start.wait()
        return client.post(PATH, json={"username": name, "password": secrets.token_urlsafe()}).status_code

    with ThreadPoolExecutor(max_workers=10) as executor:
        assert sorted(executor.map(attempt, range(10))) == [401] * 5 + [429] * 5


def test_two_checks_maximum(monkeypatch):
    login = service.LoginService()
    lock, release, two_running = Lock(), Event(), Event()
    active = peak = 0
    start = Barrier(6, timeout=5)

    def verify(*args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(active, peak)
            if active == 2:
                two_running.set()
        assert release.wait(5)
        with lock:
            active -= 1
        return False

    def attempt(index):
        credentials = LoginRequest(username=f"user{index}", password=secrets.token_urlsafe())
        start.wait()
        return login.authenticate(None, credentials)

    monkeypatch.setattr(sessions, "find_login_account", lambda *_: None)
    monkeypatch.setattr(passwords, "verify_password", verify)
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = [executor.submit(attempt, i) for i in range(6)]
        try:
            assert two_running.wait(5)
        finally:
            release.set()
        assert all(f.result() is None for f in futures)
    assert peak == 2


def test_openapi_contract(client):
    spec = client.get("/api/openapi.json").json()
    assert set(spec["paths"][PATH]) == {"post"}
    operation = spec["paths"][PATH]["post"]
    assert not operation.get("security") and not operation.get("parameters")
    assert operation["requestBody"]["required"]
    assert set(operation["requestBody"]["content"]) == {"application/json"}
    assert set(operation["responses"]) == {"200", "401", "422", "429", "500", "503"}
    assert "Retry-After" in operation["responses"]["429"]["headers"]
    request = spec["components"]["schemas"]["LoginRequest"]
    response = spec["components"]["schemas"]["LoginResponse"]
    assert not request["additionalProperties"] and not response["additionalProperties"]
    assert set(request["required"]) == {"username", "password"}
    assert request["properties"]["password"]["writeOnly"]
    assert set(response["required"]) == {"username", "role", "token_type", "access_token", "expires_in"}
