import re
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator, AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator, with_config,
)
from typing_extensions import TypedDict

from ..stats.schema import Count


def normalize_name(value: str) -> str:
    # trim() côté Angular inclut aussi le caractère U+FEFF.
    start, end = 0, len(value)
    while start < end and (value[start].isspace() or value[start] == "\ufeff"):
        start += 1
    while end > start and (value[end - 1].isspace() or value[end - 1] == "\ufeff"):
        end -= 1
    name = value[start:end]
    if not name or "\x00" in name:
        raise ValueError("Nom invalide")
    return name


def check_url(value: str) -> str:
    if not re.match(r"^https?://[^/]", value, re.I) or re.search(r"[\s\\\x00-\x1f\ufeff]", value):
        raise ValueError("URL absolue attendue")
    url = AnyHttpUrl(value)
    if url.username is not None or url.password is not None:
        raise ValueError("Identifiants interdits")
    # Conserver la provenance fournie, sans requête réseau ni réécriture.
    return value


Name = Annotated[str, AfterValidator(normalize_name)]
MAX_LIST_NAME = 255
SourceUrl = Annotated[str, AfterValidator(check_url)]
ListType = Literal["blacklist", "whitelist"]
SourceType = Literal["local", "remote"]
STRICT = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class ListFields(BaseModel):
    model_config = STRICT

    name: Name
    list_type: ListType
    source_type: SourceType
    source_url: SourceUrl | None
    enabled: bool

    @model_validator(mode="after")
    def check_source(self) -> Self:
        if (self.source_type == "local") != (self.source_url is None):
            raise ValueError("Provenance incohérente")
        return self


class ListCreate(ListFields):
    # La limite porte sur la saisie normalisée, pas sur les données historiques.
    name: Annotated[Name, Field(max_length=MAX_LIST_NAME)]


@with_config(STRICT)
class ListChange(TypedDict, total=False):
    """Les clés absentes restent absentes. Seule source_url accepte null."""

    name: Name
    list_type: ListType
    source_type: SourceType
    source_url: SourceUrl | None
    enabled: bool


class DnsList(ListFields):
    id: Count = Field(gt=0)
    domain_count: Count
