import logging

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

from .queries import read_public_counts
from .schema import PublicStats

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/public", tags=["Statistiques publiques"])


@router.get(
    "/stats",
    summary="Consulter les statistiques globales sans identification",
    response_model_exclude_none=True,
    responses={
        500: {"description": "Erreur interne"},
        503: {"description": "Service indisponible"},
    },
)
def public_stats(request: Request, response: Response) -> PublicStats:
    response.headers["Cache-Control"] = "no-store"
    try:
        with request.app.state.pool.connection() as connection:
            counts = read_public_counts(connection)
    except (
        psycopg.OperationalError,
        psycopg.InterfaceError,
        PoolTimeout,
        PoolClosed,
        TooManyRequests,
    ):
        logger.warning("Lecture des statistiques publiques indisponible")
        raise HTTPException(
            status_code=503,
            detail="Service indisponible",
            headers={"Cache-Control": "no-store"},
        ) from None
    return PublicStats.model_validate(counts)
