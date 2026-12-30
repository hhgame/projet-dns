from concurrent.futures import ThreadPoolExecutor

import pytest

from app.admin import clients, groups
from tests.admin.operations import OPERATIONS, call, race, send
from tests.admin.postgres_consolidation import wait_for_writer
from tests.admin.postgres_groups import create_group
from tests.postgres_roles import connect


def test_address_identity_and_changes(api):
    assert call(api, "GET", "clients") == []
    group = call(api, "GET", "groups")[0]["id"]
    fields = {"ip_address": " 2001:0DB8:0:0:0:0:0:17 ", "group_id": group}
    one = call(api, "POST", "clients", 201, fields)
    assert one == dict(id=one["id"], ip_address="2001:db8::17", name="", group_id=group)
    call(api, "POST", "clients", 409, {**fields, "ip_address": "2001:db8::17"})
    path = f"clients/{one['id']}"
    missing = 2**53 - 1
    call(api, "PATCH", path, 404, {"group_id": missing})
    call(api, "POST", "clients", 404, {**fields, "group_id": missing})
    four = call(api, "POST", "clients", 201, {**fields, "ip_address": "192.0.2.1", "name": " Café "})
    assert four["name"] == "Café"
    mapped = call(api, "POST", "clients", 201, {**fields, "ip_address": "::ffff:192.0.2.1"})
    assert mapped["ip_address"] == "::ffff:c000:201"
    call(api, "PATCH", path, 409, {"ip_address": mapped["ip_address"], "name": "Other"})
    assert call(api, "GET", "clients") == [one, four, mapped]
    assert call(api, "PATCH", path, 200, {"name": "Device"}) == {**one, "name": "Device"}
    assert call(api, "PATCH", path, 200, {"name": ""}) == one
    call(api, "DELETE", path, 204)
    call(api, "DELETE", path, 404)
    call(api, "PATCH", path, 404, {"name": "Gone"})


def test_real_dns_fallback_exceptions_and_history(api, dns):
    black, white = call(api, "GET", "groups")
    key = create_group(api, "Guests")["id"]
    ip, other, host = "192.0.2.3", "2001:db8::2", "www.ads.example.com"
    assert dns.evaluate_query(ip, host)[0]
    client = call(api, "POST", "clients", 201, {"group_id": key, "ip_address": ip})
    path = f"clients/{client['id']}"
    assert not dns.evaluate_query(ip, host)[0]
    item = call(api, "GET", "lists")[0]["id"]
    call(api, "PUT", f"groups/{key}/lists/{item}", 204)
    decision = dns.evaluate_query(ip, host)
    assert decision[0] and decision[2] == key
    dns.log_query(ip, host, "A", *decision)
    rule = call(api, "POST", "exceptions", 201, {"domain": "ads.example.com", "list_id": item})
    assert not dns.evaluate_query(ip, host)[0]
    call(api, "PATCH", f"groups/{white['id']}", 200, {"is_default": True})
    assert call(api, "GET", "clients") == [client]
    assert dns.evaluate_query(ip, host)[2] == key
    assert dns.evaluate_query(other, host)[0] and dns.evaluate_query(other, host)[2] == white["id"]
    call(api, "DELETE", f"exceptions/{rule['id']}", 204)
    assert dns.evaluate_query(ip, host)[0]
    call(api, "PATCH", path, 200, {"ip_address": other, "group_id": black["id"]})
    assert dns.evaluate_query(ip, host)[2] == white["id"]
    assert dns.evaluate_query(other, host)[2] == black["id"]
    with connect("dns_backend", api[1]) as db:
        assert db.execute("SELECT host(client_ip),group_id,group_name FROM query_logs").fetchone() == (ip, key, "Guests")
        call(api, "DELETE", f"groups/{key}", 204)
        assert db.execute("SELECT host(client_ip),group_id,group_name FROM query_logs").fetchone() == (ip, None, "Guests")
    call(api, "DELETE", path, 204)
    assert dns.evaluate_query(other, host)[2] == white["id"]


def test_client_conflicts_and_concurrent_patches(api):
    key = create_group(api)["id"]
    data = {"group_id": key, "ip_address": "2001:db8::1"}
    assert sorted(race(api, ("POST", "clients", data),
                       ("POST", "clients", {**data, "ip_address": "2001:0DB8::01"}))) == [201, 409]
    client = call(api, "GET", "clients")[0]
    path = f"clients/{client['id']}"
    assert race(api, ("PATCH", path, {"ip_address": "192.0.2.7"}), ("PATCH", path, {"name": "Lab"})) == [200, 200]
    assert call(api, "GET", "clients") == [{**client, "ip_address": "192.0.2.7", "name": "Lab"}]
    group = f"groups/{key}"
    deleted, removed = race(api, ("DELETE", path), ("DELETE", group))
    assert deleted == 204 and removed in (204, 409)
    if removed == 409:
        call(api, "DELETE", group, 204)
    assert not call(api, "GET", "clients")
    assert key not in [g["id"] for g in call(api, "GET", "groups")]


@pytest.mark.parametrize("assign_first", [False, True])
def test_first_assignment_vs_last_unlink(api, assign_first):
    key = create_group(api, mode="whitelist")["id"]
    white = call(api, "GET", "lists")[1]["id"]
    data = {"group_id": key, "ip_address": "192.0.2.10"}
    link = f"groups/{key}/lists/{white}"
    call(api, "POST", "clients", 409, data)
    call(api, "PUT", link, 204)
    with connect("dns_backend", api[1]) as db, ThreadPoolExecutor(1) as worker:
        with db.transaction():
            if assign_first:
                clients.create(db, clients.ClientCreate(**data))
                pending = worker.submit(call, api, "DELETE", link, 409)
            else:
                groups.set_link(db, key, white, linked=False)
                pending = worker.submit(call, api, "POST", "clients", 409, data)
            wait_for_writer(db, "dns_backend")
        pending.result(timeout=5)
    assert bool(call(api, "GET", "clients")) == assign_first
    assert bool(call(api, "GET", f"groups/{key}/lists")) == assign_first


def test_whitelist_requires_usable_list_on_assignment(api):
    black = call(api, "GET", "groups")[0]["id"]
    group = create_group(api, mode="whitelist")["id"]
    ip = "192.0.2.44"
    client = call(api, "POST", "clients", 201, {"ip_address": ip, "group_id": black})
    path = f"clients/{client['id']}"
    white = call(api, "GET", "lists")[1]["id"]
    call(api, "PUT", f"groups/{group}/lists/{white}", 204)
    call(api, "PATCH", f"lists/{white}", 200, {"enabled": False})
    call(api, "PATCH", path, 409, {"group_id": group})
    assert call(api, "GET", "clients") == [client]
    call(api, "PATCH", f"lists/{white}", 200, {"enabled": True})
    call(api, "PATCH", path, 200, {"group_id": group})
    call(api, "PATCH", f"lists/{white}", 409, {"enabled": False})
    call(api, "DELETE", f"groups/{group}", 409)


def test_client_commit_failure(api):
    group = call(api, "GET", "groups")[0]["id"]
    client = call(api, "POST", "clients", 201, {"ip_address": "192.0.2.9", "group_id": group})
    with connect("postgres", api[1]) as db:
        db.execute("CREATE TABLE allowed_ip(ip inet PRIMARY KEY)")
        db.execute("""
            ALTER TABLE clients ADD FOREIGN KEY (ip_address) REFERENCES allowed_ip(ip)
            DEFERRABLE INITIALLY DEFERRED NOT VALID
        """)
    call(api, "PATCH", f"clients/{client['id']}", 409, {"ip_address": "192.0.2.10", "name": "Modified"})
    assert call(api, "GET", "clients") == [client]


def test_revoked_token_blocks_all_configuration_operations(api):
    client, _, headers = api
    assert client.post("auth/logout", headers=headers).status_code == 204
    for method, path in OPERATIONS:
        response = send(api, method, path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
