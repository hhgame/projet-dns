from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.admin.schema import AdminStats, BlockedDomain, DnsLog, LogsPage, LogsQuery, RecentQuery
from app.stats.schema import PublicStats

PARAMS = {"limit": "10", "offset": "0", "order": "desc"}
NOW = datetime(2026, 12, 27, 15, 17, tzinfo=UTC)
ENTRY = dict(
    id=1, timestamp=NOW, client_ip="2001:db8::17", domain="test.example",
    qtype="AAAA", group_name="École", action="BLOCKED", reason="", matched_list_name=None,
)


@pytest.mark.parametrize("domain", ["", "   "])
def test_domain_validation_stays_strict(domain):
    with pytest.raises(ValidationError):
        BlockedDomain(domain=domain, hits=1)
    with pytest.raises(ValidationError):
        DnsLog.model_validate({**ENTRY, "domain": domain})
    with pytest.raises(ValidationError):
        RecentQuery(timestamp=NOW, client_ip="192.0.2.1", domain=domain, qtype="NS", action="ALLOWED")


def test_angular_query():
    params = {
        **PARAMS, "ip": "db8::17", "domain": "mediA.example",
        "group_name": "Étudiants & invités", "action": "BLOCKED",
        "from": "2026-03-28T23:00:00.000Z", "to": "2026-03-29T22:00:00.000Z",
    }
    query = LogsQuery.model_validate(params)
    assert (query.limit, query.offset) == (10, 0)
    assert query.to - query.from_ == timedelta(hours=23)
    assert query.model_dump(by_alias=True).keys() == params.keys()


@pytest.mark.parametrize("missing", ["limit", "offset", "order"])
def test_required_params(missing):
    with pytest.raises(ValidationError):
        LogsQuery.model_validate({k: v for k, v in PARAMS.items() if k != missing})


@pytest.mark.parametrize("invalid", [
    {"limit": 0}, {"limit": 11}, {"offset": "-1"}, {"offset": 1.5},
    {"offset": True}, {"offset": 2**53}, {"order": "asc, domain"},
    {"action": "allowed"}, {"reason": "ignored"}, {"group_name": "  "},
    {"ip": "\x00"}, {"from": "2026-12-27"}, {"to": "2026-12-27T12:00:00"},
    {"to": "2026-12-27T12:00:00+02:00"}, {"to": "1234567890"},
    {"from": "2026-12-27T12:00:00Z", "to": "2026-12-27T12:00:00Z"},
    {"from": "2026-12-28T12:00:00Z", "to": "2026-12-27T12:00:00Z"},
])
def test_bad_query(invalid):
    with pytest.raises(ValidationError):
        LogsQuery.model_validate({**PARAMS, **invalid})


@pytest.mark.parametrize("change", [
    {"id": 0}, {"id": 2**53}, {"action": "unknown"}, {"domain": " "},
    {"timestamp": "invalid"}, {"matched_list_name": ""}, {"client_ip": "bad"},
])
def test_invalid_item(change):
    with pytest.raises(ValidationError):
        LogsPage(total=1, items=[{**ENTRY, **change}])


def test_bad_page():
    with pytest.raises(ValidationError):
        LogsPage(total=2, items=[ENTRY, ENTRY])
    with pytest.raises(ValidationError):
        LogsPage.model_validate(dict(total=12, items=[ENTRY]), context={"offset": 0})


def test_last_page_survives_serialization_without_offset():
    page = LogsPage.model_validate(dict(total=11, items=[ENTRY]), context={"offset": 10})
    assert LogsPage.model_validate_json(page.model_dump_json()) == page
    assert page.model_dump(mode="json")["items"][0]["matched_list_name"] is None


@pytest.fixture
def dashboard():
    return dict(
        total=1, allowed=0, blocked=1, total_clients=0, total_groups=2, active_lists=2,
        timeline=[
            dict(timestamp=NOW + timedelta(hours=i), allowed=0, blocked=int(i == 0))
            for i in range(24)
        ],
        top_clients=[dict(client_ip="192.0.2.1", total=1, blocked=1)],
        top_blocked=[dict(domain="test.example", hits=1)], recent_queries=[],
    )


def test_public_model_rejects_admin_fields(dashboard):
    with pytest.raises(ValidationError):
        PublicStats.model_validate({**dashboard, "total_domains": 4})


@pytest.mark.parametrize("invalid", [
    {"total": 0}, {"total_groups": -1},
    {"top_clients": [dict(client_ip="192.0.2.1", total=1, blocked=2)]},
    {"top_blocked": [dict(domain="test.example", hits=2)]},
])
def test_bad_dashboard(dashboard, invalid):
    with pytest.raises(ValidationError):
        AdminStats.model_validate({**dashboard, **invalid})


@pytest.mark.parametrize("change", [{"timestamp": NOW}, {"blocked": 1}])
def test_bad_timeline(dashboard, change):
    dashboard["timeline"][1].update(change)
    with pytest.raises(ValidationError):
        AdminStats.model_validate(dashboard)
