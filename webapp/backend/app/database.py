import logging

from psycopg_pool import ConnectionPool

from .config import Settings


def create_pool(settings: Settings) -> ConnectionPool:
    # Les diagnostics bruts du pool peuvent contenir des détails de connexion.
    logging.getLogger("psycopg.pool").disabled = True
    return ConnectionPool(
        kwargs={
            "host": settings.db_host,
            "port": settings.db_port,
            "dbname": settings.db_name,
            "user": settings.db_user,
            "password": settings.db_password.get_secret_value(),
            "connect_timeout": 3,
            "options": "-c statement_timeout=2000",
        },
        min_size=0,
        max_size=5,
        timeout=3,
        max_waiting=10,
        open=False,
    )
