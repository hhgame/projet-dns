"""Lectures administratives protégées, sans mise en cache des données DNS."""

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

from ..auth.dependencies import require_admin, unavailable
from ..auth.models import AuthError
from .dashboard import read_dashboard
from .logs import read_logs
from .schema import AdminStats, LogsPage, LogsQuery


def invalid_parameters() -> HTTPException:
    return HTTPException(422, "Paramètres invalides.", headers={"Cache-Control": "no-store"})


class AdminRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def protected(request: Request) -> Response:
            try:
                response = await handle(request)
            except RequestValidationError:
                # La réponse standard pourrait reprendre une IP ou un domaine.
                raise invalid_parameters() from None
            except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout,
                    PoolClosed, TooManyRequests):
                raise unavailable() from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return protected


router = APIRouter(
    prefix="/admin",
    tags=["Administration"],
    dependencies=[Depends(require_admin)],
    route_class=AdminRoute,
    responses={
        401: {"model": AuthError, "description": "Session invalide",
              "headers": {"WWW-Authenticate": {"schema": {"type": "string", "const": "Bearer"}}}},
        403: {"model": AuthError, "description": "Accès refusé"},
        422: {"model": AuthError, "description": "Paramètres invalides"},
        500: {"model": AuthError, "description": "Erreur interne"},
        503: {"model": AuthError, "description": "Service indisponible"},
    },
)


@router.get("/stats", summary="Consulter le tableau de bord des dernières 24 heures")
def admin_stats(request: Request) -> AdminStats:
    if request.query_params:
        raise invalid_parameters()
    with request.app.state.pool.connection() as connection:
        return read_dashboard(connection)


@router.get("/logs", summary="Consulter une page des journaux DNS")
def admin_logs(request: Request, query: Annotated[LogsQuery, Query()]) -> LogsPage:
    # Un seul critère par nom, sans choix implicite entre valeurs concurrentes.
    if len(request.query_params.multi_items()) != len(request.query_params):
        raise invalid_parameters()
    with request.app.state.pool.connection() as connection:
        return read_logs(connection, query)
