"""Interactions entre les écritures administratives et les autres lecteurs."""

from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4

import psycopg
import pytest

from app.admin import clients, exceptions, groups, lists
from tests.admin.operations import call
from tests.admin.postgres_consolidation import wait_for_writer
from tests.admin.postgres_groups import create_group
from tests.postgres_roles import connect


def test_exception_move_is_atomic_but_snapshots_depend_on_reader(api):
    first = call(api, "GET", "lists")[0]["id"]
    other = call(api, "POST", "lists", 201, {
        "name": "Second", "list_type": "blacklist", "source_type": "local",
        "source_url": None, "enabled": True,
    })["id"]
    rule = call(api, "POST", "exceptions", 201, {"domain": "move.example", "list_id": first})
    with (connect("dns_backend", api[1]) as db, connect("dns_proxy", api[1]) as reader,
          connect("dns_proxy", api[1]) as stable, reader.transaction(), stable.transaction()):
        stable.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        reader.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY")
        query = "SELECT list_id FROM exceptions WHERE domain='move.example'"
        assert stable.execute(query).fetchall() == [(first,)]
        with db.transaction():
            exceptions.update(db, rule["id"], {"list_id": other})
            assert reader.execute(query).fetchall() == [(first,)]
        # Les instructions successives du lecteur READ COMMITTED changent de vue.
        assert reader.execute(query).fetchall() == [(other,)]
        assert stable.execute(query).fetchall() == [(first,)]


def test_group_disappears_before_log(api, dns):
    group = create_group(api)
    ip, host = "192.0.2.9", "history.example"
    row = call(api, "POST", "clients", 201, {"ip_address": ip, "group_id": group["id"]})
    decision = dns.evaluate_query(ip, host)
    dns.log_query(ip, host, "A", *decision)
    call(api, "DELETE", f"clients/{row['id']}", 204)
    call(api, "DELETE", f"groups/{group['id']}", 204)
    # Limite du proxy actuel. Une nouvelle référence obsolète échoue, alors
    # que la ligne déjà enregistrée conserve le nom et perd uniquement l'ID.
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as failure:
        dns.log_query(ip, host, "A", *decision)
    assert failure.value.diag.constraint_name == "query_logs_group_id_fkey"
    with connect("dns_backend", api[1]) as db:
        assert db.execute("SELECT group_id,group_name FROM query_logs").fetchall() == [(None, group["name"])]


def test_post_and_patch_reserve_the_same_scope(api):
    original = call(api, "POST", "exceptions", 201, {"domain": "old.example", "list_id": None})
    path = f"exceptions/{original['id']}"
    target = exceptions.ExceptionCreate(domain="New.Example.", list_id=None)
    with connect("dns_backend", api[1]) as db, ThreadPoolExecutor(1) as worker:
        with db.transaction():
            created = exceptions.create(db, target)
            pending = worker.submit(call, api, "PATCH", path, 409, {"domain": "new.example"})
            wait_for_writer(db, "dns_backend")
        pending.result(timeout=5)
        assert call(api, "GET", "exceptions") == [original, created.model_dump()]
        # Sur une même ligne, la portée est relue après l'attente de l'autre PATCH.
        black = call(api, "GET", "lists")[0]["id"]
        with db.transaction():
            exceptions.update(db, original["id"], {"list_id": black})
            pending = worker.submit(call, api, "PATCH", path, 200, {"domain": "new.example"})
            wait_for_writer(db, "dns_backend")
        assert pending.result(timeout=5) == {**original, "list_id": black, "domain": "new.example"}


def test_ambiguous_request_never_creates_a_global_exception(api):
    client, _, headers = api
    response = client.post("admin/exceptions", headers={**headers, "Content-Type": "application/json"},
                           content=b'{"domain":"secret.example","list_id":1,"list_id":null}')
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    assert call(api, "GET", "exceptions") == []


@pytest.mark.parametrize("first", ["assignment", "promotion", "withdrawal"])
def test_first_whitelist_use_and_withdrawal(api, first):
    group = create_group(api, mode="whitelist")["id"]
    white = call(api, "GET", "lists")[1]["id"]
    call(api, "PUT", f"groups/{group}/lists/{white}", 204)
    fields = {"ip_address": "192.0.2.17", "group_id": group}
    with connect("dns_backend", api[1]) as db, ThreadPoolExecutor(1) as worker:
        with db.transaction():
            if first == "withdrawal":
                lists.update_list(db, white, {"enabled": False})
                pending = worker.submit(call, api, "POST", "clients", 409, fields)
                wait_for_writer(db, "dns_backend")
            else:
                if first == "assignment":
                    clients.create(db, clients.ClientCreate(**fields))
                else:
                    groups.update(db, group, {"is_default": True})
                # NOWAIT doit produire le 409 avant la libération du groupe.
                call(api, "PATCH", f"lists/{white}", 409, {"enabled": False})
        if first == "withdrawal":
            pending.result(timeout=5)
    assert call(api, "GET", "lists")[1]["enabled"] == (first != "withdrawal")
    assert bool(call(api, "GET", "clients")) == (first == "assignment")
    defaults = [g["id"] for g in call(api, "GET", "groups") if g["is_default"]]
    assert len(defaults) == 1 and (defaults == [group]) == (first == "promotion")


def test_client_conflict_priority_and_internal_causes(api):
    default = call(api, "GET", "groups")[0]["id"]
    empty = create_group(api, mode="whitelist")["id"]
    fields = {"ip_address": "192.0.2.9", "group_id": default}
    one = call(api, "POST", "clients", 201, fields)
    other = call(api, "POST", "clients", 201, {**fields, "ip_address": "192.0.2.8"})
    call(api, "PATCH", f"clients/{2**53-1}", 404, {**fields, "group_id": empty})
    path = f"clients/{other['id']}"
    duplicate = call(api, "PATCH", path, 409, fields)
    assert call(api, "PATCH", path, 409, {"group_id": empty}) == duplicate
    with connect("dns_backend", api[1]) as db:
        with pytest.raises(clients.DuplicateAddress), db.transaction():
            clients.update(db, other["id"], fields)
        with pytest.raises(groups.UnusableGroup), db.transaction():
            clients.update(db, other["id"], {"group_id": empty})
    assert call(api, "GET", "clients") == [one, other]


def test_legacy_inet_diagnostic_and_rollback(api):
    with connect("dns_backend", api[1]) as db:
        keys = db.execute("""
            INSERT INTO clients(ip_address,group_id)
            SELECT addr::inet, id FROM dns_groups
            CROSS JOIN unnest(ARRAY['192.0.2.3/24','2001:db8::1/64','192.0.2.1','2001:db8::2']) addr
            WHERE is_default RETURNING id, ip_address
        """).fetchall()
        assert db.execute("""
            SELECT count(*) FROM clients
            WHERE masklen(ip_address) <> CASE family(ip_address) WHEN 4 THEN 32 ELSE 128 END
        """).fetchone() == (2,)
        call(api, "GET", "clients", 500)
        for key, address in keys:
            if hasattr(address, "network"):
                call(api, "PATCH", f"clients/{key}", 500, {"name": "Ignored"})
                assert db.execute("SELECT ip_address,name FROM clients WHERE id=%s", (key,)).fetchone() == (address, "")


def test_duplicate_patch_values_absent_from_sql_log(api):
    group = call(api, "GET", "groups")[0]["id"]
    black = call(api, "GET", "lists")[0]["id"]
    ip = "2001:db8::a" + uuid4().hex[:3] + ":abcd"
    host = uuid4().hex + ".example"
    addresses = [call(api, "POST", "clients", 201, {"ip_address": addr, "group_id": group})
                 for addr in ("192.0.2.1", "192.0.2.2")]
    rules = [call(api, "POST", "exceptions", 201, {"domain": name, "list_id": black})
             for name in ("old.example", "new.example")]
    with connect("dns_backend", api[1]) as db, ThreadPoolExecutor(1) as worker:
        for resource, rows, update, fields in [
            ("clients", addresses, clients.update, {"ip_address": ip}),
            ("exceptions", rules, exceptions.update, {"domain": host, "list_id": None}),
        ]:
            path = f"{resource}/{rows[1]['id']}"
            with db.transaction():
                update(db, rows[0]["id"], fields)
                pending = worker.submit(call, api, "PATCH", path, 409, fields)
                wait_for_writer(db, "dns_backend")
                assert db.execute("""
                    SELECT EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database()
                        AND wait_event='advisory' AND pg_backend_pid()=ANY(pg_blocking_pids(pid)))
                """).fetchone()[0]
            assert pending.result(timeout=5) == call(api, "PATCH", path, 409, fields)
            assert call(api, "GET", resource)[1] == rows[1]
    # Même domaine, autre portée autorisée. Un changement de portée seul
    # doit retrouver la valeur courante et distinguer null d'un champ omis.
    target = call(api, "POST", "exceptions", 201, {"domain": host, "list_id": black})
    call(api, "PATCH", f"exceptions/{target['id']}", 409, {"list_id": None})
    call(api, "PATCH", f"exceptions/{rules[1]['id']}", 409, {"domain": host})
    # Témoin positif sur la base jetable. Seuls des booléens sortent de SQL.
    marker = "control-" + uuid4().hex
    with connect("postgres", api[1]) as db:
        db.execute("INSERT INTO dns_groups(name) VALUES(%s)", (marker,))
        with pytest.raises(psycopg.errors.UniqueViolation):
            db.execute("INSERT INTO dns_groups(name) VALUES(%s)", (marker,))
        logged = "SELECT strpos(pg_read_file(pg_current_logfile()),%s)>0"
        deadline = monotonic() + 3
        while not db.execute(logged, (marker,)).fetchone()[0]:
            if monotonic() >= deadline:
                pytest.fail("Diagnostic témoin absent du journal jetable")
            sleep(0.02)
        for value in (ip, host):
            assert not db.execute(logged, (value,)).fetchone()[0]
