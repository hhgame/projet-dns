"""Sessions opaques des administrateurs, sans dépendance au transport HTTP."""

import hashlib
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import psycopg
from psycopg_pool import ConnectionPool, PoolClosed, PoolTimeout, TooManyRequests
from pydantic import SecretStr

from . import queries

SESSION_SECONDS = 900
# 32 octets en base64url sans remplissage.
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True, slots=True)
class AdminIdentity:
    admin_id: int
    username: str = field(repr=False)
    role: Literal["ADMIN"] = field(default="ADMIN", init=False)


class SessionStoreError(Exception):
    """Échec SQL sans exposition du diagnostic PostgreSQL."""


class SessionUnavailable(SessionStoreError):
    """Connexion indisponible ou délai dépassé."""


def _execute[T](pool: ConnectionPool, query: Callable[..., T], *params: object) -> T:
    """Une transaction par opération, y compris pour fixer la référence temporelle."""
    try:
        with pool.connection() as connection:
            if connection.info.user != "dns_backend":
                raise SessionStoreError("Rôle SQL invalide pour les sessions")
            result = query(connection, *params)
        return result
    except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout, PoolClosed, TooManyRequests):
        error = SessionUnavailable("Service de sessions indisponible")
    except psycopg.Error:
        error = SessionStoreError("Échec du traitement de la session")
    # Hors du bloc except pour ne pas chaîner un diagnostic contenant des paramètres.
    raise error


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def find_login_account(pool: ConnectionPool, username: str) -> queries.LoginAccount | None:
    return _execute(pool, queries.find_login_account, username)


def create_session(pool: ConnectionPool, account: queries.LoginAccount) -> SecretStr | None:
    """Créer une session si le compte vérifié est toujours actif et inchangé."""
    token = secrets.token_urlsafe(32)
    inserted = _execute(pool, queries.insert_session, account, _digest(token), SESSION_SECONDS)
    # Le contexte du pool a validé la transaction. SecretStr masque le jeton à l'affichage.
    return SecretStr(token) if inserted else None


def verify_session(pool: ConnectionPool, token: str) -> AdminIdentity | None:
    if not _TOKEN.fullmatch(token):
        return None
    row = _execute(pool, queries.find_session_admin, _digest(token))
    return AdminIdentity(*row) if row is not None else None


def revoke_session(pool: ConnectionPool, token: str) -> bool:
    if not _TOKEN.fullmatch(token):
        return False
    return _execute(pool, queries.mark_session_revoked, _digest(token))
