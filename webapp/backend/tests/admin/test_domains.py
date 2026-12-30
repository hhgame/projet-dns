import psycopg
import pytest
from pydantic import ValidationError

from app.admin.domain_models import DomainPage, normalize_domain

PATH = "/api/admin/lists/1/domains"
MAX_NAME = ".".join(["a" * 63] * 3 + ["b" * 61])


@pytest.mark.parametrize("value,expected", [
    ("  Münich.Example... ", "xn--mnich-kva.example"),
    ("Straße.DE", "strasse.de"), ("example。ORG", "example.org"),
    ("école.fr", "xn--cole-9oa.fr"), ("LOCALHOST", "localhost"),
    ("a" * 63, "a" * 63), (MAX_NAME + ".", MAX_NAME),
])
def test_normalization(value, expected):
    assert normalize_domain(value) == expected


def test_idna_input_limits_before_conversion(monkeypatch):
    # Les traits d'union conditionnels disparaissent dans le codec IDNA.
    label = "a" + "\u00ad" * 127
    boundary = "。".join([label] * 3 + [label[:-3]])
    assert len(boundary) == 512
    assert normalize_domain(f" {boundary}... ") == "a.a.a.a"

    def forbidden(*_):
        pytest.fail("Conversion IDNA appelée sur un candidat hors limite")

    monkeypatch.setattr("encodings.idna.ToASCII", forbidden)
    for candidate in (label + "\u00ad", boundary + "\u00ad", "界" * 256):
        with pytest.raises(ValueError, match="trop long"):
            normalize_domain(candidate)


def test_individual_idna_limit(admin):
    response = admin.post(PATH, json={"domain": "a" + "\u00ad" * 128})
    assert response.status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("value", [
    None, 42, False, [], "", "   ", ".", "..", ".example", "a..b", "two names",
    "https://private.example", "a/b", "foo:80", "*", "a_b", "a-.org", "-a.org",
    "a\x00b", "x" * 64, MAX_NAME + "a", "é" * 60 + ".org",
])
def test_invalid_domain(admin, value):
    response = admin.post(PATH, json={"domain": value})
    assert response.status_code == 422
    assert response.json() == {"detail": "Paramètres invalides."}
    assert response.headers["cache-control"] == "no-store"
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("body", [{}, {"domain": "ok.example", "list_id": 2}, ["ok.example"]])
def test_strict_body(admin, body):
    assert admin.post(PATH, json=body).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("query", [
    "offset=0", "limit=10", "limit=1&offset=0", "limit=10&offset=-1", "limit=10&offset=1.5",
    "limit=10&offset=0&unknown=1", "limit=10&offset=0&q=a&q=b", "limit=10&offset=0&q=%00",
])
def test_invalid_pagination(admin, query):
    assert admin.get(PATH + "?" + query).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


def test_invalid_target_or_parameters(admin):
    for domain_id in ("0", "-1", "1.0", "abc", str(2**53)):
        assert admin.delete(f"{PATH}/{domain_id}").status_code == 422
    assert admin.delete(PATH + "/1?unexpected=1").status_code == 422
    assert admin.post(PATH + "?id=3", json={"domain": "ok.example"}).status_code == 422
    admin.app.state.pool.connection.assert_not_called()


@pytest.mark.parametrize("other", [
    {"id": 1, "domain": "b.test"}, {"id": 2, "domain": "a.test"},
    {"id": 2, "domain": "B.test"}, {"id": 2, "domain": "b.test."},
])
def test_reject_inconsistent_output(other):
    with pytest.raises(ValidationError):
        DomainPage(total=2, items=[{"id": 1, "domain": "a.test"}, other])


@pytest.mark.parametrize("error,status", [(psycopg.OperationalError, 503), (psycopg.ProgrammingError, 500)])
def test_read_failure(admin, caplog, error, status):
    admin.app.state.pool.connection.side_effect = error("private-diagnostic")
    response = admin.get(PATH + "?limit=10&offset=0")
    assert response.status_code == status
    assert "private-diagnostic" not in response.text + caplog.text
    assert response.headers["cache-control"] == "no-store"


def test_openapi(admin):
    paths = admin.app.openapi()["paths"]
    assert len(paths) == 22 and sum(map(len, paths.values())) == 32
    base = "/api/admin/lists/{id}/domains"
    params = paths[base]["get"]["parameters"]
    assert {p["name"] for p in params if p["required"]} == {"limit", "offset", "id"}
    assert [p["name"] for p in params if not p["required"]] == ["q"]
    for operation, status, model in (
        (paths[base]["get"], "200", "DomainPage"),
        (paths[base]["post"], "201", "DnsList"),
        (paths[base + "/{domain_id}"]["delete"], "200", "DnsList"),
    ):
        response = operation["responses"][status]
        assert response["content"]["application/json"]["schema"]["$ref"] == f"#/components/schemas/{model}"
