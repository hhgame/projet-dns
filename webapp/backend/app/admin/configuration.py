"""Règles et erreurs communes aux écritures de configuration DNS."""

from psycopg import Connection
from pydantic import Field


def patch_schema(schema: dict) -> None:
    # Pour un TypedDict, la taille minimale concerne les propriétés de l'objet.
    schema["minProperties"] = schema.pop("minLength", 1)


NON_EMPTY_PATCH = Field(min_length=1, json_schema_extra=patch_schema)


def reserve_target(db: Connection, target: str) -> None:
    """Sérialiser POST et PATCH pour une même destination normalisée."""
    # Verrou libéré au COMMIT ou au ROLLBACK. Une collision ne ferait que
    # sérialiser deux écritures distinctes. L'index unique reste l'arbitre final.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (target,))


class ResourceNotFound(Exception):
    pass


class Conflict(Exception):
    pass


class InvalidChange(Exception):
    pass
