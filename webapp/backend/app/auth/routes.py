from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import sessions
from .dependencies import BearerToken, unauthorized, unavailable
from .models import AuthError, LoginRequest, LoginResponse
from .service import LoginLimited


class LoginRoute(APIRoute):
    """Filtrer les erreurs avant que FastAPI ne renvoie les valeurs rejetées."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def safe_handler(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError:
                pass
            except StarletteHTTPException as exc:
                if exc.status_code != 400:  # JSON impossible à décoder
                    raise
            return JSONResponse(
                {"detail": "Corps de connexion invalide."}, status_code=422,
                headers={"Cache-Control": "no-store"},
            )

        return safe_handler


router = APIRouter(prefix="/auth", tags=["Authentification"])
login_router = APIRouter(route_class=LoginRoute)


@login_router.post(
    "/login",
    summary="Ouvrir une session administrateur",
    responses={
        401: {"model": AuthError, "description": "Identifiants invalides"},
        422: {"model": AuthError, "description": "Corps de connexion invalide"},
        429: {
            "model": AuthError, "description": "Trop de tentatives",
            "headers": {"Retry-After": {"schema": {"type": "integer", "minimum": 1}}},
        },
        500: {"model": AuthError, "description": "Erreur interne"},
        503: {"model": AuthError, "description": "Service indisponible"},
    },
)
def login(credentials: LoginRequest, request: Request, response: Response) -> LoginResponse:
    headers = {"Cache-Control": "no-store"}
    try:
        token = request.app.state.login_service.authenticate(request.app.state.pool, credentials)
    except LoginLimited as exc:
        headers["Retry-After"] = str(exc.retry_after)
        raise HTTPException(429, "Trop de tentatives.", headers=headers) from None
    except sessions.SessionUnavailable:
        raise unavailable() from None
    if token is None:
        raise HTTPException(401, "Identifiants invalides.", headers=headers)

    response.headers.update(headers)
    return LoginResponse(
        username=credentials.username, role="ADMIN", token_type="Bearer",
        access_token=token.get_secret_value(), expires_in=sessions.SESSION_SECONDS,
    )


router.include_router(login_router)


@router.post(
    "/logout",
    summary="Révoquer la session courante",
    status_code=204,
    response_class=Response,
    responses={
        401: {
            "model": AuthError, "description": "Session absente, invalide, expirée ou révoquée",
            "headers": {"WWW-Authenticate": {"schema": {"type": "string", "const": "Bearer"}}},
        },
        500: {"model": AuthError, "description": "Erreur interne"},
        503: {"model": AuthError, "description": "Service indisponible"},
    },
)
def logout(request: Request, token: BearerToken) -> Response:
    # L'UPDATE conditionnel vérifie déjà le compte et la session en une seule opération.
    try:
        revoked = sessions.revoke_session(request.app.state.pool, token)
    except sessions.SessionUnavailable:
        raise unavailable() from None
    if not revoked:
        raise unauthorized()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
