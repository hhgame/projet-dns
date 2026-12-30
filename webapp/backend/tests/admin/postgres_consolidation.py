"""Conflits, traces du serveur jetable et interactions avec la journalisation DNS."""

import sys
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import psycopg
import pytest

from app.admin import domains, groups, lists
from tests.admin.postgres_domains import add, page
from tests.admin.postgres_lists import FIELDS, call
from tests.postgres_roles import connect, copy_for_writes


def test_legacy_long_name_and_renaming(api):
    _, database, _ = api
    legacy = "古" * 256
    with connect("dns_backend", database) as db:
        key = db.execute("""
            INSERT INTO lists(name, list_type, enabled) VALUES (%s, 'blacklist', false) RETURNING id
        """, (legacy,)).fetchone()[0]
    assert call(api, "GET", 200)[-1]["name"] == legacy
    assert call(api, "PATCH", 200, key, {"enabled": True})["name"] == legacy
    assert call(api, "PATCH", 200, key, {**FIELDS, "name": legacy})["name"] == legacy
    name = "校" * 254 + "😀"
    call(api, "PATCH", 422, key, {"name": name + "a", "enabled": False})
    unchanged = call(api, "GET", 200)[-1]
    assert unchanged["enabled"] and unchanged["name"] == legacy
    assert call(api, "PATCH", 200, key, {"name": f"  {name}  "})["name"] == name
    created = call(api, "POST", 201, data={**FIELDS, "name": "  " + "é" * 255})
    assert created["name"] == "é" * 255


def test_duplicate_inserts_do_not_log_values(api):
    _, database, _ = api
    name = "list-" + uuid4().hex
    domain = uuid4().hex + ".example"
    fields = {**FIELDS, "name": name}
    key = call(api, "POST", 201, data=fields)["id"]
    add(api, key, domain)
    conflict = {"detail": "Conflit de configuration."}
    assert call(api, "POST", 409, data=fields) == conflict
    assert add(api, key, domain.upper() + ".", 409) == conflict

    # Témoin positif après les deux requêtes : attendre la collecte d'une vraie
    # violation, puis ne lire que des booléens, jamais le contenu du journal.
    marker = "rename-" + uuid4().hex
    call(api, "POST", 201, data={**FIELDS, "name": marker})
    assert call(api, "PATCH", 409, key, {"name": marker}) == conflict
    with connect("postgres", database) as owner:
        def logged(value):
            return owner.execute(
                "SELECT strpos(pg_read_file(pg_current_logfile()), %s) > 0", (value,)
            ).fetchone()[0]

        deadline = monotonic() + 3
        while not logged(marker):
            if monotonic() >= deadline:
                pytest.fail("Diagnostic témoin du renommage absent")
            sleep(0.02)
        assert (logged(name), logged(domain)) == (False, False)
    assert page(api, key)["total"] == 1


@pytest.fixture
def proxy_db(monkeypatch):
    database = copy_for_writes("stats_test")
    monkeypatch.syspath_prepend("/proxy")
    for name, value in {
        "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": database,
        "DB_USER": "dns_proxy", "DB_PASSWORD": "test-dns_proxy",
        "PGOPTIONS": "-c lock_timeout=500ms -c statement_timeout=3s",
    }.items():
        monkeypatch.setenv(name, value)
    with patch.dict(sys.modules):
        sys.modules.pop("db", None)
        import db as proxy

        proxy.init_db()
        try:
            with connect("dns_backend", database) as backend:
                backend.execute("SET statement_timeout = '4s'")
                yield proxy, backend
        finally:
            proxy.close_db()


def test_list_removed_between_decision_and_log(proxy_db):
    proxy, db = proxy_db
    ip, host = "192.0.2.1", "ads.example.com"
    decision = proxy.evaluate_query(ip, host)
    assert decision[0] and decision[4] is not None
    with db.transaction():
        lists.delete_list(db, decision[4])
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as failure:
        proxy.log_query(ip, host, "A", *decision)
    assert failure.value.diag.constraint_name == "query_logs_matched_list_id_fkey"
    assert db.execute("SELECT count(*) FROM query_logs").fetchone() == (0,)


def test_group_lock_effect_on_foreign_keys(proxy_db):
    proxy, db = proxy_db
    ip, host = "192.0.2.1", "unlisted.example"
    decision = proxy.evaluate_query(ip, host)
    group = decision[2]
    assert group and decision[4] is None
    with db.transaction():
        db.execute("SELECT id FROM dns_groups WHERE id=%s FOR UPDATE", (group,))
        with pytest.raises(psycopg.errors.LockNotAvailable):
            proxy.log_query(ip, host, "A", *decision)
    with db.transaction():
        db.execute("SELECT id FROM dns_groups WHERE id=%s FOR NO KEY UPDATE", (group,))
        proxy.log_query(ip, host, "A", *decision)
    assert db.execute("SELECT count(*) FROM query_logs").fetchone() == (1,)


def test_no_key_update_alone_allows_first_client_assignment(proxy_db):
    _, db = proxy_db
    group = db.execute("SELECT id FROM dns_groups WHERE mode='whitelist'").fetchone()[0]
    with connect("dns_backend", db.info.dbname) as writer, db.transaction():
        db.execute("SELECT id FROM dns_groups WHERE id=%s FOR NO KEY UPDATE", (group,))
        writer.execute("SET lock_timeout = '500ms'")
        writer.execute("INSERT INTO clients(ip_address,group_id) VALUES ('192.0.2.9',%s)", (group,))
        assert db.execute("SELECT count(*) FROM clients WHERE group_id=%s", (group,)).fetchone() == (1,)


def test_log_during_protected_change(proxy_db):
    proxy, db = proxy_db
    ip, host = "192.0.2.5", "other.example"
    group = db.execute("SELECT id FROM dns_groups WHERE mode='whitelist'").fetchone()[0]
    db.execute("INSERT INTO clients(ip_address,group_id) VALUES (%s,%s)", (ip, group))
    key = db.execute("SELECT list_id FROM group_lists WHERE group_id=%s", (group,)).fetchone()[0]
    other = db.execute("INSERT INTO lists(name,list_type) VALUES ('Other','whitelist') RETURNING id").fetchone()[0]
    db.execute("INSERT INTO group_lists VALUES (%s,%s)", (group, other))
    db.execute("INSERT INTO domains(list_id,domain) VALUES (%s,%s)", (other, host))
    with db.transaction():
        lists.update_list(db, key, {"enabled": False})
        decision = proxy.evaluate_query(ip, host)
        assert decision[4] == other
        proxy.log_query(ip, host, "A", *decision)
        # La FK vers la liste modifiée elle-même reste bloquée jusqu'au COMMIT.
        original = proxy.evaluate_query(ip, "example.org")
        assert original[4] == key
        with pytest.raises(psycopg.errors.LockNotAvailable):
            proxy.log_query(ip, "example.org", "A", *original)
    assert db.execute("SELECT matched_list_id FROM query_logs").fetchall() == [(other,)]


def test_last_whitelist_keeps_first_assignment_blocked():
    database = copy_for_writes("stats_test")
    with connect("dns_backend", database) as db, connect("dns_backend", database) as writer:
        group, key = db.execute("""
            SELECT g.id, gl.list_id FROM dns_groups g JOIN group_lists gl ON gl.group_id=g.id
            WHERE g.mode='whitelist'
        """).fetchone()
        writer.execute("SET lock_timeout = '500ms'")
        with db.transaction():
            lists.update_list(db, key, {"enabled": False})
            with pytest.raises(psycopg.errors.LockNotAvailable):
                writer.execute("INSERT INTO clients(ip_address,group_id) VALUES ('192.0.2.9',%s)", (group,))


def wait_for_writer(db, role):
    """Attendre le blocage d'une connexion du proxy ou d'Uvicorn par cette transaction."""
    deadline = monotonic() + 3
    while monotonic() < deadline:
        db.execute("SELECT pg_stat_clear_snapshot()")
        if db.execute("""
            SELECT EXISTS (
                SELECT FROM pg_stat_activity WHERE datname=current_database() AND usename=%s
                AND pg_backend_pid() = ANY(pg_blocking_pids(pid))
            )
        """, (role,)).fetchone()[0]:
            return
        sleep(0.01)
    pytest.fail("Aucune attente de verrou de l'écriture concurrente")


def test_last_whitelist_does_not_deadlock_dns_log(proxy_db):
    proxy, db = proxy_db
    ip, host = "192.0.2.3", "example.org"
    db.execute("INSERT INTO clients(ip_address,group_id) SELECT %s,id FROM dns_groups WHERE mode='whitelist'", (ip,))
    decision = proxy.evaluate_query(ip, host)
    group, key = decision[2], decision[4]
    assert group and key and not decision[0]
    with ThreadPoolExecutor(1) as worker:
        with pytest.raises(lists.ListConflict), db.transaction():
            # Intercaler le journal après le verrou de liste. PostgreSQL a
            # déjà contrôlé sa FK vers le groupe quand il attend la liste.
            lists.lock_list(db, key)
            pending = worker.submit(proxy.log_query, ip, host, "A", *decision)
            wait_for_writer(db, "dns_proxy")
            lists.update_list(db, key, {"enabled": False})
        pending.result(timeout=4)
    assert db.execute("SELECT group_id, matched_list_id FROM query_logs").fetchall() == [(group, key)]
    assert proxy.evaluate_query(ip, host) == decision


def wait_for_blocked(observer, *connections):
    """Attendre une contention constatée par PostgreSQL, pas un délai supposé."""
    deadline = monotonic() + 3
    while monotonic() < deadline:
        if all(observer.execute("SELECT cardinality(pg_blocking_pids(%s)) > 0",
                                (conn.info.backend_pid,)).fetchone()[0] for conn in connections):
            return
        sleep(0.01)
    pytest.fail("Attente de verrou non observée")


def test_whitelist_rename_and_dns_log_do_not_deadlock(api, dns):
    ip, host = "192.0.2.3", "example.org"
    with (connect("dns_backend", api[1]) as db, connect("dns_backend", api[1]) as editor,
          ThreadPoolExecutor(2) as workers):
        db.execute("SET statement_timeout = '2s'")
        editor.execute("SET statement_timeout = '2s'")
        db.execute("INSERT INTO clients(ip_address,group_id) SELECT %s,id FROM dns_groups WHERE mode='whitelist'", (ip,))
        decision = dns.evaluate_query(ip, host)
        group, original, key = decision[2:5]
        assert group and key and not decision[0]

        def rename():
            with editor.transaction():
                return groups.update(editor, group, {"name": "Campus"})

        with pytest.raises(lists.ListConflict) as conflict, db.transaction():
            lists.lock_list(db, key)
            log = workers.submit(dns.log_query, ip, host, "A", *decision)
            wait_for_writer(db, "dns_proxy")
            edit = workers.submit(rename)
            wait_for_blocked(db, editor)
            # Le groupe attend le journal, lui-même bloqué par cette liste.
            # Le premier verrou de groupe doit refuser sans fermer le cycle.
            lists.update_list(db, key, {"enabled": False})
        assert isinstance(conflict.value.__context__, psycopg.errors.LockNotAvailable)
        log.result(timeout=5)
        assert edit.result(timeout=5).name == "Campus"
        assert db.execute("SELECT group_id,group_name,matched_list_id FROM query_logs").fetchall() == [
            (group, original, key)
        ]
        assert db.execute("SELECT enabled FROM lists WHERE id=%s", (key,)).fetchone() == (True,)
        assert dns.evaluate_query(ip, host)[2:5] == (group, "Campus", key)


def write(db, operation, *args):
    try:
        with db.transaction():
            db.execute("SET LOCAL statement_timeout = '6s'")
            operation(db, *args)
        return "committed"
    except lists.ListConflict:
        return "conflict"


@pytest.mark.parametrize("other_action", ["disable", "delete"])
def test_mixed_whitelist_removals(other_action):
    database = copy_for_writes("stats_test")
    with (connect("dns_backend", database) as setup, connect("dns_backend", database) as first,
          connect("dns_backend", database) as second, ThreadPoolExecutor(max_workers=2) as workers):
        setup.execute("SET statement_timeout = '6s'")
        # Deux groupes en service partagent deux whitelists non vides.
        default = setup.execute("UPDATE dns_groups SET mode='whitelist' WHERE is_default RETURNING id").fetchone()[0]
        setup.execute("DELETE FROM group_lists WHERE group_id=%s", (default,))
        setup.execute("INSERT INTO clients(ip_address,group_id) SELECT '192.0.2.1',id FROM dns_groups WHERE NOT is_default")
        key = setup.execute("SELECT id FROM lists WHERE list_type='whitelist'").fetchone()[0]
        setup.execute("INSERT INTO group_lists VALUES (%s,%s)", (default, key))
        setup.execute("DELETE FROM domains WHERE list_id=%s AND domain='example.org'", (key,))
        domain_id = setup.execute("SELECT id FROM domains WHERE list_id=%s", (key,)).fetchone()[0]
        other = setup.execute("INSERT INTO lists(name,list_type) VALUES ('Backup','whitelist') RETURNING id").fetchone()[0]
        setup.execute("INSERT INTO domains(list_id,domain) VALUES (%s,'backup.example')", (other,))
        setup.execute("INSERT INTO group_lists SELECT id,%s FROM dns_groups", (other,))

        with setup.transaction():
            # Bloquer les deux listes avant le départ. Le verrou de groupe est
            # désormais sans attente et ne peut plus servir de barrière.
            setup.execute("SELECT id FROM lists WHERE id IN (%s,%s) FOR UPDATE", (key, other))
            removal = workers.submit(write, first, domains.remove_domain, key, domain_id)
            if other_action == "disable":
                change = workers.submit(write, second, lists.update_list, other, {"enabled": False})
            else:
                change = workers.submit(write, second, lists.delete_list, other)
            wait_for_blocked(setup, first, second)
        assert sorted([removal.result(timeout=8), change.result(timeout=8)]) == ["committed", "conflict"]
        counts = setup.execute("""
            SELECT gl.group_id, count(DISTINCT l.id)
            FROM group_lists gl JOIN lists l ON gl.list_id=l.id JOIN domains d ON d.list_id=l.id
            WHERE l.enabled AND l.list_type='whitelist' GROUP BY gl.group_id
        """).fetchall()
        assert len(counts) == 2 and all(count == 1 for _, count in counts)


def test_remove_waits_for_add_and_sees_new_domain():
    database = copy_for_writes("stats_test")
    with (connect("dns_backend", database) as db, connect("dns_backend", database) as writer,
          ThreadPoolExecutor(max_workers=1) as workers):
        db.execute("SET statement_timeout = '6s'")
        db.execute("INSERT INTO clients(ip_address,group_id) SELECT '192.0.2.1',id FROM dns_groups WHERE mode='whitelist'")
        key = db.execute("SELECT id FROM lists WHERE list_type='whitelist'").fetchone()[0]
        db.execute("DELETE FROM domains WHERE list_id=%s AND domain='example.org'", (key,))
        old = db.execute("SELECT id FROM domains WHERE list_id=%s", (key,)).fetchone()[0]
        with db.transaction():
            assert domains.add_domain(db, key, "new.example").domain_count == 2
            removal = workers.submit(write, writer, domains.remove_domain, key, old)
            wait_for_blocked(db, writer)
        assert removal.result(timeout=8) == "committed"
        assert db.execute("SELECT domain FROM domains WHERE list_id=%s", (key,)).fetchall() == [("new.example",)]
