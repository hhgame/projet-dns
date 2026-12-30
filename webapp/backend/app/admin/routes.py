"""Opérations administratives protégées, sans mise en cache des données DNS."""

import json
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
from . import clients, domains, exceptions, groups, imports, lists, preview, uploads
from .configuration import Conflict, InvalidChange, ResourceNotFound
from .dashboard import read_dashboard
from .domain_models import DomainInput, DomainPage, DomainQuery
from .import_analysis import analyze_domains
from .list_models import DnsList, ListChange, ListCreate
from .logs import read_logs
from .schema import AdminStats, LogsPage, LogsQuery, PositiveCount


def invalid_parameters() -> HTTPException:
    return HTTPException(422, "Paramètres invalides.", headers={"Cache-Control": "no-store"})


MAX_CONFIGURATION_JSON = 64 * 1024


def unique_fields(pairs: list[tuple]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Propriété répétée")
    return fields


class ConfigurationRequest(Request):
    """Conserver les modèles FastAPI en contrôlant la lecture avant Pydantic."""

    async def stream(self):
        size = 0
        async for chunk in super().stream():
            size += len(chunk)
            if size > MAX_CONFIGURATION_JSON:
                raise invalid_parameters()
            yield chunk

    async def json(self):
        try:
            return json.loads(await self.body(), object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            raise invalid_parameters() from None


class AdminRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def protected(request: Request) -> Response:
            try:
                # Seuls les corps JSON sont déclarés dans ce routeur. Les deux
                # imports multipart lisent directement leur propre flux borné.
                if self.body_field is not None:
                    request = ConfigurationRequest(request.scope, request.receive)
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


ItemId = Annotated[PositiveCount, BeforeValidator(decimal_id), Path(alias="id")]
PathId = Annotated[PositiveCount, BeforeValidator(decimal_id), Path()]
CONFLICT = {409: {"model": AuthError, "description": "Conflit de configuration"}}
LIST_MISSING = {404: {"model": AuthError, "description": "Liste introuvable"}}
LIST_ERRORS = {**CONFLICT, **LIST_MISSING}


@contextmanager
def configuration_transaction(request: Request):
    headers = {"Cache-Control": "no-store"}
    try:
        with request.app.state.pool.connection() as connection, connection.transaction():
            yield connection
    except lists.ListNotFound:
        raise HTTPException(404, "Liste introuvable.", headers=headers) from None
    except domains.DomainNotFound:
        raise HTTPException(404, "Domaine introuvable.", headers=headers) from None
    except ResourceNotFound:
        raise HTTPException(404, "Ressource introuvable.", headers=headers) from None
    except InvalidChange:
        raise invalid_parameters() from None
    except (Conflict, psycopg.errors.UniqueViolation, psycopg.errors.ForeignKeyViolation,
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
    with configuration_transaction(request) as connection:
        return lists.create_list(connection, fields)


@router.patch("/lists/{id}", summary="Modifier une liste", responses=LIST_ERRORS)
def patch_list(request: Request, list_id: ItemId, change: ListChange) -> DnsList:
    if request.query_params or not change:
        raise invalid_parameters()
    with configuration_transaction(request) as connection:
        return lists.update_list(connection, list_id, change)


@router.delete("/lists/{id}", status_code=204, response_class=Response,
               summary="Supprimer une liste", responses=LIST_ERRORS)
def remove_list(request: Request, list_id: ItemId) -> Response:
    if request.query_params:
        raise invalid_parameters()
    with configuration_transaction(request) as connection:
        lists.delete_list(connection, list_id)
    return Response(status_code=204)


@router.get("/lists/{id}/domains", summary="Consulter les domaines d’une liste", responses=LIST_MISSING)
def get_domains(request: Request, list_id: ItemId, query: Annotated[DomainQuery, Query()]) -> DomainPage:
    if len(request.query_params.multi_items()) != len(request.query_params):
        raise invalid_parameters()
    with configuration_transaction(request) as connection:
        return domains.read_domains(connection, list_id, query)


@router.post("/lists/{id}/domains", status_code=201, summary="Ajouter un domaine", responses=LIST_ERRORS)
def post_domain(request: Request, list_id: ItemId, item: DomainInput) -> DnsList:
    if request.query_params:
        raise invalid_parameters()
    with configuration_transaction(request) as connection:
        return domains.add_domain(connection, list_id, item.domain)


@router.delete(
    "/lists/{id}/domains/{domain_id}", summary="Retirer un domaine",
    responses={**CONFLICT, 404: {"model": AuthError, "description": "Liste ou domaine introuvable"}},
)
def delete_domain(request: Request, list_id: ItemId, domain_id: PathId) -> DnsList:
    if request.query_params:
        raise invalid_parameters()
    with configuration_transaction(request) as connection:
        return domains.remove_domain(connection, list_id, domain_id)


def _preview(request: Request, list_id: int, upload: uploads.Upload) -> preview.ImportPreview:
    with configuration_transaction(request) as connection:
        groups = preview.compatible_groups(connection, list_id, upload.list_type)
    # La connexion est rendue au pool avant l'analyse IDNA et le tri.
    return preview.build_preview(upload.content, groups)


def _replace(request: Request, list_id: int, upload: uploads.Upload) -> DnsList:
    result = analyze_domains(upload.content)
    if upload.group_id is None or result.error_count or not result.domains:
        raise invalid_parameters()
    with configuration_transaction(request) as connection:
        updated = imports.replace_domains(
            connection, list_id, upload.list_type, upload.group_id, upload.filename, result.domains,
        )
    return updated


IMPORT_ERRORS = {
    **LIST_MISSING,
    409: {"model": AuthError, "description": "Type différent ou groupe absent ou incompatible à la confirmation"},
    413: {"model": AuthError, "description": "Envoi trop volumineux"},
    422: {"model": AuthError, "description": "Formulaire ou nom invalide, ou contenu refusé à la confirmation"},
}


def multipart_schema(*, confirm: bool) -> dict:
    properties = {
        "file": {
            "type": "string", "format": "binary",
            "description": (
                "UTF-8, 1 Mio maximum. Nom final sans chemin ni espaces ASCII externes, "
                "non vide, distinct de . et .., sans deux-points ni caractère non imprimable."
            ),
        },
        "list_type": {"type": "string", "enum": ["blacklist", "whitelist"]},
    }
    if confirm:
        properties["group_id"] = {
            "type": "string", "pattern": "^(?!0+$)[0-9]{1,16}$", "minLength": 1, "maxLength": 16,
            "description": "1 à 16 chiffres ASCII, valeur de 1 à 9007199254740991 inclus, zéros initiaux admis.",
        }
        properties["confirm_replace"] = {"type": "string", "const": "true"}
    schema = {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}
    return {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": schema}}}}


async def import_slot(request: Request):
    if request.query_params:
        raise invalid_parameters()
    if not uploads.slots.acquire(blocking=False):
        raise unavailable()
    try:
        yield
    finally:
        uploads.slots.release()


@router.post(
    "/lists/{id}/import/preview", summary="Prévisualiser un fichier de domaines sans écriture",
    responses=IMPORT_ERRORS, openapi_extra=multipart_schema(confirm=False), dependencies=[Depends(import_slot)],
)
async def preview_import(request: Request, list_id: ItemId) -> preview.ImportPreview:
    upload = await uploads.receive_upload(request)
    return await run_in_threadpool(_preview, request, list_id, upload)


@router.post(
    "/lists/{id}/import", summary="Confirmer le remplacement des domaines d’une liste",
    responses=IMPORT_ERRORS, openapi_extra=multipart_schema(confirm=True), dependencies=[Depends(import_slot)],
)
async def confirm_import(request: Request, list_id: ItemId) -> DnsList:
    upload = await uploads.receive_upload(request, confirm=True)
    return await run_in_threadpool(_replace, request, list_id, upload)


async def check_configuration_request(request: Request) -> None:
    if request.query_params:
        raise invalid_parameters()
    if request.method in {"GET", "PUT", "DELETE"}:
        async for chunk in request.stream():
            if chunk:
                raise invalid_parameters()


# Le routeur parent vérifie la session et le rôle avant cette dépendance.
configuration = APIRouter(route_class=AdminRoute, dependencies=[Depends(check_configuration_request)])
MISSING = {404: {"model": AuthError, "description": "Ressource introuvable"}}
CONFIG_ERRORS = {**MISSING, **CONFLICT}


@configuration.get("/exceptions", summary="Lister les exceptions de blacklist")
def get_exceptions(request: Request) -> list[exceptions.DnsException]:
    with request.app.state.pool.connection() as db:
        return exceptions.read_all(db)


@configuration.post("/exceptions", status_code=201, summary="Créer une exception", responses=CONFIG_ERRORS)
def post_exception(request: Request, fields: exceptions.ExceptionCreate) -> exceptions.DnsException:
    with configuration_transaction(request) as db:
        return exceptions.create(db, fields)


@configuration.patch("/exceptions/{id}", summary="Modifier une exception", responses=CONFIG_ERRORS)
def patch_exception(request: Request, key: ItemId, change: exceptions.Change) -> exceptions.DnsException:
    with configuration_transaction(request) as db:
        return exceptions.update(db, key, change)


@configuration.delete("/exceptions/{id}", status_code=204, response_class=Response,
                      summary="Supprimer une exception", responses=MISSING)
def delete_exception(request: Request, key: ItemId) -> Response:
    with configuration_transaction(request) as db:
        exceptions.delete(db, key)
    return Response(status_code=204)


@configuration.get("/groups", summary="Lister les groupes")
def get_groups(request: Request) -> list[groups.DnsGroup]:
    with request.app.state.pool.connection() as db:
        return groups.read_all(db)


@configuration.post("/groups", status_code=201, summary="Créer un groupe sans association", responses=CONFLICT)
def post_group(request: Request, fields: groups.GroupCreate) -> groups.DnsGroup:
    with configuration_transaction(request) as db:
        return groups.create(db, fields)


@configuration.patch("/groups/{id}", summary="Modifier ou promouvoir un groupe", responses=CONFIG_ERRORS)
def patch_group(request: Request, key: ItemId, change: groups.Change) -> groups.DnsGroup:
    with configuration_transaction(request) as db:
        return groups.update(db, key, change)


@configuration.delete("/groups/{id}", status_code=204, response_class=Response,
                      summary="Supprimer un groupe inutilisé", responses=CONFIG_ERRORS)
def delete_group(request: Request, key: ItemId) -> Response:
    with configuration_transaction(request) as db:
        groups.delete(db, key)
    return Response(status_code=204)


@configuration.get("/groups/{group_id}/lists", summary="Lister les listes associées", responses=MISSING)
def get_group_lists(request: Request, group_id: PathId) -> list[DnsList]:
    with configuration_transaction(request) as db:
        return groups.linked_lists(db, group_id)


@configuration.put("/groups/{group_id}/lists/{list_id}", status_code=204, response_class=Response,
                   summary="Associer une liste", responses=CONFIG_ERRORS)
def link_list(request: Request, group_id: PathId, list_id: PathId) -> Response:
    with configuration_transaction(request) as db:
        groups.set_link(db, group_id, list_id, linked=True)
    return Response(status_code=204)


@configuration.delete("/groups/{group_id}/lists/{list_id}", status_code=204, response_class=Response,
                      summary="Retirer une association", responses=CONFIG_ERRORS)
def unlink_list(request: Request, group_id: PathId, list_id: PathId) -> Response:
    with configuration_transaction(request) as db:
        groups.set_link(db, group_id, list_id, linked=False)
    return Response(status_code=204)


@configuration.get("/clients", summary="Lister les clients IP")
def get_clients(request: Request) -> list[clients.DnsClient]:
    with request.app.state.pool.connection() as db:
        return clients.read_all(db)


@configuration.post("/clients", status_code=201, summary="Affecter une adresse IP", responses=CONFIG_ERRORS)
def post_client(request: Request, fields: clients.ClientCreate) -> clients.DnsClient:
    with configuration_transaction(request) as db:
        return clients.create(db, fields)


@configuration.patch("/clients/{id}", summary="Modifier une fiche client", responses=CONFIG_ERRORS)
def patch_client(request: Request, key: ItemId, change: clients.Change) -> clients.DnsClient:
    with configuration_transaction(request) as db:
        return clients.update(db, key, change)


@configuration.delete("/clients/{id}", status_code=204, response_class=Response,
                      summary="Retirer une fiche client", responses=MISSING)
def delete_client(request: Request, key: ItemId) -> Response:
    with configuration_transaction(request) as db:
        clients.delete(db, key)
    return Response(status_code=204)


router.include_router(configuration)
