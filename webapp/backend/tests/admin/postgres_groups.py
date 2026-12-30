from concurrent.futures import ThreadPoolExecutor

import pytest

from app.admin import groups
from tests.admin.operations import call, race
from tests.admin.postgres_consolidation import wait_for_writer
from tests.admin.postgres_imports import confirm
from tests.admin.postgres_lists import FIELDS
from tests.postgres_roles import connect


def create_group(api, name="Campus", mode="blacklist"):
    return call(api, "POST", "groups", 201, {"name": name, "mode": mode})


def test_group_lifecycle_and_links(api):
    black, white = call(api, "GET", "lists")
    default = next(g["id"] for g in call(api, "GET", "groups") if g["is_default"])
    group = create_group(api, " Campus ")
    key = group["id"]
    path = f"groups/{key}"
    links = path + "/lists"
    link = f"{links}/{black['id']}"
    assert group == dict(id=key, name="Campus", mode="blacklist", is_default=False)
    assert call(api, "GET", links) == []
    call(api, "POST", "groups", 409, {"name": "Campus", "mode": "whitelist"})
    create_group(api, "campus")
    call(api, "PATCH", path, 409, {"name": "campus"})
    call(api, "PUT", f"{links}/{white['id']}", 409)
    disabled = call(api, "PATCH", f"lists/{black['id']}", 200, {"enabled": False})
    for _ in range(2):
        call(api, "PUT", link, 204)
    assert call(api, "GET", links) == [disabled]
    call(api, "PATCH", path, 409, {"mode": "whitelist"})
    for _ in range(2):
        call(api, "DELETE", link, 204)
    assert call(api, "PATCH", path, 200, {"mode": "whitelist"}) == {**group, "mode": "whitelist"}
    call(api, "PUT", f"{links}/{white['id']}", 204)
    call(api, "DELETE", path, 204)
    call(api, "GET", links, 404)
    call(api, "PATCH", path, 404, {"name": "new"})
    call(api, "DELETE", path, 404)
    for method in ("PUT", "DELETE"):
        call(api, method, link, 404)
        call(api, method, f"groups/{default}/lists/9007199254740991", 404)
    assert call(api, "GET", "lists") == [disabled, white]
    assert call(api, "GET", f"groups/{default}/lists") == [disabled]


def test_group_names_and_legacy_patch(api):
    limit = "界" * 254 + "😀"
    group = create_group(api, "\ufeff " + limit + "\t")
    assert group["name"] == limit
    with connect("dns_backend", api[1]) as db:
        legacy = "古" * 256
        key = db.execute("INSERT INTO dns_groups(name) VALUES(%s) RETURNING id", (legacy,)).fetchone()[0]
    path = f"groups/{key}"
    assert call(api, "GET", "groups")[-1]["name"] == legacy
    assert call(api, "PATCH", path, 200, {"mode": "whitelist"})["name"] == legacy
    assert call(api, "PATCH", path, 200, {"name": legacy})["name"] == legacy
    for bad in (limit + "a", "Une\tAutre", "Nom\x7f", "\x1cNom"):
        call(api, "POST", "groups", 422, {"name": bad, "mode": "blacklist"})
        call(api, "PATCH", path, 422, {"name": bad, "mode": "blacklist"})
    assert call(api, "GET", "groups")[-1] == dict(id=key, name=legacy, mode="whitelist", is_default=False)
    renamed = "é" * 255
    assert call(api, "PATCH", path, 200, {"name": f" {renamed} "})["name"] == renamed


def test_promote_and_protect_whitelist(api, dns):
    ip = "192.0.2.3"
    original = dns.evaluate_query(ip, "example.org")[2]
    path = f"groups/{original}"
    call(api, "PATCH", path, 409, {"is_default": False})
    call(api, "DELETE", path, 409)
    key = create_group(api, mode="whitelist")["id"]
    target = f"groups/{key}"
    promote = {"is_default": True}
    call(api, "PATCH", target, 409, promote)
    empty = call(api, "POST", "lists", 201, {**FIELDS, "list_type": "whitelist"})["id"]
    call(api, "PUT", f"{target}/lists/{empty}", 204)
    call(api, "PATCH", target, 409, promote)
    white = call(api, "GET", "lists")[1]["id"]
    link = f"{target}/lists/{white}"
    call(api, "PATCH", f"lists/{white}", 200, {"enabled": False})
    call(api, "PUT", link, 204)
    call(api, "PATCH", target, 409, promote)
    call(api, "PATCH", f"lists/{white}", 200, {"enabled": True})
    assert call(api, "PATCH", target, 200, promote)["is_default"]
    assert dns.evaluate_query(ip, "example.org")[2] == key
    assert dns.evaluate_query(ip, "unlisted.example")[0]
    call(api, "DELETE", link, 409)
    # La protection du groupe par défaut ne doit pas interdire le retrait
    # de la même liste d'un autre groupe encore en préparation.
    other = call(api, "GET", "groups")[1]["id"]
    call(api, "DELETE", f"groups/{other}/lists/{white}", 204)
    call(api, "PATCH", f"lists/{white}", 409, {"enabled": False})
    call(api, "DELETE", f"lists/{white}", 409)
    call(api, "PATCH", path, 200, promote)
    call(api, "DELETE", link, 204)
    assert dns.evaluate_query(ip, "unlisted.example")[2] == original


def test_promotions_unique_names_and_partial_updates(api):
    create = ("POST", "groups", {"name": " Campus ", "mode": "blacklist"})
    assert sorted(race(api, create, create)) == [201, 409]
    first = call(api, "GET", "groups")[-1]["id"]
    second = create_group(api, "Other")["id"]
    assert race(api, ("PATCH", f"groups/{first}", {"name": "Renamed"}),
                ("PATCH", f"groups/{first}", {"mode": "whitelist"})) == [200, 200]
    changed = call(api, "GET", "groups")[-2]
    assert changed["name"] == "Renamed" and changed["mode"] == "whitelist"
    call(api, "PATCH", f"groups/{first}", 200, {"mode": "blacklist"})
    promote = {"is_default": True}
    assert race(api, ("PATCH", f"groups/{first}", promote), ("PATCH", f"groups/{second}", promote)) == [200, 200]
    defaults = [g["id"] for g in call(api, "GET", "groups") if g["is_default"]]
    assert len(defaults) == 1 and defaults[0] in (first, second)


def test_promotion_commit_failure_restores_default(api):
    key = create_group(api)["id"]
    before = call(api, "GET", "groups")
    with connect("postgres", api[1]) as db:
        db.execute("CREATE TABLE allowed_names(name text PRIMARY KEY)")
        db.execute("""
            ALTER TABLE dns_groups ADD FOREIGN KEY (name) REFERENCES allowed_names(name)
            DEFERRABLE INITIALLY DEFERRED NOT VALID
        """)
    call(api, "PATCH", f"groups/{key}", 409, {"is_default": True, "name": "Changed"})
    assert call(api, "GET", "groups") == before


@pytest.mark.parametrize("operation", ["link", "import"])
def test_write_during_group_change(api, operation):
    key = create_group(api)["id"]
    before = call(api, "GET", "lists")
    item = before[0]["id"]
    path = f"groups/{key}"
    with connect("dns_backend", api[1]) as db, ThreadPoolExecutor(1) as worker:
        history = "SELECT count(*) FROM list_imports WHERE list_id=%s"
        imports_before = db.execute(history, (item,)).fetchone()
        with db.transaction():
            groups.update(db, key, {"mode": "whitelist"})
            if operation == "link":
                pending = worker.submit(call, api, "PUT", f"{path}/lists/{item}", 409)
            else:
                pending = worker.submit(confirm, api, item, key, b"secret.example", status=409)
            # Prouver pour chaque chemin l'attente sur le groupe avant le COMMIT.
            wait_for_writer(db, "dns_backend")
        pending.result(timeout=5)
        assert db.execute(history, (item,)).fetchone() == imports_before
    assert not call(api, "GET", path + "/lists")
    assert call(api, "GET", "lists") == before


def test_logging_and_group_history(api, dns):
    key = create_group(api)["id"]
    ip, host = "192.0.2.8", "ads.example.com"
    path = f"groups/{key}"
    with connect("dns_backend", api[1]) as db:
        db.execute("INSERT INTO clients(ip_address,group_id) VALUES (%s,%s)", (ip, key))
        call(api, "DELETE", path, 409)
        call(api, "PATCH", path, 409, {"mode": "whitelist"})
        decision = dns.evaluate_query(ip, host)
        # Le nom est unique. Son changement renforce le verrou de ligne,
        # même si la clé étrangère du journal porte uniquement sur l'ID.
        with ThreadPoolExecutor(1) as worker:
            with db.transaction():
                groups.update(db, key, {"name": "Other"})
                pending = worker.submit(dns.log_query, ip, host, "A", *decision)
                wait_for_writer(db, "dns_proxy")
            pending.result(timeout=5)
        db.execute("DELETE FROM clients WHERE group_id=%s", (key,))
        call(api, "DELETE", path, 204)
        assert db.execute("SELECT group_id,group_name FROM query_logs").fetchall() == [(None, "Campus")]
