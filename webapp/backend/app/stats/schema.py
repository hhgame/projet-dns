from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

# Number.isSafeInteger côté Angular.
Count = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
Percentage = Annotated[float, Field(ge=0, le=100)]


class TrafficTotals(BaseModel):
    """Compteurs communs aux vues publique, administrative et personnelle."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    total: Count
    allowed: Count
    blocked: Count
    block_rate: Percentage | SkipJsonSchema[None] = Field(
        default=None, exclude_if=lambda rate: rate is None,
        description="Pourcentage omis si le trafic est nul.",
    )

    @model_validator(mode="after")
    def check_counts_and_compute_rate(self) -> Self:
        if self.total != self.allowed + self.blocked:
            raise ValueError("Compteurs DNS incohérents")
        if self.total:
            percent = Decimal(self.blocked * 100) / self.total
            self.block_rate = float(percent.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        else:
            self.block_rate = None
        return self


class PublicStats(TrafficTotals):
    """Décisions DNS sur 24 h et configuration active au moment de la lecture."""

    active_lists: Count
    total_domains: Count
