import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import health
from .activity.proxy import trusted_activity_source
from .activity import routes as activity
from .admin import routes as admin
from .auth import routes as auth
from .auth.service import LoginService
from .config import load_settings
from .database import create_pool
from .stats import routes as stats

logger = logging.getLogger("uvicorn.error")


def create_app() -> FastAPI:
    settings = load_settings()
    development = settings.app_env == "development"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.login_service = LoginService()
        app.state.activity_sources = (
            settings.activity_direct_ips
            if settings.activity_mode in {"direct", "proxy"}
            else frozenset()
        )
        app.state.activity_mode = settings.activity_mode
        pool = create_pool(settings)
        app.state.pool = pool
        try:
            # Les connexions sont ouvertes à la demande.
            pool.open(wait=False)
            yield
        finally:
            pool.close()

    app = FastAPI(
        title="Vigie DNS",
        lifespan=lifespan,
        docs_url="/api/docs" if development else None,
        openapi_url="/api/openapi.json" if development else None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
    )

    @app.middleware("http")
    async def handle_errors(request: Request, call_next):
        if settings.activity_mode == "proxy" and request.url.path == "/api/me/activity":
            source = trusted_activity_source(
                request,
                settings.activity_proxy_ips,
                settings.activity_direct_ips,
            )
            if source is not None:
                request.scope["trusted_activity_source"] = source
        try:
            return await call_next(request)
        except Exception:
            # Éviter la remontée des diagnostics internes dans les traces ASGI.
            logger.error("Erreur interne pendant le traitement HTTP")
            return JSONResponse(
                status_code=500,
                content={"detail": "Erreur interne"},
                headers={"Cache-Control": "no-store"},
            )

    app.include_router(health.router, prefix="/api")
    app.include_router(stats.router, prefix="/api")
    app.include_router(activity.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    return app
