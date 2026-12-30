"""Appels administratifs adressés exclusivement à l’API jetable de la fixture api."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

OPERATIONS = [
    ("GET", "clients"), ("POST", "clients"), ("PATCH", "clients/1"), ("DELETE", "clients/1"),
    ("GET", "groups"), ("POST", "groups"), ("PATCH", "groups/1"), ("DELETE", "groups/1"),
    ("GET", "groups/1/lists"), ("PUT", "groups/1/lists/1"), ("DELETE", "groups/1/lists/1"),
    ("GET", "exceptions"), ("POST", "exceptions"), ("PATCH", "exceptions/1"), ("DELETE", "exceptions/1"),
]


def send(api, method, path, body=None):
    client, _, headers = api
    kwargs = {} if body is None else {"json": body}
    response = client.request(method, "admin/" + path, headers=headers, **kwargs)
    assert response.headers["cache-control"] == "no-store"
    if response.status_code == 204:
        assert not response.content and "content-type" not in response.headers
    if response.status_code >= 400:
        assert set(response.json()) == {"detail"}
        assert not any(v in response.text for v in ("secret.example", "192.0.2.", "psycopg", "SELECT"))
    return response


def call(api, method, path, status=200, body=None):
    response = send(api, method, path, body)
    assert response.status_code == status
    return response.json() if response.content else None


def race(api, first, second):
    barrier = Barrier(2, timeout=5)

    def run(operation):
        barrier.wait()
        return send(api, *operation).status_code

    with ThreadPoolExecutor(2) as workers:
        return list(workers.map(run, (first, second), timeout=12))
