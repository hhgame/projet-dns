import re
from typing import Self

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from ..stats.schema import Count
from .list_models import STRICT
from .schema import PAGE_SIZE, PageQuery

LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
IDNA_DOTS = re.compile(r"[.\u3002\uff0e\uff61]")
MAX_INPUT_DOMAIN = 512
MAX_INPUT_LABEL = 128


def canonical_domain(value: str) -> str:
    if len(value) > 253 or not all(LABEL.fullmatch(label) for label in value.split(".")):
        raise ValueError("Domaine invalide")
    return value


def normalize_domain(value: str) -> str:
    # Borner le travail du codec avant Punycode, en laissant une marge pour
    # les caractères combinés ou supprimés par IDNA. Les bornes DNS suivent.
    value = value.strip().rstrip(".")
    if len(value) > MAX_INPUT_DOMAIN or any(len(label) > MAX_INPUT_LABEL for label in IDNA_DOTS.split(value)):
        raise ValueError("Domaine trop long")
    try:
        ascii_name = value.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError("Domaine internationalisé invalide") from None
    return canonical_domain(ascii_name)


class DomainInput(BaseModel):
    model_config = STRICT
    domain: str

    _normalize = field_validator("domain")(normalize_domain)


class DomainQuery(PageQuery):
    q: str = ""

    @field_validator("q")
    @classmethod
    def search(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Recherche invalide")
        return value.strip().lower()


class ListDomain(BaseModel):
    model_config = STRICT
    id: Count = Field(gt=0)
    domain: str

    _canonical = field_validator("domain")(canonical_domain)


class DomainPage(BaseModel):
    model_config = STRICT
    total: Count
    items: list[ListDomain] = Field(max_length=PAGE_SIZE)

    @model_validator(mode="after")
    def check_page(self, info: ValidationInfo) -> Self:
        offset = (info.context or {}).get("offset")
        size = len(self.items)
        if size > self.total or (offset is not None and size != min(PAGE_SIZE, max(0, self.total - offset))):
            raise ValueError("Taille de page incohérente")
        if len({d.id for d in self.items}) != size or len({d.domain for d in self.items}) != size:
            raise ValueError("Doublon dans la page")
        return self
