"""Confirmation via Uvicorn, effets SQL et concurrence sur les copies PostgreSQL jetables."""

from concurrent.futures import ThreadPoolExecutor
from itertools import islice, product
from string import ascii_lowercase
from time import monotonic

import pytest

from app.admin import domains, imports, lists
from app.admin.uploads import MAX_FILE
from tests.admin.postgres_consolidation import proxy_db, wait_for_blocked, wait_for_writer, write
from tests.admin.postgres_domains import page, remove
from tests.admin.postgres_lists import PATH, call
from tests.admin.postgres_preview import snapshot, upload
from tests.postgres_roles import connect, copy_for_writes


def confirm(api, key, group, content, mode="blacklist", filename="hosts.txt", status=200):
    client, _, headers = api
    response = client.post(
        f"{PATH}/{key}/import", headers=headers, timeout=30,
        files={"file": (filename, content)},
        data={"list_type": mode, "group_id": str(group), "confirm_replace": "true"},
    )
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert "secret.example" not in response.text
    return response.json()


def stored(db, key):
    return [row[0] for row in db.execute(
        "SELECT domain FROM domains WHERE list_id = %s ORDER BY domain", (key,)
    )]


def test_real_replacement_and_history(api):
    client, database, headers = api
    black, white = call(api, "GET", 200)
    key = black["id"]
    call(api, "PATCH", 200, key, dict(source_type="remote", source_url="https://dns.example/a", enabled=False))
    content = "\ufeff0.0.0.0 Ads.EXAMPLE. alias\n::1 Münich.example ads.example # note\n".encode()
    with connect("dns_backend", database) as db:
        other = page(api, white["id"])
        group = db.execute("INSERT INTO dns_groups(name) VALUES ('Campus') RETURNING id").fetchone()[0]
        before = db.execute("SELECT updated_at FROM lists WHERE id=%s", (key,)).fetchone()[0]
        original = db.execute("SELECT group_id FROM group_lists WHERE list_id=%s", (key,)).fetchone()[0]
        result = upload(api, key, content)
        assert result["valid_count"] == 3 and result["duplicate_count"] == 1
        assert group in [g["id"] for g in result["groups"]]
        for filename in (r"C:\fakepath\hosts.txt", "../../secret.example/école.txt"):
            assert confirm(api, key, group, content, filename=filename) == {**black, "domain_count": 3}
        assert stored(db, key) == ["ads.example", "alias", "xn--mnich-kva.example"]
        assert db.execute("SELECT updated_at > %s FROM lists WHERE id=%s", (before, key)).fetchone()[0]
        assert db.execute("SELECT group_id FROM group_lists WHERE list_id=%s ORDER BY group_id", (key,)).fetchall() == [
            (original,), (group,),
        ]
        assert db.execute("""
            SELECT source_name, imported_domains, performed_by FROM list_imports WHERE list_id=%s ORDER BY id
        """, (key,)).fetchall() == [("hosts.txt", 3, "dns_backend"), ("école.txt", 3, "dns_backend")]
        assert page(api, white["id"]) == other
        assert call(api, "GET", 200) == [{**black, "domain_count": 3}, white]
        before_logout = snapshot(db)
        assert client.post("auth/logout", headers=headers).status_code == 204
        confirm(api, key, group, content, status=401)
        assert snapshot(db) == before_logout


def test_confirm_last_whitelist_in_service(api):
    _, database, _ = api
    white = call(api, "GET", 200)[1]
    key = white["id"]
    with connect("dns_backend", database) as db:
        group = db.execute("SELECT group_id FROM group_lists WHERE list_id=%s", (key,)).fetchone()[0]
        db.execute("INSERT INTO clients(ip_address,group_id) VALUES ('192.0.2.1',%s)", (group,))
        assert confirm(api, key, group, b"safe.example", "whitelist") == {**white, "domain_count": 1}
        last = page(api, key)["items"][0]
        remove(api, key, last["id"], status=409)
        assert stored(db, key) == ["safe.example"]


def test_refusals_do_not_replace(api):
    _, database, _ = api
    key = call(api, "GET", 200)[0]["id"]
    with connect("dns_backend", database) as db:
        group = upload(api, key, b"ok")["groups"][0]["id"]
        wrong = db.execute("SELECT id FROM dns_groups WHERE mode='whitelist'").fetchone()[0]
        before = snapshot(db)
        for data in (b"", b"# comment\n::1", b"ok\nbad_secret.example", b"ok\n\xff"):
            confirm(api, key, group, data, status=422)
        confirm(api, key, group, b"a" * (MAX_FILE + 1), status=413)
        confirm(api, key, wrong, b"ok", status=409)
        confirm(api, key, 2**53 - 1, b"ok", status=409)
        confirm(api, 2**53 - 1, group, b"ok", status=404)
        assert snapshot(db) == before
        # Changement réel entre les deux requêtes sur une liste non associée.
        target = db.execute("INSERT INTO lists(name,list_type) VALUES ('Test','blacklist') RETURNING id").fetchone()[0]
        upload(api, target, b"ok")
        call(api, "PATCH", 200, target, {"list_type": "whitelist"})
        changed = snapshot(db)
        confirm(api, target, group, b"ok", status=409)
        assert snapshot(db) == changed


@pytest.mark.parametrize("deferred", [False, True])
def test_failure_rolls_back_everything(api, deferred):
    _, database, _ = api
    key = call(api, "GET", 200)[0]["id"]
    call(api, "PATCH", 200, key, dict(enabled=False, source_type="remote", source_url="https://dns.example/a"))
    with connect("postgres", database) as db:
        group = db.execute("INSERT INTO dns_groups(name) VALUES ('Campus') RETURNING id").fetchone()[0]
        if deferred:
            db.execute("CREATE TABLE allowed_sources(name text PRIMARY KEY)")
            db.execute("""
                ALTER TABLE list_imports ADD FOREIGN KEY (source_name) REFERENCES allowed_sources(name)
                DEFERRABLE INITIALLY DEFERRED NOT VALID
            """)
        else:
            db.execute("ALTER TABLE domains ADD CHECK (domain <> 'secret.example') NOT VALID")
        before = snapshot(db)
        confirm(api, key, group, b"ok\nsecret.example", status=409 if deferred else 500)
        assert snapshot(db) == before


def test_failure_after_full_batch(api):
    _, database, _ = api
    key = call(api, "GET", 200)[0]["id"]
    with connect("postgres", database) as db:
        group = db.execute("SELECT group_id FROM group_lists WHERE list_id=%s", (key,)).fetchone()[0]
        confirm(api, key, group, b"old.example\nother.example")
        call(api, "PATCH", 200, key, dict(enabled=False, source_type="remote", source_url="https://dns.example/a"))
        db.execute("ALTER TABLE domains ADD CHECK (domain <> 'z.example') NOT VALID")
        before = snapshot(db)
        first_id = db.execute("SELECT last_value FROM domains_id_seq").fetchone()[0]
        data = "".join(f"a{i:04}.example\n" for i in range(10_000)) + "z.example"
        confirm(api, key, group, data.encode(), status=500)
        # La séquence ne revient pas en arrière. Le premier nom du second
        # lot a bien été tenté, mais aucune ligne modifiée ne doit subsister.
        assert db.execute("SELECT last_value FROM domains_id_seq").fetchone()[0] == first_id + 10_001
        assert snapshot(db) == before


def test_http_timeout_while_another_import_holds_list(api):
    _, database, _ = api
    key = call(api, "GET", 200)[0]["id"]
    with connect("dns_backend", database) as db, ThreadPoolExecutor(1) as worker:
        group = db.execute("SELECT group_id FROM group_lists WHERE list_id=%s", (key,)).fetchone()[0]
        with db.transaction():
            imports.replace_domains(db, key, "blacklist", group, "first", ["first.example"])
            before = snapshot(db)
            start = monotonic()
            pending = worker.submit(confirm, api, key, group, b"secret.example", status=503)
            wait_for_writer(db, "dns_backend")
            assert pending.result(timeout=6) == {"detail": "Service indisponible"}
            assert monotonic() - start >= 1.9
        assert snapshot(db) == before
        assert confirm(api, key, group, b"next.example")["domain_count"] == 1


def test_group_mode_rechecked_after_wait(api):
    _, database, _ = api
    key = call(api, "GET", 200)[0]["id"]
    with connect("dns_backend", database) as db, ThreadPoolExecutor(1) as worker:
        group = db.execute("INSERT INTO dns_groups(name) VALUES ('Campus') RETURNING id").fetchone()[0]
        with db.transaction():
            db.execute("UPDATE dns_groups SET mode='whitelist' WHERE id=%s", (group,))
            before = snapshot(db)
            pending = worker.submit(confirm, api, key, group, b"ok.example", status=409)
            wait_for_writer(db, "dns_backend")
        pending.result(timeout=5)
        assert snapshot(db) == before


def test_dns_decisions_and_log_during_replacement(proxy_db):
    proxy, db = proxy_db
    ip, old, new = "192.0.2.5", "ads.example.com", "next.example"
    decision = proxy.evaluate_query(ip, old)
    group, key = decision[2], decision[4]
    assert decision[0] and not proxy.evaluate_query(ip, new)[0]
    with db.transaction():
        imports.replace_domains(db, key, "blacklist", group, "hosts", [new])
        assert proxy.evaluate_query(ip, old) == decision
        assert not proxy.evaluate_query(ip, new)[0]
        proxy.log_query(ip, old, "A", *decision)
    assert not proxy.evaluate_query(ip, old)[0]
    assert proxy.evaluate_query(ip, new)[4] == key
    assert db.execute("SELECT matched_list_id FROM query_logs").fetchall() == [(key,)]



@pytest.mark.parametrize("concurrent", ["import", "add", "remove", "patch", "delete", "mode"])
def test_writes_wait_for_replacement(concurrent):
    database = copy_for_writes("stats_test")
    with (connect("dns_backend", database) as db, connect("dns_backend", database) as other,
          ThreadPoolExecutor(1) as worker):
        group, key = db.execute("""
            SELECT g.id, gl.list_id FROM dns_groups g JOIN group_lists gl ON gl.group_id=g.id
            WHERE g.is_default
        """).fetchone()
        old_id = db.execute("SELECT id FROM domains WHERE list_id=%s LIMIT 1", (key,)).fetchone()[0]
        actions = {
            "import": (imports.replace_domains, key, "blacklist", group, "second", ["second.example"]),
            "add": (domains.add_domain, key, "extra.example"),
            "remove": (domains.remove_domain, key, old_id),
            "patch": (lists.update_list, key, {"enabled": False}),
            "delete": (lists.delete_list, key),
            "mode": (lambda conn: conn.execute("UPDATE dns_groups SET mode='whitelist' WHERE id=%s", (group,)),),
        }
        with db.transaction():
            imports.replace_domains(db, key, "blacklist", group, "first", ["first.example"])
            pending = worker.submit(write, other, *actions[concurrent])
            wait_for_blocked(db, other)
        if concurrent == "remove":
            with pytest.raises(domains.DomainNotFound):
                pending.result(timeout=7)
        else:
            assert pending.result(timeout=7) == "committed"
        expected = {
            "import": ["second.example"], "add": ["extra.example", "first.example"], "delete": [],
        }.get(concurrent, ["first.example"])
        assert stored(db, key) == expected
        if concurrent == "patch":
            assert db.execute("SELECT enabled FROM lists WHERE id=%s", (key,)).fetchone() == (False,)
        history = db.execute("SELECT list_id, source_name FROM list_imports ORDER BY id").fetchall()
        assert history == {
            "import": [(key, "first"), (key, "second")], "delete": [(None, "first")],
        }.get(concurrent, [(key, "first")])


@pytest.mark.parametrize("dense", [False, True], ids=["hosts", "dense"])
def test_large_file(api, dense):
    _, database, _ = api
    key = call(api, "GET", 200)[0]["id"]
    if dense:
        count = MAX_FILE // 5
        names = islice(product(ascii_lowercase, repeat=4), count)
        content = "".join("".join(name) + "\n" for name in names).encode()
        assert len(content) == MAX_FILE - 1
    else:
        line = "0.0.0.0 host-00000.example\n"
        count = MAX_FILE // len(line)
        content = "".join(f"0.0.0.0 host-{i:05}.example\n" for i in range(count)).encode()
        assert MAX_FILE - len(line) < len(content) <= MAX_FILE
    start = monotonic()
    result = upload(api, key, content)
    middle = monotonic()
    updated = confirm(api, key, result["groups"][0]["id"], content)
    end = monotonic()
    print(f"{len(content)} bytes, {count} domains, preview {middle-start:.3f}s, import {end-middle:.3f}s")
    assert result["valid_count"] == updated["domain_count"] == count
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT count(*) FROM domains WHERE list_id=%s", (key,)).fetchone() == (count,)
        assert db.execute("SELECT imported_domains FROM list_imports WHERE list_id=%s", (key,)).fetchone() == (count,)
