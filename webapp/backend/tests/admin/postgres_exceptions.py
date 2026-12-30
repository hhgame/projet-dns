from tests.admin.operations import call, race
from tests.admin.postgres_lists import FIELDS
from tests.postgres_roles import connect


def test_exception_scopes(api):
    black, white = call(api, "GET", "lists")
    key = black["id"]
    call(api, "PATCH", f"lists/{key}", 200, {"enabled": False})
    assert call(api, "GET", "exceptions") == []
    data = {"domain": " Münich.EXAMPLE... ", "list_id": key}
    specific = call(api, "POST", "exceptions", 201, data)
    assert specific == {"id": specific["id"], "domain": "xn--mnich-kva.example", "list_id": key}
    call(api, "POST", "exceptions", 409, {"domain": specific["domain"], "list_id": key})
    call(api, "POST", "exceptions", 422, {**data, "list_id": white["id"]})
    call(api, "POST", "exceptions", 404, {**data, "list_id": 2**53 - 1})
    global_rule = call(api, "POST", "exceptions", 201, {**data, "list_id": None})
    call(api, "POST", "exceptions", 409, {**data, "list_id": None})
    assert call(api, "GET", "exceptions") == [specific, global_rule]
    path = f"exceptions/{specific['id']}"
    call(api, "PATCH", path, 409, {"list_id": None})
    call(api, "PATCH", path, 422, {"list_id": white["id"]})
    assert call(api, "PATCH", path, 200, {"domain": "NEW"}) == {**specific, "domain": "new"}
    assert call(api, "PATCH", path, 200, {"list_id": None})["list_id"] is None
    call(api, "PATCH", path, 200, {"domain": "ok", "list_id": key})
    call(api, "DELETE", f"lists/{key}", 204)
    assert call(api, "GET", "exceptions") == [global_rule]
    call(api, "DELETE", path, 404)
    call(api, "PATCH", path, 404, {"list_id": None})


def test_proxy_exceptions_and_subdomains(api, dns):
    ip, host = "192.0.2.3", "www.ads.example.com."

    def blocked():
        return dns.evaluate_query(ip, host)[0]

    assert blocked()
    first = call(api, "GET", "lists")[0]["id"]
    data = {"domain": "ads.example.com", "list_id": first}
    one = call(api, "POST", "exceptions", 201, data)
    assert not blocked()
    call(api, "DELETE", f"exceptions/{one['id']}", 204)
    assert blocked()
    two = call(api, "POST", "lists", 201, FIELDS)["id"]
    call(api, "POST", f"lists/{two}/domains", 201, {"domain": data["domain"]})
    with connect("dns_backend", api[1]) as db:
        db.execute("INSERT INTO group_lists SELECT id, %s FROM dns_groups WHERE is_default", (two,))
        db.execute("INSERT INTO clients(ip_address,group_id) SELECT '192.0.2.4',id FROM dns_groups WHERE mode='whitelist'")
    call(api, "POST", "exceptions", 201, data)
    assert blocked()
    other = call(api, "POST", "exceptions", 201, {**data, "list_id": two})
    assert not blocked()
    call(api, "DELETE", f"exceptions/{other['id']}", 204)
    assert blocked()
    call(api, "POST", "exceptions", 201, {**data, "list_id": None})
    assert not blocked()
    assert dns.evaluate_query("192.0.2.4", host)[0]


def test_simultaneous_exceptions_and_type_change(api):
    key = call(api, "POST", "lists", 201, FIELDS)["id"]
    global_rule = ("POST", "exceptions", {"domain": "a", "list_id": None})
    assert sorted(race(api, global_rule, global_rule)) == [201, 409]
    statuses = race(api, ("POST", "exceptions", {"domain": "a", "list_id": key}),
                    ("PATCH", f"lists/{key}", {"list_type": "whitelist"}))
    assert statuses in ([201, 409], [422, 200])
    with connect("dns_backend", api[1]) as db:
        assert not db.execute("""
            SELECT 1 FROM exceptions e JOIN lists l ON e.list_id=l.id WHERE l.list_type='whitelist'
        """).fetchall()


def test_exception_commit_failure_keeps_original_scope(api):
    key = call(api, "GET", "lists")[0]["id"]
    row = call(api, "POST", "exceptions", 201, {"domain": "original.example", "list_id": key})
    with connect("postgres", api[1]) as db:
        db.execute("CREATE TABLE allowed_exceptions(domain text PRIMARY KEY)")
        db.execute("""
            ALTER TABLE exceptions ADD FOREIGN KEY (domain) REFERENCES allowed_exceptions(domain)
            DEFERRABLE INITIALLY DEFERRED NOT VALID
        """)
    call(api, "PATCH", f"exceptions/{row['id']}", 409, {"domain": "secret.example", "list_id": None})
    assert call(api, "GET", "exceptions") == [row]
