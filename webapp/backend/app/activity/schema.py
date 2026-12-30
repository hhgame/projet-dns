from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, model_validator

from ..admin.schema import Action, Instant, Text
from ..stats.schema import TrafficTotals

HISTORY_LIMIT = 100


class ActivityEntry(BaseModel):
    # Projection propre à l'activité personnelle, sans métadonnées administratives.
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    timestamp: Instant
    domain: Text
    qtype: Text
    action: Action


class PersonalActivity(TrafficTotals):
    client_ip: IPvAnyAddress
    group_name: Text
    group_mode: Literal["blacklist", "whitelist"]
    logs: list[ActivityEntry] = Field(max_length=HISTORY_LIMIT)

    @model_validator(mode="after")
    def check_history(self) -> Self:
        if len(self.logs) != min(self.total, HISTORY_LIMIT):
            raise ValueError("Historique incomplet")
        return self
