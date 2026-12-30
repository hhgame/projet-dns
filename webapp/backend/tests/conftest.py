import pytest


@pytest.fixture(autouse=True)
def isolate_activity_settings(monkeypatch):
    # Les scénarios qui ouvrent le mode direct définissent ensuite leurs propres pairs.
    monkeypatch.delenv("ACTIVITY_MODE", raising=False)
    monkeypatch.delenv("ACTIVITY_DIRECT_IPS", raising=False)


@pytest.fixture
def local_config(monkeypatch):
    # Adresse de boucle locale du conteneur de test, sans serveur PostgreSQL.
    for name, value in {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "1",
        "DB_NAME": "test_only",
        "DB_USER": "dns_backend",
        "DB_PASSWORD": "fake-test-marker",
        "APP_ENV": "development",
    }.items():
        monkeypatch.setenv(name, value)
