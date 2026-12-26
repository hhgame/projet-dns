"""Tests HTTP explicites contre le service Compose, sans accès direct à la base."""

import httpx2
import pytest


@pytest.mark.parametrize(("route", "expected"), [("live", "ok"), ("ready", "ready")])
def test_running_backend(route, expected):
    response = httpx2.get(f"http://backend:8000/api/health/{route}", timeout=8, trust_env=False)
    assert response.status_code == 200
    assert response.json() == {"status": expected}
