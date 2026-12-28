"""Accès HTTP réels avec Uvicorn et une base jetable par scénario."""

import secrets
from datetime import timedelta

import pytest

from tests.admin.postgres_admin import insert
from tests.auth.postgres_cli import run_cli
from tests.auth.postgres_http import running_api
from tests.postgres_roles import connect, copy_for_writes

PAGE = {"limit": 10, "offset": 0, "order": "desc"}
READS = (("admin/stats", {}), ("admin/logs", PAGE))


@pytest.fixture
def api():
    database = copy_for_writes("stats_test")
    password = secrets.token_urlsafe()
    code, _ = run_cli(database, "operator", password, password)
    assert code == 0
    private = [password, "$argon2", "Traceback", "192.0.2.17", "secret.example", "query_logs"]
    with running_api(database, private) as client:
        login = client.post("auth/login", json={"username": "operator", "password": password})
        assert login.status_code == 200
        token = login.json()["access_token"]
        private.append(token)
        yield client, database, {"Authorization": "Bearer " + token}


def read(client, headers, path, **params):
    response = client.get(path, headers=headers, params=params)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_real_admin_dashboard_and_logs(api):
    client, database, headers = api
    empty = read(client, headers, "admin/stats")
    assert empty["total"] == 0 and "block_rate" not in empty
    assert len(empty["timeline"]) == 24
    assert empty["top_clients"] == empty["recent_queries"] == empty["top_blocked"] == []
    assert read(client, headers, "admin/logs", **PAGE) == {"items": [], "total": 0}
    with connect("dns_backend", database) as db:
        start = db.execute("SELECT date_trunc('second', now()) - interval '1 hour'").fetchone()[0]
        end = start + timedelta(minutes=1)
        insert(db, [
            (start, "192.0.2.17", "secret.example", "BLOCKED", "Staff") for _ in range(11)
        ] + [
            (start, "192.0.2.17", "secret.example", "ALLOWED", "Staff"),
            (end, "192.0.2.17", "secret.example", "BLOCKED", "Staff"),
            (end, "2001:db8::1", "", "BLOCKED", "Default"),
            (end, "2001:db8::1", ".", "BLOCKED", "Default"),
        ])

    dashboard = read(client, headers, "admin/stats")
    public = read(client, {}, "public/stats")
    for key in ("total", "allowed", "blocked", "block_rate", "active_lists"):
        assert dashboard[key] == public[key]
    assert dashboard["total"] == 15 and dashboard["blocked"] == 14
    assert len(dashboard["timeline"]) == 24
    assert sum(p["blocked"] for p in dashboard["timeline"]) == 14
    assert dashboard["top_blocked"][1] == {"domain": ".", "hits": 2}
    assert dashboard["top_clients"][0] == {"client_ip": "192.0.2.17", "total": 13, "blocked": 12}
    assert [r["domain"] for r in dashboard["recent_queries"][:2]] == [".", "."]
    first = read(client, headers, "admin/logs", **PAGE)
    assert first["total"] == 15 and len(first["items"]) == 10
    assert first["items"][0]["domain"] == "."
    assert first["items"][0]["matched_list_name"] is None

    filters = {
        **PAGE, "order": "asc", "ip": "0.2.17", "domain": "SECRET", "group_name": "sta",
        "action": "BLOCKED", "from": start.isoformat(), "to": end.isoformat(),
    }
    page = read(client, headers, "admin/logs", **filters)
    assert page["total"] == 11 and len(page["items"]) == 10
    last = read(client, headers, "admin/logs", **{**filters, "offset": 10})
    ids = [row["id"] for row in page["items"] + last["items"]]
    assert len(set(ids)) == 11 and ids == sorted(ids)
    beyond = read(client, headers, "admin/logs", **{**filters, "offset": 20})
    assert beyond == {"items": [], "total": 11}
    invalid = client.get("admin/logs", headers=headers, params={**filters, "domain": "secret.example", "limit": 9})
    assert invalid.status_code == 422 and invalid.json() == {"detail": "Paramètres invalides."}


def test_logout_blocks_both_reads(api):
    client, _, headers = api
    for path, params in READS:
        read(client, headers, path, **params)
    assert client.post("auth/logout", headers=headers).status_code == 204
    for path, params in READS:
        response = client.get(path, params=params, headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.headers["cache-control"] == "no-store"
    assert client.get("public/stats").status_code == 200


def test_reads_during_writes_and_after_permission_loss(api):
    client, database, headers = api
    with connect("dns_proxy", database) as proxy, proxy.transaction():
        proxy.execute("""
            INSERT INTO query_logs (client_ip, domain, qtype, action)
            VALUES ('192.0.2.17', 'secret.example', 'A', 'ALLOWED')
        """)
        for path, params in READS:
            assert read(client, headers, path, **params)["total"] == 0
    for path, params in READS:
        assert read(client, headers, path, **params)["total"] == 1
    with connect("postgres", database) as owner:
        owner.execute("REVOKE SELECT ON query_logs FROM dns_backend")
    for path, params in READS:
        response = client.get(path, params=params, headers=headers)
        assert response.status_code == 500
        assert response.json() == {"detail": "Erreur interne"}
        assert response.headers["cache-control"] == "no-store"
