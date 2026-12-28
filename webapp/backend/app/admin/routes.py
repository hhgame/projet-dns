"""Opérations administratives protégées, sans mise en cache des données DNS."""

from contextlib import contextmanager
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests
from pydantic import BeforeValidator
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..auth.dependencies import require_admin, unavailable
from ..auth.models import AuthError
from . import domains, lists, preview
from .dashboard import read_dashboard
from .domain_models import DomainInput, DomainPage, DomainQuery
from .list_models import DnsList, ListChange, ListCreate, ListType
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
            except StarletteHTTPException as exc:
                if exc.status_code == 400:  # Corps JSON impossible à décoder
                    raise invalid_parameters() from None
                raise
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


def decimal_id(value: str) -> int:
    if not value.isascii() or not value.isdecimal():
        raise ValueError("Identifiant décimal attendu")
    return int(value)


ListId = Annotated[int, BeforeValidator(decimal_id), Path(alias="id", gt=0, le=2**53 - 1)]
DomainId = Annotated[int, BeforeValidator(decimal_id), Path(gt=0, le=2**53 - 1)]
CONFLICT = {409: {"model": AuthError, "description": "Conflit de configuration"}}
LIST_MISSING = {404: {"model": AuthError, "description": "Liste introuvable"}}
LIST_ERRORS = {**CONFLICT, **LIST_MISSING}


@contextmanager
def list_transaction(request: Request):
    headers = {"Cache-Control": "no-store"}
    try:
        with request.app.state.pool.connection() as connection, connection.transaction():
            yield connection
    except lists.ListNotFound:
        raise HTTPException(404, "Liste introuvable.", headers=headers) from None
    except domains.DomainNotFound:
        raise HTTPException(404, "Domaine introuvable.", headers=headers) from None
    except lists.InvalidChange:
        raise invalid_parameters() from None
    except (lists.ListConflict, psycopg.errors.UniqueViolation, psycopg.errors.ForeignKeyViolation,
            psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected):
        raise HTTPException(409, "Conflit de configuration.", headers=headers) from None


@router.get("/lists", summary="Consulter les listes et leurs nombres de domaines")
def get_lists(request: Request) -> list[DnsList]:
    if request.query_params:
        raise invalid_parameters()
    with request.app.state.pool.connection() as connection:
        return lists.read_lists(connection)


@router.post("/lists", status_code=201, summary="Créer une liste vide", responses=CONFLICT)
def post_list(request: Request, fields: ListCreate) -> DnsList:
    if request.query_params:
        raise invalid_parameters()
    with list_transaction(request) as connection:
        return lists.create_list(connection, fields)


@router.patch("/lists/{id}", summary="Modifier une liste", responses=LIST_ERRORS)
def patch_list(request: Request, list_id: ListId, change: ListChange) -> DnsList:
    if request.query_params or not change:
        raise invalid_parameters()
    with list_transaction(request) as connection:
        return lists.update_list(connection, list_id, change)


@router.delete("/lists/{id}", status_code=204, response_class=Response,
               summary="Supprimer une liste", responses=LIST_ERRORS)
def remove_list(request: Request, list_id: ListId) -> Response:
    if request.query_params:
        raise invalid_parameters()
    with list_transaction(request) as connection:
        lists.delete_list(connection, list_id)
    return Response(status_code=204)


@router.get("/lists/{id}/domains", summary="Consulter les domaines d’une liste", responses=LIST_MISSING)
def get_domains(request: Request, list_id: ListId, query: Annotated[DomainQuery, Query()]) -> DomainPage:
    if len(request.query_params.multi_items()) != len(request.query_params):
        raise invalid_parameters()
    with list_transaction(request) as connection:
        return domains.read_domains(connection, list_id, query)


@router.post("/lists/{id}/domains", status_code=201, summary="Ajouter un domaine", responses=LIST_ERRORS)
def post_domain(request: Request, list_id: ListId, item: DomainInput) -> DnsList:
    if request.query_params:
        raise invalid_parameters()
    with list_transaction(request) as connection:
        return domains.add_domain(connection, list_id, item.domain)


@router.delete(
    "/lists/{id}/domains/{domain_id}", summary="Retirer un domaine",
    responses={**CONFLICT, 404: {"model": AuthError, "description": "Liste ou domaine introuvable"}},
)
def delete_domain(request: Request, list_id: ListId, domain_id: DomainId) -> DnsList:
    if request.query_params:
        raise invalid_parameters()
    with list_transaction(request) as connection:
        return domains.remove_domain(connection, list_id, domain_id)


def _preview(request: Request, list_id: int, content: bytes, list_type: ListType) -> preview.ImportPreview:
    with list_transaction(request) as connection:
        groups = preview.compatible_groups(connection, list_id, list_type)
    # La connexion est rendue au pool avant l'analyse IDNA et le tri.
    return preview.build_preview(content, groups)


@router.post(
    "/lists/{id}/import/preview", summary="Prévisualiser un fichier de domaines sans écriture",
    responses={**LIST_ERRORS, 413: {"model": AuthError, "description": "Envoi trop volumineux"}},
    openapi_extra={"requestBody": {
        "required": True,
        "content": {"multipart/form-data": {"schema": {
            "type": "object", "additionalProperties": False, "required": ["file", "list_type"],
            "properties": {
                "file": {"type": "string", "format": "binary", "description": "UTF-8, 1 Mio maximum"},
                "list_type": {"type": "string", "enum": ["blacklist", "whitelist"]},
            },
        }}},
    }},
)
async def preview_import(request: Request, list_id: ListId) -> preview.ImportPreview:
    if request.query_params:
        raise invalid_parameters()
    if not preview.slots.acquire(blocking=False):
        raise unavailable()
    try:
        content, list_type = await preview.receive_upload(request)
        return await run_in_threadpool(_preview, request, list_id, content, list_type)
    finally:
        preview.slots.release()
