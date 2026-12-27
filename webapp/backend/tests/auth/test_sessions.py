import hashlib
import secrets
import traceback
from dataclasses import asdict
from unittest.mock import MagicMock

import psycopg
import pytest
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

from app.auth import queries, sessions

ACCOUNT = queries.LoginAccount(42, "operator", "test-only")


@pytest.fixture
def pool():
    pool = MagicMock()
    pool.connection.return_value.__enter__.return_value.info.user = "dns_backend"
    return pool


def test_issued_tokens_and_only_binary_digest_goes_to_sql(pool, monkeypatch):
    generate = MagicMock(wraps=secrets.token_urlsafe)
    monkeypatch.setattr(sessions.secrets, "token_urlsafe", generate)
    captured = []

    def insert(connection, account, digest, seconds):
        assert (account, seconds) == (ACCOUNT, 900)
        captured.append(digest)
        return True

    monkeypatch.setattr(sessions.queries, "insert_session", insert)
    issued = [sessions.create_session(pool, ACCOUNT) for _ in range(2)]
    assert [call.args for call in generate.call_args_list] == [(32,), (32,)]
    assert len(set(captured)) == 2
    for secret, digest in zip(issued, captured, strict=True):
        raw = secret.get_secret_value()
        assert len(raw) == 43
        if raw in str(secret) + repr(secret) or digest != hashlib.sha256(raw.encode()).digest():
            pytest.fail("Masquage ou empreinte incorrecte", pytrace=False)


def test_identity_contains_no_session_material(pool, monkeypatch):
    monkeypatch.setattr(sessions.queries, "find_session_admin", lambda *_: (42, "operator"))
    identity = sessions.verify_session(pool, secrets.token_urlsafe(32))
    assert asdict(identity) == {"admin_id": 42, "username": "operator", "role": "ADMIN"}
    assert "operator" not in repr(identity)


@pytest.mark.parametrize("value", ["", " ", "a" * 42, "a" * 44, "é" * 43, "a" * 42 + " "])
def test_invalid_format_never_uses_pool(pool, value):
    assert sessions.verify_session(pool, value) is None
    assert not sessions.revoke_session(pool, value)
    pool.connection.assert_not_called()


@pytest.mark.parametrize("role", ["dns_admin_cli", "dns_importer", "dns_proxy", "postgres"])
def test_wrong_role_stops_before_sql(pool, role):
    connection = pool.connection.return_value.__enter__.return_value
    connection.info.user = role
    with pytest.raises(sessions.SessionStoreError):
        sessions.create_session(pool, ACCOUNT)
    connection.execute.assert_not_called()


@pytest.mark.parametrize("failure", [
    psycopg.OperationalError, psycopg.InterfaceError, PoolClosed, PoolTimeout, TooManyRequests,
])
def test_outage_is_not_an_invalid_session(pool, failure):
    pool.connection.side_effect = failure()
    token = secrets.token_urlsafe(32)
    with pytest.raises(sessions.SessionUnavailable):
        sessions.verify_session(pool, token)
    with pytest.raises(sessions.SessionUnavailable):
        sessions.revoke_session(pool, token)


@pytest.mark.parametrize("stage", ["insert", "commit", "verify", "revoke"])
def test_no_credentials_in_errors_or_logs(pool, monkeypatch, capsys, caplog, stage):
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    monkeypatch.setattr(sessions.secrets, "token_urlsafe", lambda _: token)
    error = psycopg.DatabaseError(f"{token} {digest}")
    context = pool.connection.return_value
    if stage == "commit":
        context.__enter__.return_value.execute.return_value.rowcount = 1
        context.__exit__.side_effect = error
    else:
        context.__enter__.return_value.execute.side_effect = error
    with pytest.raises(sessions.SessionStoreError) as caught:
        if stage == "verify":
            sessions.verify_session(pool, token)
        elif stage == "revoke":
            sessions.revoke_session(pool, token)
        else:
            sessions.create_session(pool, ACCOUNT)
    out, err = capsys.readouterr()
    diagnostic = "".join(traceback.format_exception(caught.value)) + out + err + caplog.text
    if token in diagnostic or digest in diagnostic or caught.value.__context__ is not None:
        pytest.fail("Diagnostic de session non filtré", pytrace=False)
