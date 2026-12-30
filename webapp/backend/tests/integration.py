"""Tests HTTP contre le service Compose ou la boucle locale du lanceur isolé."""

import os

import httpx2
import pytest

HOST = "127.0.0.1" if os.getenv("TEST_LOOPBACK") == "1" else "backend"
API = f"http://{HOST}:8000/api"


@pytest.mark.parametrize(("route", "expected"), [("live", "ok"), ("ready", "ready")])
def test_running_backend(route, expected):
    response = httpx2.get(f"{API}/health/{route}", timeout=8, trust_env=False)
    assert response.status_code == 200
    assert response.json() == {"status": expected}


def test_running_public_stats():
    response = httpx2.get(f"{API}/public/stats", timeout=10, trust_env=False)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    counts = {"total", "allowed", "blocked", "active_lists", "total_domains"}
    assert set(data) == counts | ({"block_rate"} if data["total"] else set())
    assert all(type(data[key]) is int and 0 <= data[key] < 2**53 for key in counts)
    assert data["total"] == data["allowed"] + data["blocked"]
    if data["total"]:
        assert type(data["block_rate"]) in (int, float)
        assert abs(data["block_rate"] - 100 * data["blocked"] / data["total"]) <= 0.005001


def test_activity_closed_on_shared_test_network():
    for headers in ({}, {"X-Forwarded-For": "192.0.2.17", "X-Real-IP": "192.0.2.17"}):
        response = httpx2.get(f"{API}/me/activity", headers=headers, timeout=8, trust_env=False)
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"detail": "Activité personnelle indisponible."}


def test_admin_requires_bearer():
    with httpx2.Client(base_url=f"{API}/", trust_env=False) as client:
        for path in ("admin/stats", "admin/logs", "admin/lists", "admin/lists/1/domains"):
            response = client.get(path)
            assert response.status_code == 401
            assert response.headers["www-authenticate"] == "Bearer"
            assert response.headers["cache-control"] == "no-store"
        spec = client.get("openapi.json").json()
        assert {path: set(methods) for path, methods in spec["paths"].items()} == {
            "/api/health/live": {"get"}, "/api/health/ready": {"get"},
            "/api/public/stats": {"get"}, "/api/auth/login": {"post"},
            "/api/me/activity": {"get"},
            "/api/auth/logout": {"post"},
            "/api/admin/stats": {"get"}, "/api/admin/logs": {"get"},
            "/api/admin/lists": {"get", "post"}, "/api/admin/lists/{id}": {"patch", "delete"},
            "/api/admin/lists/{id}/domains": {"get", "post"},
            "/api/admin/lists/{id}/domains/{domain_id}": {"delete"},
            "/api/admin/lists/{id}/import/preview": {"post"},
            "/api/admin/lists/{id}/import": {"post"},
            "/api/admin/clients": {"get", "post"},
            "/api/admin/clients/{id}": {"patch", "delete"},
            "/api/admin/groups": {"get", "post"},
            "/api/admin/groups/{id}": {"patch", "delete"},
            "/api/admin/groups/{group_id}/lists": {"get"},
            "/api/admin/groups/{group_id}/lists/{list_id}": {"put", "delete"},
            "/api/admin/exceptions": {"get", "post"},
            "/api/admin/exceptions/{id}": {"patch", "delete"},
        }
        assert not spec.get("security")
        for path, methods in spec["paths"].items():
            protected = path == "/api/auth/logout" or path.startswith("/api/admin/")
            expected = [{"HTTPBearer": []}] if protected else []
            for operation in methods.values():
                assert operation.get("security", []) == expected
        assert {"AdminStats", "LogsPage", "DnsLog"} <= spec["components"]["schemas"].keys()
