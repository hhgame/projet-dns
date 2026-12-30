"""Aperçus via Uvicorn et PostgreSQL jetables, importeur monté en lecture seule."""

import sys
from unittest.mock import patch

import pytest

from app.admin.import_analysis import analyze_domains
from app.admin.uploads import MAX_BODY
from tests.admin.postgres_lists import PATH, call
from tests.postgres_roles import connect


def upload(api, key, content, mode="blacklist", status=200):
    client, _, headers = api
    response = client.post(
        f"{PATH}/{key}/import/preview", headers=headers,
        files={"file": ("secret.example", content)}, data={"list_type": mode},
    )
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert "secret.example" not in response.text
    return response.json()


def snapshot(db):
    return db.execute("""
        SELECT (SELECT jsonb_agg(l ORDER BY id) FROM lists l),
               (SELECT jsonb_agg(d ORDER BY id) FROM domains d),
               (SELECT jsonb_agg(g ORDER BY id) FROM dns_groups g),
               (SELECT jsonb_agg(a ORDER BY group_id, list_id) FROM group_lists a),
               (SELECT jsonb_agg(i ORDER BY id) FROM list_imports i)
    """).fetchone()


def test_preview_is_read_only_even_with_errors(api):
    client, database, headers = api
    black, white = call(api, "GET", 200)
    key = black["id"]
    with connect("postgres", database) as db:
        db.execute("INSERT INTO dns_groups(name, mode) VALUES ('Campus', 'blacklist')")
        db.execute("""
            REVOKE INSERT, UPDATE, DELETE ON lists, domains, dns_groups, group_lists, list_imports
            FROM dns_backend
        """)
        before = snapshot(db)
        groups = [{"id": i, "name": name, "mode": mode} for i, name, mode in db.execute(
            "SELECT id, name, mode FROM dns_groups WHERE mode='blacklist' ORDER BY id"
        )]
        assert len(groups) == 2
        content = b"0.0.0.0 ads.example.com\ndoubleclick.net\nADS.EXAMPLE.COM.\nbad_secret.example"
        assert upload(api, key, content) == {
            "valid_count": 2, "duplicate_count": 1, "error_count": 1,
            "sample": ["ads.example.com", "doubleclick.net"],
            "errors": [{"line": 4, "code": "invalid_domain"}], "groups": groups,
        }
        assert upload(api, key, b"secret.example\nbad_\n\xff") == {
            "valid_count": 0, "duplicate_count": 0, "error_count": 1, "sample": [],
            "errors": [{"line": None, "code": "invalid_encoding"}], "groups": groups,
        }
        result = upload(api, white["id"], "Münich.example.".encode(), "whitelist")
        assert result["sample"] == ["xn--mnich-kva.example"]
        assert [g["mode"] for g in result["groups"]] == ["whitelist"]
        upload(api, key, content, "whitelist", 409)
        upload(api, 2**53 - 1, content, status=404)
        assert snapshot(db) == before
    assert client.post("auth/logout", headers=headers).status_code == 204
    upload(api, key, content, status=401)


def test_no_compatible_group(api):
    _, database, _ = api
    white = call(api, "GET", 200)[1]
    with connect("postgres", database) as db:
        db.execute("DELETE FROM dns_groups WHERE mode='whitelist'")
    assert upload(api, white["id"], b"ok.example", "whitelist")["groups"] == []


def test_chunked_request(api):
    client, _, headers = api
    key = call(api, "GET", 200)[0]["id"]
    for size, status in ((1, 200), (MAX_BODY, 413)):
        chunks = iter([
            b'--test\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n',
            b"#" * size, b'\r\n--test\r\nContent-Disposition: form-data; name="list_type"\r\n\r\n',
            b"blacklist\r\n--test--\r\n",
        ])
        response = client.post(
            f"{PATH}/{key}/import/preview", content=chunks,
            headers={**headers, "Content-Type": 'multipart/form-data; boundary="test"'},
        )
        assert "content-length" not in response.request.headers
        assert response.status_code == status


def test_real_importer(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend("/proxy")
    with patch.dict(sys.modules):
        sys.modules.pop("db", None)
        sys.modules.pop("import_lists", None)
        import import_lists

        path = tmp_path / "hosts"
        content = ("\ufeff# test\r\n0.0.0.0 A a. FAß.de\talias\n::1 Münich.Example... # note\n"
                   "xn--mnich-kva.example\r127.0.0.1\nécole.fr a。b").encode()
        path.write_bytes(content)
        assert analyze_domains(content).domains == import_lists.read_domains(path)
        # Le proxy accepte un label arbitrairement allongé par des caractères
        # supprimés par IDNA. L'API borne l'entrée avant la conversion.
        path.write_bytes(("a" + "\u00ad" * 128 + ".example").encode())
        assert import_lists.read_domains(path) == ["a.example"]
        assert analyze_domains(path.read_bytes()).error_count == 1
        path.write_bytes(b"bad_name\nok.example\nbad_name")
        with pytest.raises(ValueError):
            import_lists.read_domains(path)
        result = analyze_domains(path.read_bytes())
        assert result.domains == ["ok.example"] and result.error_count == 2
