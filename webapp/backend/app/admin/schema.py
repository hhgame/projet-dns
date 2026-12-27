from datetime import UTC, timedelta
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyAddress,
    ValidationInfo,
    field_validator,
    model_validator,
)

from ..stats.schema import Count, TrafficTotals

PAGE_SIZE = 10
PositiveCount = Annotated[Count, Field(gt=0)]
Text = Annotated[str, Field(pattern=r"\S")]
Instant = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]
Action = Literal["ALLOWED", "BLOCKED"]


class InternalModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class TrafficPoint(InternalModel):
    timestamp: Instant
    allowed: Count
    blocked: Count


class BlockedDomain(InternalModel):
    domain: Text
    hits: PositiveCount


class ActiveClient(InternalModel):
    client_ip: IPvAnyAddress
    total: PositiveCount
    blocked: Count


class RecentQuery(InternalModel):
    timestamp: Instant
    client_ip: IPvAnyAddress
    domain: Text
    qtype: Text
    action: Action


class AdminStats(TrafficTotals):
    total_clients: Count
    total_groups: Count
    active_lists: Count
    timeline: list[TrafficPoint] = Field(min_length=24, max_length=24)
    top_blocked: list[BlockedDomain] = Field(max_length=5)
    top_clients: list[ActiveClient] = Field(max_length=5)
    recent_queries: list[RecentQuery] = Field(max_length=5)

    @model_validator(mode="after")
    def check_dashboard(self) -> Self:
        start = self.timeline[0].timestamp
        for hour, point in enumerate(self.timeline):
            if point.timestamp != start + timedelta(hours=hour):
                raise ValueError("Tranches horaires non consécutives")
        if (
            sum(p.allowed for p in self.timeline) != self.allowed
            or sum(p.blocked for p in self.timeline) != self.blocked
        ):
            raise ValueError("Trafic horaire incohérent")
        if sum(d.hits for d in self.top_blocked) > self.blocked:
            raise ValueError("Classement des domaines incohérent")
        if (
            any(c.blocked > c.total for c in self.top_clients)
            or sum(c.blocked for c in self.top_clients) > self.blocked
            or sum(c.total - c.blocked for c in self.top_clients) > self.allowed
        ):
            raise ValueError("Classement des clients incohérent")
        if len(self.recent_queries) > self.total:
            raise ValueError("Trop de requêtes récentes")
        return self


class LogsQuery(InternalModel):
    """Paramètres effectivement envoyés par le service Angular."""

    limit: int = Field(ge=PAGE_SIZE, le=PAGE_SIZE)
    offset: Count
    order: Literal["asc", "desc"]
    ip: Text | None = None
    domain: Text | None = None
    group_name: Text | None = None
    action: Action | None = None
    from_: AwareDatetime | None = Field(default=None, alias="from")
    to: AwareDatetime | None = None

    @field_validator("limit", "offset", mode="before")
    @classmethod
    def parse_integer(cls, value):
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)
        if type(value) is not int:
            raise ValueError("Entier décimal attendu")
        return value

    @field_validator("ip", "domain", "group_name")
    @classmethod
    def check_fragment(cls, value):
        if value is not None and "\x00" in value:
            raise ValueError("Caractère nul interdit")
        return value

    @field_validator("from_", "to", mode="before")
    @classmethod
    def parse_date(cls, value):
        if value is not None and (not isinstance(value, str) or "T" not in value):
            raise ValueError("Date ISO 8601 attendue")
        return value

    @model_validator(mode="after")
    def check_period(self) -> Self:
        for bound in (self.from_, self.to):
            if bound is not None and bound.utcoffset() != timedelta(0):
                raise ValueError("Borne UTC attendue")
        if self.from_ and self.to and self.from_ >= self.to:
            raise ValueError("Intervalle vide ou inversé")
        return self


class DnsLog(RecentQuery):
    id: PositiveCount
    group_name: Text
    reason: str
    matched_list_name: Text | None


class LogsPage(InternalModel):
    total: Count
    items: list[DnsLog] = Field(max_length=PAGE_SIZE)

    @model_validator(mode="after")
    def check_page(self, info: ValidationInfo) -> Self:
        # Le décalage n'est pas transmis dans le JSON. Ne pas supposer que
        # toute page revalidée sans contexte est la première.
        offset = (info.context or {}).get("offset")
        if len(self.items) > self.total:
            raise ValueError("Nombre de journaux supérieur au total")
        if offset is not None and len(self.items) != min(PAGE_SIZE, max(0, self.total - offset)):
            raise ValueError("Taille de page incohérente")
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Identifiants de journaux dupliqués")
        return self
