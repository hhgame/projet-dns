import pytest

from app.config import load_settings
from app.main import create_app

pytestmark = pytest.mark.usefixtures("local_config")


def test_settings_are_typed_and_masked():
    settings = load_settings()
    assert settings.db_user == "dns_backend"
    assert settings.db_port == 1
    assert "fake-test-marker" not in repr(settings)


@pytest.mark.parametrize("name", ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"])
def test_missing_setting(monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(RuntimeError, match=name) as error:
        create_app()
    assert "fake-test-marker" not in str(error.value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DB_HOST", " "),
        ("DB_PORT", "0"),
        ("DB_PORT", "65536"),
        ("DB_PORT", "abc"),
        ("DB_NAME", ""),
        ("DB_USER", "postgres"),
        ("DB_USER", "dns_proxy"),
        ("DB_PASSWORD", "  "),
        ("APP_ENV", "debug"),
        ("ACTIVITY_MODE", "trusted"),
        ("ACTIVITY_PROXY_IPS", "172.30.0.0/24"),
        ("ACTIVITY_PROXY_IPS", "172.30.0.2,"),
    ],
)
def test_invalid_setting(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError) as error:
        create_app()
    assert str(error.value) == "Configuration invalide pour " + name
