"""Tests HTTP explicites contre le service Compose, sans accès direct à la base."""

import httpx2
import pytest


@pytest.mark.parametrize(("route", "expected"), [("live", "ok"), ("ready", "ready")])
def test_running_backend(route, expected):
    response = httpx2.get(f"http://backend:8000/api/health/{route}", timeout=8, trust_env=False)
    assert response.status_code == 200
    assert response.json() == {"status": expected}


def test_running_public_stats():
    response = httpx2.get("http://backend:8000/api/public/stats", timeout=10, trust_env=False)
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
