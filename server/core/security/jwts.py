import jwt

from fastapi import HTTPException
from jwt import PyJWKClient
from jwt.exceptions import (
    InvalidTokenError,
    PyJWKClientError,
    PyJWKClientConnectionError,
)

from core.settings import SETTINGS


ISSUER = f"{SETTINGS.SB_URL.rstrip('/')}/auth/v1"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"

jwks_client = PyJWKClient(
    JWKS_URL,
    cache_jwk_set=True,
    lifespan=600,
    timeout=5,
)


def verify_access_token(token: str) -> dict:
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256"],
            audience="authenticated",
            issuer=ISSUER,
            options={
                "require": ["exp", "sub", "iss", "aud"],
            },
        )

    except PyJWKClientConnectionError:
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        )

    except (InvalidTokenError, PyJWKClientError):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )