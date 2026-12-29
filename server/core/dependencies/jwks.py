from functools import lru_cache

import jwt

from core.settings import SETTINGS

@lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    if not SETTINGS.SB_URL:
        raise RuntimeError("SUPABASE_URL must be set")
    jwks_url = f"{SETTINGS.SB_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
    # PyJWKClient caches the JWKS and refetches when it sees a new `kid`
    return jwt.PyJWKClient(jwks_url)


def decode_supabase_jwt(token: str) -> dict:
    """
    Verify a Supabase-issued JWT against the project's JWKS.
    Supports ES256 (current Supabase default) and RS256 (legacy/other projects).
    Raises jwt.ExpiredSignatureError / jwt.InvalidTokenError on failure.
    """
    signing_key = _jwks_client().get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["ES256", "RS256"],
        audience="authenticated",
        options={"require": ["exp", "sub"]},
    )