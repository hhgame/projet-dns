import secrets

import pytest
from argon2 import Type, extract_parameters

from app.auth.passwords import PasswordVerificationError, hash_password, valid_new_password, verify_password
from app.auth.usernames import normalize_username


@pytest.mark.parametrize(("raw", "canonical"), [
    ("ABC", "abc"), ("  Admin.Test_2-3  ", "admin.test_2-3"), ("A" * 64, "a" * 64),
])
def test_username_normalization(raw, canonical):
    assert normalize_username(raw) == canonical


@pytest.mark.parametrize("raw", ["", "  ", " ab ", "A" * 65, "a b", "école", "Key", "a/b", "a'b"])
def test_invalid_username(raw):
    with pytest.raises(ValueError):
        normalize_username(raw)


@pytest.mark.parametrize(("value", "valid"), [
    ("a" * 14, False), ("a" * 15, True), ("a" * 128, True), ("a" * 129, False),
    (" " + "é" * 13 + " ", True), ("😀" * 14, False), ("😀" * 15, True),
    ("😀" * 64, True), ("😀" * 64 + "a", False), ("a" * 15 + "\ud800", False),
    ("a" * 15 + "\n", False), ("a" * 15 + "\r", False),
], ids=[
    "short", "minimum", "maximum", "long", "spaces", "short-unicode", "minimum-unicode",
    "maximum-utf16", "long-utf16", "surrogate", "newline", "carriage-return",
])
def test_creation_limits(value, valid):
    assert valid_new_password(value) is valid


def test_argon2id_parameters_salt_and_exact_verification():
    password = " é😀" + secrets.token_urlsafe() + " "
    encoded = hash_password(password)
    params = extract_parameters(encoded)
    assert params.type == Type.ID
    assert (params.memory_cost, params.time_cost, params.parallelism) == (19 * 1024, 2, 1)
    if encoded == hash_password(password):
        pytest.fail("Sel réutilisé", pytrace=False)
    if not verify_password(password, encoded):
        pytest.fail("Vérification refusée", pytrace=False)
    for wrong in (password.strip(), password + "x", password.replace("é", "e\u0301")):
        if verify_password(wrong, encoded):
            pytest.fail("Mot de passe différent accepté", pytrace=False)


@pytest.mark.parametrize("invalid", ["", "invalid", "$argon2id$invalid", "$argon2id$é"])
def test_malformed_hash_is_rejected(invalid):
    with pytest.raises(PasswordVerificationError) as error:
        verify_password(secrets.token_urlsafe(), invalid)
    assert error.value.__context__ is None
