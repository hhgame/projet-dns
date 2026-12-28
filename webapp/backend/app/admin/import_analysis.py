"""Analyse du contenu original, indépendante de HTTP et de PostgreSQL."""

import ipaddress
from dataclasses import dataclass
from io import StringIO
from typing import Literal

from pydantic import BaseModel, Field

from .domain_models import normalize_domain
from .list_models import STRICT

MAX_ERRORS = 20


class ImportIssue(BaseModel):
    model_config = STRICT
    line: int | None = Field(gt=0)
    code: Literal["invalid_domain", "invalid_encoding"]


@dataclass(slots=True, repr=False)
class Analysis:
    domains: list[str]
    duplicate_count: int
    error_count: int
    errors: list[ImportIssue]


def analyze_domains(content: bytes) -> Analysis:
    try:
        # Décoder avant l'analyse pour ne jamais accepter un préfixe lisible.
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return Analysis([], 0, 1, [ImportIssue(line=None, code="invalid_encoding")])

    domains: set[str] = set()
    errors: list[ImportIssue] = []
    duplicates = error_count = 0
    for number, line in enumerate(StringIO(text, newline=None), 1):
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        try:
            ipaddress.ip_address(fields[0])
        except ValueError:
            pass
        else:
            del fields[0]
        for field in fields:
            try:
                domain = normalize_domain(field)
            except ValueError:
                error_count += 1
                if len(errors) < MAX_ERRORS:
                    errors.append(ImportIssue(line=number, code="invalid_domain"))
                continue
            if domain in domains:
                duplicates += 1
            else:
                domains.add(domain)
    return Analysis(sorted(domains), duplicates, error_count, errors)
