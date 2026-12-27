"""Exécuter uniquement dans le réseau local du PostgreSQL jetable de test."""

import psycopg
import pytest

from app.stats.queries import read_public_counts


@pytest.fixture
def db():
    # Aucune variable de connexion du projet. Les tables temporaires sont propres
    # à chaque session et CURRENT_TIMESTAMP reste fixe dans la transaction.
    with psycopg.connect(
        host="127.0.0.1", port=55432, dbname="temp_stats", user="dns_backend",
        password="test-dns_backend",
        connect_timeout=3,
    ) as connection:
        connection.execute("""
            CREATE TEMP TABLE query_logs (timestamp timestamptz, action text);
            CREATE TEMP TABLE lists (id bigint PRIMARY KEY, enabled boolean, list_type text);
            CREATE TEMP TABLE domains (list_id bigint, domain text);
        """)
        yield connection


def test_empty_database(db):
    assert read_public_counts(db) == dict(
        total=0, allowed=0, blocked=0, active_lists=0, total_domains=0
    )


def test_current_configuration_without_traffic(db):
    db.execute("""
        INSERT INTO lists VALUES
            (1, true, 'blacklist'), (2, true, 'whitelist'),
            (3, false, 'blacklist'), (4, true, 'blacklist');
        INSERT INTO domains VALUES
            (1, 'a.example'), (2, 'a.example'), (2, 'b.example'),
            (3, 'c.example'), (3, 'b.example');
    """)
    assert read_public_counts(db) == dict(
        total=0, allowed=0, blocked=0, active_lists=3, total_domains=2
    )


def test_rolling_window_includes_start_excludes_end(db):
    # Les bornes restent valables même si la session SQL n'affiche pas l'UTC.
    db.execute("SET LOCAL TIME ZONE 'Europe/Paris'")
    db.execute("""
        INSERT INTO query_logs VALUES
            (CURRENT_TIMESTAMP - INTERVAL '24 hours 1 microsecond', 'BLOCKED'),
            (CURRENT_TIMESTAMP - INTERVAL '24 hours', 'ALLOWED'),
            (CURRENT_TIMESTAMP - INTERVAL '2 hours', 'ALLOWED'),
            (CURRENT_TIMESTAMP - INTERVAL '1 microsecond', 'BLOCKED'),
            (CURRENT_TIMESTAMP, 'ALLOWED'),
            (CURRENT_TIMESTAMP + INTERVAL '1 hour', 'BLOCKED');
    """)
    assert read_public_counts(db) == dict(
        total=3, allowed=2, blocked=1, active_lists=0, total_domains=0
    )
