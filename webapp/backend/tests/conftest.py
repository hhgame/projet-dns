import pytest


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
