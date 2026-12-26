import logging

import psycopg
from fastapi import APIRouter, HTTPException, Request, status
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/health", tags=["Santé"])


@router.get("/live", summary="Vérifier le processus HTTP")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Vérifier la communication avec PostgreSQL",
    responses={503: {"description": "Service indisponible"}},
)
def ready(request: Request) -> dict[str, str]:
    try:
        with request.app.state.pool.connection() as connection:
            connection.execute("SELECT 1").fetchone()
    except (psycopg.Error, PoolTimeout, PoolClosed, TooManyRequests):
        logger.warning("Vérification PostgreSQL indisponible")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service indisponible",
        ) from None
    return {"status": "ready"}
