import secrets

from fastapi import HTTPException, Request, Response, status

from core.dependencies.auth import AuthContext
from core.settings import SETTINGS


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SETTINGS.REF_NAME,
        value=token,
        httponly=True,
        secure=SETTINGS.IN_PROD,
        samesite="lax" if SETTINGS.IN_PROD else "strict",
        max_age=SETTINGS.REFRESH_MAX_AGE,
        path="/"
    )

def sign_anonymous_token(response: Response, value: str | None):
    if not value:
        value = secrets.token_hex(16)
    response.set_cookie(
        key=SETTINGS.ANONYMOUS_TK_NAME,
        value=value,
        httponly=True,
        secure=SETTINGS.IN_PROD,
        samesite="lax" if SETTINGS.IN_PROD else "strict",
        max_age=SETTINGS.COMMON_MAX_AGE,
        path="/"
    )

def auth_required(ctx: AuthContext) -> str:
    if ctx.user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return ctx.user.id

def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SETTINGS.REF_NAME,
        path="/",
        httponly=True,
        secure=SETTINGS.IN_PROD,
        samesite="lax" if SETTINGS.IN_PROD else "strict",
    )
