import getpass
import secrets
import sys
import warnings
from unittest.mock import Mock

import psycopg
import pytest
from argon2.exceptions import HashingError

from app.cli import create_admin
from app.config import load_settings


ARGS = ["--username", "Operator"]


@pytest.fixture
def terminal(local_config, monkeypatch):
    monkeypatch.setenv("DB_USER", "dns_admin_cli")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    prompt = Mock()
    monkeypatch.setattr(getpass, "getpass", prompt)
    return prompt


def test_api_refuses_cli_role(terminal):
    with pytest.raises(RuntimeError, match="DB_USER"):
        load_settings()


@pytest.mark.parametrize("role", ["dns_backend", "dns_importer", "dns_proxy", "postgres"])
def test_cli_refuses_other_roles(terminal, monkeypatch, role):
    monkeypatch.setenv("DB_USER", role)
    assert create_admin.main(ARGS) == 1
    terminal.assert_not_called()


def test_no_password_argument_or_echo(capsys):
    marker = secrets.token_urlsafe()
    with pytest.raises(SystemExit) as exc:
        create_admin.main([*ARGS, "--password", marker])
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    if marker in out + err:
        pytest.fail("Argument sensible affiché", pytrace=False)


def test_rejects_redirected_input(terminal, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert create_admin.main(ARGS) == 1
    terminal.assert_not_called()


def test_no_visible_getpass_fallback(terminal):
    def fallback(prompt):
        warnings.warn("Unmasked", getpass.GetPassWarning)
        pytest.fail("La saisie visible aurait été utilisée")

    terminal.side_effect = fallback
    assert create_admin.main(ARGS) == 1


@pytest.mark.parametrize("failure", [EOFError, KeyboardInterrupt, OSError])
def test_interrupted_input(terminal, failure):
    terminal.side_effect = failure
    assert create_admin.main(ARGS) == 1


@pytest.mark.parametrize("short", [True, False])
def test_invalid_or_unconfirmed_input_never_reaches_database(terminal, monkeypatch, short):
    terminal.side_effect = [secrets.token_hex(7 if short else 8), secrets.token_hex(8)]
    connect = Mock()
    monkeypatch.setattr(psycopg, "connect", connect)
    assert create_admin.main(ARGS) == 1
    assert terminal.call_count == (1 if short else 2)
    connect.assert_not_called()


@pytest.mark.parametrize("failure", [HashingError, psycopg.OperationalError, psycopg.errors.UniqueViolation])
def test_errors_never_print_credentials_or_diagnostics(terminal, monkeypatch, capsys, failure):
    marker = secrets.token_urlsafe()
    terminal.return_value = marker
    error = Mock(side_effect=failure(marker))
    if failure is HashingError:
        monkeypatch.setattr(create_admin, "hash_password", error)
    else:
        monkeypatch.setattr(psycopg, "connect", error)
    assert create_admin.main(ARGS) == 1
    out, err = capsys.readouterr()
    if out or not err or any(value in err for value in (marker, "fake-test-marker", "$argon2", "Traceback")):
        pytest.fail("Diagnostic non filtré", pytrace=False)
