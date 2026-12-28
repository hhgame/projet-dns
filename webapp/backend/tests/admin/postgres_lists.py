"""CRUD via Uvicorn, contrôle des effets dans une copie PostgreSQL par test."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.postgres_roles import connect

PATH = "admin/lists"
FIELDS = dict(name="Campus", list_type="blacklist", source_type="local", source_url=None, enabled=True)


def call(api, method, status, list_id=None, data=None):
    client, _, headers = api
    path = PATH if list_id is None else f"{PATH}/{list_id}"
    result = client.request(method, path, headers=headers, json=data)
    assert result.status_code == status
    assert result.headers["cache-control"] == "no-store"
    if status == 204:
        assert result.content == b"" and "content-type" not in result.headers
        return None
    return result.json()


def test_real_crud_and_source_transitions(api):
    client, database, headers = api
    before = call(api, "GET", 200)
    assert [item["domain_count"] for item in before] == [2, 2]
    new = call(api, "POST", 201, data={**FIELDS, "name": "  Campus  "})
    key = new["id"]
    assert new == {**FIELDS, "id": key, "domain_count": 0}
    assert call(api, "GET", 200) == before + [new]
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT count(*) FROM group_lists WHERE list_id = %s", (key,)).fetchone() == (0,)
        created = db.execute("SELECT updated_at FROM lists WHERE id = %s", (key,)).fetchone()[0]
        db.execute("INSERT INTO domains (list_id, domain) VALUES (%s, 'example.org')", (key,))
    remote = dict(name="École", list_type="whitelist", source_type="remote",
                  source_url="https://dns.example/a.txt", enabled=True)
    updated = call(api, "PATCH", 200, key, remote)
    assert updated == {**remote, "id": key, "domain_count": 1}
    call(api, "PATCH", 422, key, {"source_url": None})
    call(api, "PATCH", 422, key, {"source_type": "local"})
    assert call(api, "PATCH", 200, key, {"enabled": False}) == {**updated, "enabled": False}
    assert call(api, "PATCH", 200, key, {"enabled": True}) == updated
    local = call(api, "PATCH", 200, key, {"source_type": "local", "source_url": None})
    assert local == {**updated, "source_type": "local", "source_url": None}
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT updated_at FROM lists WHERE id = %s", (key,)).fetchone()[0] > created
        assert db.execute("SELECT domain FROM domains WHERE list_id = %s", (key,)).fetchall() == [("example.org",)]
    call(api, "DELETE", 204, key)
    call(api, "DELETE", 404, key)
    call(api, "PATCH", 404, key, {"enabled": False})
    assert call(api, "GET", 200) == before
    assert client.post("auth/logout", headers=headers).status_code == 204
    for method, target, body in (("GET", None, None), ("POST", None, FIELDS),
                                 ("PATCH", key, FIELDS), ("DELETE", key, None)):
        call(api, method, 401, target, body)


def test_type_conflicts_and_delete_history(api):
    _, database, _ = api
    original, other = call(api, "GET", 200)
    key = original["id"]
    call(api, "PATCH", 409, key, {"list_type": "whitelist", "name": "Refus"})
    call(api, "PATCH", 409, other["id"], {"list_type": "blacklist"})
    with connect("dns_backend", database) as db:
        groups = db.execute("SELECT * FROM dns_groups ORDER BY id").fetchall()
        db.execute("DELETE FROM group_lists WHERE list_id = %s", (key,))
        db.execute("INSERT INTO exceptions(list_id, domain) VALUES (%s, 'one.test'), (NULL, 'all.test')", (key,))
        call(api, "PATCH", 409, key, {"list_type": "whitelist"})
        db.execute("INSERT INTO group_lists SELECT id, %s FROM dns_groups WHERE is_default", (key,))
        db.execute("INSERT INTO list_imports(list_id, source_name, imported_domains) VALUES (%s, 'file', 2)", (key,))
    with connect("dns_proxy", database) as proxy:
        proxy.execute("""
            INSERT INTO query_logs(client_ip, domain, qtype, action, matched_list_id, matched_list_name)
            VALUES ('192.0.2.1', 'one.test', 'A', 'BLOCKED', %s, %s)
        """, (key, original["name"]))
    assert call(api, "GET", 200) == [original, other]
    call(api, "DELETE", 204, key)
    assert call(api, "GET", 200) == [other]
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT * FROM dns_groups ORDER BY id").fetchall() == groups
        assert db.execute("SELECT list_id,domain FROM exceptions").fetchall() == [(None, "all.test")]
        assert db.execute("SELECT list_id FROM domains").fetchall() == [(other["id"],)] * 2
        assert db.execute("SELECT list_id FROM group_lists").fetchall() == [(other["id"],)]
        assert db.execute("SELECT matched_list_id,matched_list_name FROM query_logs").fetchall() == [
            (None, original["name"])
        ]
        assert db.execute("SELECT list_id,source_name,imported_domains FROM list_imports").fetchall() == [
            (None, "file", 2)
        ]
    call(api, "DELETE", 204, other["id"])
    assert call(api, "GET", 200) == []


def test_deferred_conflict_rolls_back_creation(api):
    _, database, _ = api
    before = call(api, "GET", 200)
    with connect("postgres", database) as owner:
        # Contrainte réservée à cette copie. L'INSERT réussit, le COMMIT échoue.
        owner.execute("CREATE TABLE allowed_names (name text PRIMARY KEY)")
        owner.execute("""
            ALTER TABLE lists ADD FOREIGN KEY (name) REFERENCES allowed_names(name)
            DEFERRABLE INITIALLY DEFERRED NOT VALID
        """)
    response = call(api, "POST", 409, data=FIELDS)
    assert response == {"detail": "Conflit de configuration."}
    assert call(api, "GET", 200) == before


def concurrent(api, requests):
    client, _, headers = api
    start = Barrier(2, timeout=5)

    def send(args):
        method, path, data = args
        start.wait()
        return client.request(method, path, headers=headers, json=data)

    with ThreadPoolExecutor(max_workers=2) as workers:
        return list(workers.map(send, requests))


def test_unique_names_and_concurrent_partial_changes(api):
    results = concurrent(api, [("POST", PATH, FIELDS), ("POST", PATH, {**FIELDS, "name": " Campus "})])
    assert sorted(r.status_code for r in results) == [201, 409]
    new = next(r.json() for r in results if r.status_code == 201)
    key = new["id"]
    call(api, "POST", 201, data={**FIELDS, "name": "campus"})
    call(api, "PATCH", 409, key, {"name": "campus", "enabled": False})
    assert new in call(api, "GET", 200)
    path = f"{PATH}/{key}"
    results = concurrent(api, [("PATCH", path, {"enabled": False}), ("PATCH", path, {"name": "Renamed"})])
    assert all(r.status_code == 200 for r in results)
    assert {**new, "name": "Renamed", "enabled": False} in call(api, "GET", 200)
    results = concurrent(api, [("DELETE", path, None)] * 2)
    assert sorted(r.status_code for r in results) == [204, 404]


def test_last_usable_whitelist_under_concurrent_changes(api):
    _, database, _ = api
    first = call(api, "GET", 200)[1]["id"]
    second = call(api, "POST", 201, data={**FIELDS, "list_type": "whitelist"})["id"]
    with connect("dns_backend", database) as db:
        db.execute("INSERT INTO clients(ip_address,group_id) SELECT '192.0.2.1',id FROM dns_groups WHERE mode='whitelist'")
        db.execute("INSERT INTO group_lists SELECT id, %s FROM dns_groups WHERE mode='whitelist'", (second,))
        call(api, "DELETE", 409, first)
        call(api, "PATCH", 409, first, {"enabled": False})
        db.execute("INSERT INTO domains(list_id,domain) VALUES (%s,'test.example')", (second,))
    results = concurrent(api, [
        ("PATCH", f"{PATH}/{first}", {"enabled": False}),
        ("PATCH", f"{PATH}/{second}", {"enabled": False}),
    ])
    assert sorted(r.status_code for r in results) == [200, 409]
    assert sum(row["enabled"] for row in call(api, "GET", 200) if row["list_type"] == "whitelist") == 1
