"""Extraction du jeton et autorisation des futures opérations administratives."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import sessions

bearer = HTTPBearer(auto_error=False)


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Session invalide.",
        headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
    )


def unavailable() -> HTTPException:
    return HTTPException(503, "Service indisponible", headers={"Cache-Control": "no-store"})


async def get_bearer_token(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None or len(request.headers.getlist("authorization")) != 1:
        raise unauthorized()
    return credentials.credentials


BearerToken = Annotated[str, Depends(get_bearer_token)]


def get_current_admin(request: Request, token: BearerToken) -> sessions.AdminIdentity:
    try:
        identity = sessions.verify_session(request.app.state.pool, token)
    except sessions.SessionUnavailable:
        raise unavailable() from None
    if identity is None:
        raise unauthorized()
    return identity


async def require_admin(
    identity: Annotated[sessions.AdminIdentity, Depends(get_current_admin)],
) -> sessions.AdminIdentity:
    if identity.role != "ADMIN":
        raise HTTPException(403, "Accès refusé.", headers={"Cache-Control": "no-store"})
    return identity
