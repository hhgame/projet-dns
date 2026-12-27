"""Tests sur des copies jetables de la migration, sans configuration du projet."""

from datetime import timedelta
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from app.admin.dashboard import read_dashboard
from app.admin.logs import read_logs
from app.admin.schema import LogsQuery
from app.stats.queries import read_public_counts

LOCAL = {"host": "127.0.0.1", "port": 55432, "connect_timeout": 3}
HOUR = timedelta(hours=1)
TICK = timedelta(microseconds=1)


@pytest.fixture
def db():
    # Le compte de préparation ne sert qu'à cloner la base modèle du conteneur.
    name = "test_" + uuid4().hex
    with psycopg.connect(
        **LOCAL, dbname="postgres", user="postgres", password="test-postgres", autocommit=True
    ) as setup:
        setup.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE stats_test").format(sql.Identifier(name))
        )
        setup.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
        setup.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO dns_backend, dns_proxy").format(sql.Identifier(name))
        )
    with psycopg.connect(**LOCAL, dbname=name, user="dns_backend", password="test-dns_backend") as connection:
        assert connection.execute("SELECT current_user").fetchone()[0] == "dns_backend"
        yield connection


@pytest.fixture
def now(db):
    return db.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]


def insert(db, rows):
    # Le proxy écrit dans une autre transaction, comme dans le projet.
    with psycopg.connect(**LOCAL, dbname=db.info.dbname, user="dns_proxy", password="test-dns_proxy") as proxy:
        with proxy.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO query_logs
                    (timestamp, client_ip, domain, action, group_name, qtype)
                VALUES (%s, %s, %s, %s, %s, 'AAAA')
            """, rows)


def page(db, **filters):
    return read_logs(db, LogsQuery.model_validate({
        "limit": "10", "offset": "0", "order": "desc", **filters,
    }))


def test_root_domain_is_normalized_before_grouping_and_filtering(db, now):
    stored = ["", ".", "www.example", "localhost"]
    insert(db, [
        (now - HOUR, "192.0.2.1", domain, "BLOCKED", "Default")
        for domain in stored
    ])
    stats = read_dashboard(db)
    assert (stats.total, stats.blocked, stats.allowed) == (4, 4, 0)
    assert [(d.domain, d.hits) for d in stats.top_blocked] == [
        (".", 2), ("localhost", 1), ("www.example", 1)
    ]
    assert [q.domain for q in stats.recent_queries] == ["localhost", "www.example", ".", "."]
    assert [r.domain for r in page(db, order="asc").items] == [".", ".", "www.example", "localhost"]
    # Le filtre Angular reste une recherche littérale par fragment.
    result = page(db, domain=".", order="asc")
    assert result.total == 3
    assert [r.domain for r in result.items] == [".", ".", "www.example"]
    assert page(db, domain="EXAMPLE").total == 1
    assert [r[0] for r in db.execute("SELECT domain FROM query_logs ORDER BY id")] == stored


def test_empty(db):
    stats = read_dashboard(db)
    assert (stats.total, stats.allowed, stats.blocked) == (0, 0, 0)
    assert (stats.total_groups, stats.total_clients, stats.active_lists) == (2, 0, 2)
    assert "block_rate" not in stats.model_dump(mode="json")
    assert len(stats.timeline) == 24 and not any(p.allowed or p.blocked for p in stats.timeline)
    assert stats.top_blocked == stats.top_clients == stats.recent_queries == []
    assert page(db).model_dump() == {"total": 0, "items": []}


@pytest.mark.parametrize(("action", "rate"), [("ALLOWED", 0), ("BLOCKED", 100)])
def test_uniform_traffic(db, now, action, rate):
    insert(db, [(now - HOUR, "192.0.2.1", "a.example", action, "Default")] * 3)
    stats = read_dashboard(db)
    assert stats.total == 3 and stats.block_rate == rate
    assert stats.top_clients[0].total == 3
    assert stats.top_clients[0].blocked == stats.blocked
    assert [d.hits for d in stats.top_blocked] == ([3] if rate else [])


def test_window_configuration_and_gaps(db, now):
    db.execute("SET LOCAL TIME ZONE 'Europe/Paris'")
    db.execute("UPDATE lists SET enabled = false WHERE list_type = 'whitelist'")
    db.execute("""
        INSERT INTO clients (ip_address, group_id)
        SELECT '192.0.2.99', id FROM dns_groups WHERE is_default
    """)
    insert(db, [
        (now - age, "2001:db8::1", "a.example", action, "Default")
        for age, action in [
            (24 * HOUR + TICK, "BLOCKED"), (24 * HOUR, "ALLOWED"),
            (23 * HOUR, "BLOCKED"), (TICK, "ALLOWED"),
            (timedelta(0), "ALLOWED"), (-HOUR, "BLOCKED"),
        ]
    ])
    stats = read_dashboard(db)
    assert stats.total == read_public_counts(db)["total"] == 3
    assert (stats.allowed, stats.blocked, stats.block_rate) == (2, 1, 33.33)
    assert (stats.total_groups, stats.total_clients, stats.active_lists) == (2, 1, 1)
    assert [p.timestamp for p in stats.timeline] == [now - i * HOUR for i in range(24, 0, -1)]
    assert [(p.allowed, p.blocked) for p in stats.timeline] == (
        [(1, 0), (0, 1)] + [(0, 0)] * 21 + [(1, 0)]
    )
    assert [q.timestamp for q in stats.recent_queries] == [now - TICK, now - 23*HOUR, now - 24*HOUR]
    assert stats.top_blocked[0].hits == 1
    assert stats.top_clients[0].total == 3
    assert str(stats.top_clients[0].client_ip) == "2001:db8::1"
    assert stats.model_dump(mode="json")["timeline"][0]["timestamp"].endswith("Z")


def test_rankings_and_latest_ties(db, now):
    insert(db, [
        (now - HOUR, f"192.0.2.{i}", f"d{i}.example", "BLOCKED", "Default")
        for i in [9, 8, 7, 6, 5, 4, 3, 10, 9]
    ])
    stats = read_dashboard(db)
    assert [d.domain for d in stats.top_blocked] == [
        "d9.example", "d10.example", "d3.example", "d4.example", "d5.example"
    ]
    assert [str(c.client_ip) for c in stats.top_clients] == [
        "192.0.2.9", "192.0.2.3", "192.0.2.4", "192.0.2.5", "192.0.2.6"
    ]
    assert [q.domain for q in stats.recent_queries] == [
        "d9.example", "d10.example", "d3.example", "d4.example", "d5.example"
    ]


@pytest.mark.parametrize("order", ["asc", "desc"])
def test_filtered_pagination(db, now, order):
    insert(db, [
        (now - HOUR, "192.0.2.1", "a.example", "ALLOWED", "Default")
    ] * 11 + [(now - HOUR, "192.0.2.2", "b.example", "BLOCKED", "Default")])
    pages = [page(db, offset=i, order=order, action="ALLOWED") for i in (0, 10, 20)]
    assert [p.total for p in pages] == [11, 11, 11]
    assert [len(p.items) for p in pages] == [10, 1, 0]
    assert [r.id for p in pages for r in p.items] == sorted(range(1, 12), reverse=order == "desc")


def test_combined_filters_and_bounds(db, now):
    target = (now - HOUR, "2001:db8::17", "media.example", "BLOCKED", "Étudiants & invités")
    rows = [target]
    for index, value in enumerate([now, "192.0.2.17", "other.example", "ALLOWED", "Invités"]):
        rows.append((*target[:index], value, *target[index+1:]))
    rows.append((now - HOUR - TICK, *target[1:]))
    insert(db, rows)
    result = page(db, **{
        "ip": "DB8::17", "domain": "MedIA", "group_name": "tUDiants &",
        "action": "BLOCKED", "from": (now - HOUR).isoformat(), "to": now.isoformat(),
    })
    assert result.total == 1 and result.items[0].id == 1
    assert result.model_dump(mode="json")["items"][0]["client_ip"] == "2001:db8::17"
    assert page(db, ip="192.0.2.").total == 1
    assert page(db, ip="/128").total == 0
    assert page(db, order="asc").items[0].timestamp == now - HOUR - TICK
    assert page(db).items[0].timestamp == now


def test_literal_search(db, now):
    insert(db, [
        (now - HOUR, "192.0.2.1", "_srv.example", "ALLOWED", "100% invités"),
        (now - HOUR, "192.0.2.2", "asrv.example", "ALLOWED", "100 invités"),
    ])
    assert page(db, domain="_").total == 1
    assert page(db, group_name="%").total == 1
    assert page(db, domain="' OR TRUE --").total == 0


def test_historical_names(db):
    with psycopg.connect(**LOCAL, dbname=db.info.dbname, user="dns_proxy", password="test-dns_proxy") as proxy:
        proxy.execute("""
            INSERT INTO query_logs (client_ip, domain, qtype, action, reason,
                                    group_id, group_name, matched_list_id, matched_list_name)
            SELECT '192.0.2.17', 'test.example', 'A', 'BLOCKED', 'blacklist:Blacklist Locale',
                   g.id, g.name, l.id, l.name
            FROM dns_groups g CROSS JOIN lists l WHERE g.is_default AND l.list_type = 'blacklist'
        """)
    db.execute("UPDATE dns_groups SET name = 'Renommé' WHERE is_default")
    db.execute("DELETE FROM lists WHERE list_type = 'blacklist'")
    entry = page(db, group_name="default").items[0]
    assert entry.matched_list_name == "Blacklist Locale"
    assert entry.group_name == "Default"
    assert page(db, group_name="Renommé").total == 0
    assert entry.reason == "blacklist:Blacklist Locale"
