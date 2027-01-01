from asyncio import timeout
from ipaddress import IPv4Address, IPv6Address, ip_address

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests
from starlette.requests import ClientDisconnect

from ..auth.models import AuthError
from .queries import read_activity
from .schema import PersonalActivity

router = APIRouter(prefix="/me", tags=["Activité personnelle"])
NO_STORE = {"Cache-Control": "no-store"}
EMPTY_BODY_TIMEOUT = 1


def forbidden() -> HTTPException:
    return HTTPException(403, "Activité personnelle indisponible.", headers=NO_STORE)


async def require_empty_request(request: Request) -> None:
    headers = request.headers
    if (request.scope.get("query_string") or "transfer-encoding" in headers
            or headers.getlist("content-length") not in ([], ["0"])):
        raise HTTPException(422, "Paramètres invalides.", headers=NO_STORE)

    # Même sans corps annoncé, vérifier la fin du flux ASGI avant l'emprunt SQL.
    try:
        async with timeout(EMPTY_BODY_TIMEOUT):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(422, "Paramètres invalides.", headers=NO_STORE)
    except (ClientDisconnect, TimeoutError):
        raise HTTPException(422, "Paramètres invalides.", headers=NO_STORE) from None


async def direct_source(request: Request) -> IPv4Address | IPv6Address:
    allowed = request.app.state.activity_sources
    if not allowed:
        raise forbidden()

    if request.app.state.activity_mode == "proxy":
        source = request.scope.get("trusted_activity_source")
        if not isinstance(source, (IPv4Address, IPv6Address)):
            raise forbidden()
    else:
        peer = request.client
        if peer is None or not peer.port:
            raise forbidden()
        if any(name in {"forwarded", "x-real-ip", "via"} or name.startswith("x-forwarded-")
               for name in request.headers):
            raise forbidden()
        if not isinstance(peer.host, str) or "%" in peer.host:
            raise forbidden()
        try:
            source = ip_address(peer.host)
        except ValueError:
            raise forbidden() from None

    if source not in allowed:
        raise forbidden() from None
    # L'adresse mappée reste distincte en INET. Contrôler aussi l'IPv4
    # qu'elle représente pour ne pas admettre une boucle locale déguisée.
    host = source.ipv4_mapped if isinstance(source, IPv6Address) and source.ipv4_mapped else source
    if (host.is_loopback or host.is_unspecified or host.is_link_local
            or host.is_multicast or host.is_reserved):
        raise forbidden()
    await require_empty_request(request)
    return source


@router.get(
    "/activity",
    summary="Consulter l’activité DNS de la source réseau autorisée",
    description=(
        "Accès fermé par défaut, sans session, paramètre ni corps. Groupe actuel, "
        "compteurs sur les 24 dernières heures et au plus 100 requêtes récentes en UTC. "
        "Sans trafic, le profil est renvoyé avec une liste vide et sans taux."
    ),
    response_model_exclude_none=True,
    responses={
        403: {"model": AuthError, "description": "Source non isolée ou accès désactivé"},
        422: {"model": AuthError, "description": "Paramètres, corps ou réception incomplète"},
        500: {"model": AuthError, "description": "Erreur interne"},
        503: {"model": AuthError, "description": "Service indisponible"},
    },
)
def personal_activity(
    request: Request, response: Response, source: IPv4Address | IPv6Address = Depends(direct_source),
) -> PersonalActivity:
    response.headers.update(NO_STORE)
    try:
        with request.app.state.pool.connection() as connection:
            return read_activity(connection, source)
    except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout, PoolClosed, TooManyRequests):
        raise HTTPException(503, "Service indisponible", headers=NO_STORE) from None
