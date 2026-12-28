"""Vérifications HTTP sur les copies PostgreSQL du lanceur isolé."""

import sys
from unittest.mock import patch

import pytest

from app.admin.domain_models import normalize_domain
from tests.admin.postgres_lists import FIELDS, PATH, call, concurrent
from tests.postgres_roles import connect


def path(key):
    return f"{PATH}/{key}/domains"


def request(api, method, url, expected, **kwargs):
    client, _, headers = api
    response = client.request(method, url, headers=headers, **kwargs)
    assert response.status_code == expected
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def page(api, key, offset=0, status=200, **filters):
    return request(api, "GET", path(key), status, params={"limit": 10, "offset": offset, **filters})


def add(api, key, domain, status=201):
    return request(api, "POST", path(key), status, json={"domain": domain})


def remove(api, key, domain_id, status=200):
    return request(api, "DELETE", f"{path(key)}/{domain_id}", status)


def test_pagination_ascii_search_and_empty_pages(api):
    key = call(api, "POST", 201, data=FIELDS)["id"]
    assert page(api, key) == {"total": 0, "items": []}
    names = [f"ads-{i}.example" for i in range(12)] + ["ads.example", "a0.example", "a-b.example"]
    for count, name in enumerate(names, 1):
        assert add(api, key, name)["domain_count"] == count
    first, second = page(api, key), page(api, key, 10)
    assert first["total"] == second["total"] == len(names)
    assert [row["domain"] for row in first["items"] + second["items"]] == sorted(names)
    assert page(api, key, q="   ") == first
    assert page(api, key, 10, q=" ADS- ")["total"] == 12
    assert page(api, key, 20, q="Ads-") == {"total": 12, "items": []}
    for literal in ("%", "_", "' OR true --"):
        assert page(api, key, q=literal) == {"total": 0, "items": []}
    assert call(api, "GET", 200)[-1]["domain_count"] == len(names)


def test_normalized_uniqueness_and_preserved_metadata(api):
    client, database, headers = api
    item = call(api, "POST", 201, data={
        **FIELDS, "source_type": "remote", "source_url": "https://dns.example/list", "enabled": False,
    })
    key = item["id"]
    with connect("dns_backend", database) as db:
        db.execute("INSERT INTO group_lists SELECT id, %s FROM dns_groups WHERE is_default", (key,))
        original = db.execute("SELECT updated_at FROM lists WHERE id=%s", (key,)).fetchone()[0]
    assert add(api, key, "  Münich.Example... ") == {**item, "domain_count": 1}
    canonical = "xn--mnich-kva.example"
    add(api, key, canonical, 409)
    row, = page(api, key)["items"]
    assert row["domain"] == canonical
    other = call(api, "GET", 200)[0]["id"]
    assert add(api, other, canonical)["domain_count"] == 3
    remove(api, other, row["id"], 404)
    assert remove(api, key, row["id"]) == item
    remove(api, key, row["id"], 404)
    with connect("dns_backend", database) as db:
        assert db.execute("SELECT count(*) FROM group_lists WHERE list_id=%s", (key,)).fetchone() == (1,)
        assert db.execute("SELECT updated_at FROM lists WHERE id=%s", (key,)).fetchone()[0] > original
    call(api, "DELETE", 204, key)
    page(api, key, status=404)
    add(api, key, canonical, 404)
    remove(api, key, row["id"], 404)
    assert client.post("auth/logout", headers=headers).status_code == 204
    page(api, other, status=401)
    add(api, other, "example.test", 401)
    remove(api, other, row["id"], 401)


def test_concurrent_duplicate_and_removal(api):
    key = call(api, "POST", 201, data=FIELDS)["id"]
    results = concurrent(api, [
        ("POST", path(key), {"domain": name}) for name in ("Straße.example.", "strasse.EXAMPLE")
    ])
    assert sorted(r.status_code for r in results) == [201, 409]
    row, = page(api, key)["items"]
    results = concurrent(api, [("DELETE", f"{path(key)}/{row['id']}", None)] * 2)
    assert sorted(r.status_code for r in results) == [200, 404]
    assert page(api, key)["total"] == 0


def test_last_domain_of_default_group_and_wrong_list(api):
    _, database, _ = api
    black, white = call(api, "GET", 200)
    key = white["id"]
    with connect("dns_backend", database) as db:
        db.execute("UPDATE dns_groups SET is_default = false WHERE is_default")
        db.execute("UPDATE dns_groups SET is_default = true WHERE mode = 'whitelist'")
    results = concurrent(api, [
        ("DELETE", f"{path(key)}/{row['id']}", None) for row in page(api, key)["items"]
    ])
    assert sorted(r.status_code for r in results) == [200, 409]
    last, = page(api, key)["items"]
    foreign = page(api, black["id"])["items"][0]
    remove(api, key, foreign["id"], 404)
    remove(api, key, last["id"], 409)
    assert page(api, key)["items"] == [last]


def test_two_whitelists_for_one_client_group(api):
    _, database, _ = api
    first = call(api, "GET", 200)[1]["id"]
    second = call(api, "POST", 201, data={**FIELDS, "list_type": "whitelist"})["id"]
    with connect("dns_backend", database) as db:
        group = db.execute("SELECT id FROM dns_groups WHERE mode='whitelist'").fetchone()[0]
        db.execute("INSERT INTO clients(ip_address,group_id) VALUES ('192.0.2.1',%s)", (group,))
        db.execute("INSERT INTO group_lists VALUES (%s,%s)", (group, second))
    one, two = page(api, first)["items"]
    assert remove(api, first, one["id"])["domain_count"] == 1
    remove(api, first, two["id"], 409)  # La seconde liste est vide.
    add(api, second, "another.example")
    second_id = page(api, second)["items"][0]["id"]
    results = concurrent(api, [
        ("DELETE", f"{path(first)}/{two['id']}", None),
        ("DELETE", f"{path(second)}/{second_id}", None),
    ])
    assert sorted(r.status_code for r in results) == [200, 409]
    assert page(api, first)["total"] + page(api, second)["total"] == 1


def test_commit_failure_rolls_back_domain_and_timestamp(api):
    _, database, _ = api
    key = call(api, "POST", 201, data=FIELDS)["id"]
    with connect("postgres", database) as owner:
        # Seule cette copie impose un échec différé après l'écriture du domaine.
        owner.execute("CREATE TABLE allowed_domains(domain text PRIMARY KEY)")
        owner.execute("""
            ALTER TABLE domains ADD FOREIGN KEY (domain) REFERENCES allowed_domains(domain)
            DEFERRABLE INITIALLY DEFERRED NOT VALID
        """)
        before = owner.execute("SELECT updated_at FROM lists WHERE id=%s", (key,)).fetchone()
        assert add(api, key, "secret.example", 409) == {"detail": "Conflit de configuration."}
        assert owner.execute("SELECT updated_at FROM lists WHERE id=%s", (key,)).fetchone() == before
    assert page(api, key)["total"] == 0


def test_proxy_and_importer_compatibility(api, monkeypatch):
    _, database, _ = api
    monkeypatch.syspath_prepend("/proxy")
    for name, value in {
        "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": database,
        "DB_USER": "dns_proxy", "DB_PASSWORD": "test-dns_proxy",
    }.items():
        monkeypatch.setenv(name, value)
    # db lit la configuration à l'import. Ne pas réutiliser le pool d'un autre test.
    with patch.dict(sys.modules):
        sys.modules.pop("db", None)
        sys.modules.pop("import_lists", None)
        import db as proxy
        import import_lists

        for value in (" Münich.Example... ", "faß.de", "a。b", "École.fr", "example", "a" * 63):
            assert normalize_domain(value) == import_lists.normalize_domain(value)
        for value in ("", ".", "a..b", "https://example.org", "foo_bar", "x" * 64, "é" * 60):
            for normalize in (normalize_domain, import_lists.normalize_domain):
                with pytest.raises(ValueError):
                    normalize(value)

        black, white = call(api, "GET", 200)
        with connect("dns_backend", database) as db:
            db.execute("INSERT INTO clients(ip_address,group_id) SELECT '192.0.2.2',id FROM dns_groups WHERE mode='whitelist'")
        proxy.init_db()
        try:
            host = "www.xn--mnich-kva.example."
            for ip, item, blocked in (("192.0.2.1", black, False), ("192.0.2.2", white, True)):
                assert proxy.evaluate_query(ip, host)[0] is blocked
                add(api, item["id"], "Münich.Example.")
                decision = proxy.evaluate_query(ip, host)
                assert decision[0] is not blocked and decision[4] == item["id"]
                row, = page(api, item["id"], q="xn--")["items"]
                assert remove(api, item["id"], row["id"]) == item
                assert proxy.evaluate_query(ip, host)[0] is blocked
        finally:
            proxy.close_db()
