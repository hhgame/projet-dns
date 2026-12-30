"""Sources ASGI fictives et lecture via le véritable pool dns_backend."""

from ipaddress import ip_address

import pytest
from fastapi.testclient import TestClient

from app.activity.queries import read_activity
from app.main import create_app
from tests.postgres_roles import connect, copy_for_writes

PATH = "/api/me/activity"
A = "192.0.2.17"
B = "2001:db8::17"
MAPPED = "::ffff:192.0.2.17"


@pytest.fixture
def database(local_config, monkeypatch):
    name = copy_for_writes("stats_test")
    monkeypatch.setenv("DB_NAME", name)
    monkeypatch.setenv("DB_PORT", "55432")
    monkeypatch.setenv("DB_PASSWORD", "test-dns_backend")
    monkeypatch.setenv("ACTIVITY_MODE", "direct")
    monkeypatch.setenv("ACTIVITY_DIRECT_IPS", ",".join((A, B, MAPPED)))
    return name


def get(source):
    with TestClient(create_app(), client=(source, 1234)) as client:
        response = client.get(PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_exact_source_isolates_both_counts_and_entries(database):
    with connect("dns_proxy", database) as writer:
        writer.execute("""
            INSERT INTO query_logs(client_ip,domain,qtype,action,group_name,reason,matched_list_name)
            VALUES (%s,'alpha.example','A','ALLOWED','Old','private','secret'),
                   (%s,'','NS','BLOCKED','Old','private','secret'),
                   (%s,'.','NS','ALLOWED','Old','private','secret'),
                   (%s,'beta.example','AAAA','BLOCKED','Old','private','secret'),
                   (%s,'other.example','MX','BLOCKED','Old','private','secret'),
                   (%s,'mapped.example','A','ALLOWED','Old','private','secret'),
                   (%s,'network.example','A','ALLOWED','Old','private','secret')
        """, (A, A, A, B, B, MAPPED, A + "/24"))
    alpha, beta, mapped = get(A), get("2001:0DB8:0:0:0:0:0:17"), get(MAPPED)
    assert set(alpha) == {"client_ip", "group_name", "group_mode", "total", "allowed", "blocked", "block_rate", "logs"}
    assert (alpha["total"], alpha["allowed"], alpha["blocked"], alpha["block_rate"]) == (3, 2, 1, 33.33)
    assert (beta["total"], beta["allowed"], beta["blocked"], beta["block_rate"]) == (2, 0, 2, 100)
    assert (mapped["total"], mapped["allowed"], mapped["blocked"], mapped["block_rate"]) == (1, 1, 0, 0)
    assert [entry["domain"] for entry in alpha["logs"]] == [".", ".", "alpha.example"]
    assert [entry["domain"] for entry in beta["logs"]] == ["other.example", "beta.example"]
    assert [entry["domain"] for entry in mapped["logs"]] == ["mapped.example"]
    for data, source in ((alpha, A), (beta, B), (mapped, MAPPED)):
        assert ip_address(data["client_ip"]) == ip_address(source)
        assert data["group_name"] == "Default" and data["group_mode"] == "blacklist"
        for entry in data["logs"]:
            assert set(entry) == {"domain", "timestamp", "qtype", "action"}
            assert entry["timestamp"].endswith("Z")
    with TestClient(create_app(), client=(A, 1234)) as client:
        for header in ("Forwarded", "X-Real-IP", "X-Forwarded-For"):
            assert client.get(PATH, headers={header: B}).status_code == 403
        assert client.get(PATH, headers={"Client-IP": B, "Authorization": "Bearer ignored"}).json() == alpha
        assert client.get(PATH, params={"ip": B}).status_code == 422


def test_current_group_not_historical_group(database):
    with connect("dns_backend", database) as db, connect("dns_proxy", database) as proxy:
        default, minors = db.execute("SELECT id FROM dns_groups ORDER BY is_default DESC").fetchall()
        db.execute("INSERT INTO clients(ip_address,group_id) VALUES (%s,%s)", (A, default[0]))
        proxy.execute("""
            INSERT INTO query_logs(client_ip,domain,qtype,action,group_id,group_name)
            VALUES (%s,'before.example','A','ALLOWED',%s,'Default')
        """, (A, default[0]))
        before = get(A)
        db.execute("UPDATE clients SET group_id=%s WHERE ip_address=%s", (minors[0], A))
        assert get(A) == {**before, "group_name": "Mineurs", "group_mode": "whitelist"}
        db.execute("DELETE FROM clients WHERE ip_address=%s", (A,))
        assert get(A) == before
        with db.transaction():
            db.execute("UPDATE dns_groups SET is_default=false WHERE is_default")
            db.execute("UPDATE dns_groups SET is_default=true WHERE id=%s", (minors[0],))
        assert get(A) == {**before, "group_name": "Mineurs", "group_mode": "whitelist"}


def test_authorized_without_history(database):
    with connect("dns_backend", database) as db:
        db.execute("INSERT INTO clients(ip_address,group_id) SELECT %s,id FROM dns_groups WHERE name='Mineurs'", (B,))
    expected = {"total": 0, "allowed": 0, "blocked": 0, "logs": []}
    assert get(A) == {**expected, "client_ip": A, "group_name": "Default", "group_mode": "blacklist"}
    assert get(B) == {**expected, "client_ip": B, "group_name": "Mineurs", "group_mode": "whitelist"}


def test_exact_time_bounds_and_utc(database):
    # T reste fixe jusqu'au COMMIT. Le rôle de lecture est celui de l'API.
    with connect("postgres", database) as db, db.transaction():
        db.execute("SET LOCAL TIME ZONE 'Asia/Kathmandu'")
        db.execute("""
            INSERT INTO query_logs(client_ip, timestamp, domain, qtype, action)
            SELECT %s, CURRENT_TIMESTAMP + delta, label, 'HTTPS', 'ALLOWED'
            FROM (VALUES
                (INTERVAL '-24 hours -1 microsecond','old.example'),
                (INTERVAL '-24 hours','start.example'),
                (INTERVAL '-1 microsecond','last.example'),
                (INTERVAL '0','end.example'),
                (INTERVAL '1 microsecond','future.example')
            ) AS samples(delta,label)
        """, (A,))
        db.execute("SET LOCAL ROLE dns_backend")
        result = read_activity(db, ip_address(A))
        assert result.total == result.allowed == 2 and result.blocked == 0
        assert [row.domain for row in result.logs] == ["last.example", "start.example"]
        assert [row.timestamp for row in result.logs] == list(db.execute("""
            SELECT CURRENT_TIMESTAMP - INTERVAL '1 microsecond', CURRENT_TIMESTAMP - INTERVAL '24 hours'
        """).fetchone())
        assert all(row["timestamp"].endswith("Z") for row in result.model_dump(mode="json")["logs"])


def test_latest_hundred_and_full_counters(database):
    with connect("dns_proxy", database) as db:
        db.execute("""
            INSERT INTO query_logs(client_ip, timestamp, domain, qtype, action)
            SELECT %s, CURRENT_TIMESTAMP - INTERVAL '2 minutes', n::text || '.example', 'A',
                   CASE WHEN n <= 6 THEN 'BLOCKED' ELSE 'ALLOWED' END
            FROM generate_series(1,105) n ORDER BY n
        """, (A,))
        db.execute("""
            INSERT INTO query_logs(client_ip, timestamp, domain, qtype, action)
            VALUES (%s, CURRENT_TIMESTAMP - INTERVAL '1 minute', 'latest.example','A','BLOCKED')
        """, (A,))
    data = get(A)
    assert (data["total"], data["allowed"], data["blocked"], data["block_rate"]) == (106, 99, 7, 6.6)
    assert [row["domain"] for row in data["logs"]] == [
        "latest.example", *(f"{i}.example" for i in range(105, 6, -1))
    ]
    assert get(A) == data


def test_missing_default_is_not_an_empty_history(database, caplog):
    with connect("dns_backend", database) as db:
        db.execute("UPDATE dns_groups SET is_default=false WHERE is_default")
    with TestClient(create_app(), client=(A, 1234)) as client:
        response = client.get(PATH)
    assert response.status_code == 500
    assert response.json() == {"detail": "Erreur interne"}
    assert response.headers["cache-control"] == "no-store"
    assert A not in caplog.text


def test_invalid_personal_log_fails_closed_only_for_its_source(database, caplog):
    with connect("dns_proxy", database) as db:
        db.execute("""
            INSERT INTO query_logs(client_ip,domain,qtype,action,reason)
            VALUES (%s,'private.example',' ','BLOCKED','private-marker')
        """, (A,))
    assert get(B)["total"] == 0
    with TestClient(create_app(), client=(A, 1234)) as client:
        response = client.get(PATH)
    assert response.status_code == 500
    assert response.json() == {"detail": "Erreur interne"}
    assert response.headers["cache-control"] == "no-store"
    for marker in (A, "private.example", "private-marker", "query_logs", "Traceback"):
        assert marker not in response.text + caplog.text
