import hashlib
import json
import logging
import secrets
import time

from fastapi import HTTPException, Response
from redis.exceptions import RedisError
from supabase_auth.errors import AuthApiError, AuthError

from core.settings import SETTINGS
from core.plugins._supabase import get_supabase_auth
from core.security.jwts import verify_access_token
from core.plugins._redis import upstash_redis as redis


SESSION_COOKIE = SETTINGS.SES_NAME
SESSION_TTL = SETTINGS.REFRESH_MAX_AGE
REFRESH_THRESHOLD = 30
REFRESH_LOCK_TIMEOUT = 60
REFRESH_LOCK_WAIT = 5

logger = logging.getLogger(__name__)


def _session_key(session_id: str) -> str:
    digest = hashlib.sha256(session_id.encode()).hexdigest()
    return f"voterme:session:{digest}"


def _session_expired():
    return HTTPException(401, "SESSION_EXPIRED")


def _unavailable():
    return HTTPException(503, "SESSION_SERVICE_UNAVAILABLE")


def create_session(
    response: Response,
    access_token: str,
    refresh_token: str,
) -> None:

    session_id = secrets.token_urlsafe(32)
    claims = verify_access_token(access_token)

    session = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": claims["exp"],
    }

    try:
        redis.set(
            _session_key(session_id),
            json.dumps(session),
            ex=SESSION_TTL,
        )
    except RedisError as exc:
        raise _unavailable() from exc

    response.set_cookie(
        key=SESSION_COOKIE,
        value=session_id,
        httponly=True,
        secure=SETTINGS.IN_PROD,
        samesite="none",
        max_age=SESSION_TTL,
        path="/",
    )

    response.headers["Cache-Control"] = "no-store"


def _read_session(key: str) -> dict:
    raw = redis.get(key)

    if raw is None:
        raise _session_expired()

    return json.loads(raw)


def _needs_refresh(session: dict) -> bool:
    return session["expires_at"] <= (
        time.time() + REFRESH_THRESHOLD
    )


def resolve_access_token(session_id: str) -> str:

    key = _session_key(session_id)

    try:
        session = _read_session(key)

        # Fast path: no refresh necessary.
        if not _needs_refresh(session):
            return session["access_token"]

        # Coordinate concurrent requests across workers.
        with redis.lock(
            f"{key}:refresh",
            timeout=REFRESH_LOCK_TIMEOUT,
            blocking_timeout=REFRESH_LOCK_WAIT,
        ):
            # Another request may have already refreshed.
            session = _read_session(key)

            if not _needs_refresh(session):
                return session["access_token"]

            try:
                result = get_supabase_auth().auth.refresh_session(
                    session["refresh_token"]
                )

            except AuthApiError as exc:

                if getattr(exc, "code", None) in {
                    "refresh_token_not_found",
                    "refresh_token_already_used",
                    "session_not_found",
                    "session_expired",
                    "user_not_found",
                }:
                    redis.delete(key)
                    raise _session_expired() from exc

                raise _unavailable() from exc

            except AuthError as exc:
                raise _unavailable() from exc

            renewed = result.session

            if renewed is None:
                raise _unavailable()

            claims = verify_access_token(renewed.access_token)

            updated = {
                "access_token": renewed.access_token,
                "refresh_token": renewed.refresh_token,
                "expires_at": claims["exp"],
            }

            saved = redis.set(
                key,
                json.dumps(updated),
                xx=True,
                keepttl=True,
            )

            if not saved:
                raise _session_expired()

            return renewed.access_token

    except RedisError as exc:
        raise _unavailable() from exc


def destroy_session(
    response: Response,
    session_id: str | None,
) -> dict | None:
    """Invalidate locally and return former tokens for upstream revocation.

    Lock against in-flight refresh to capture the most recent tokens.
    No valid session or access token is required for idempotent logout.
    """
    previous = None

    if session_id:
        key = _session_key(session_id)
        try:
            with redis.lock(
                f"{key}:refresh",
                timeout=REFRESH_LOCK_TIMEOUT,
                blocking_timeout=REFRESH_LOCK_WAIT,
            ):
                raw = redis.getdel(key)
                if raw is not None:
                    previous = json.loads(raw)
        except RedisError as exc:
            # Clear the browser cookie even if Redis is unavailable or the lock times out,
            # so logout completes gracefully on the client.
            logger.warning("Failed to remove Redis session during logout (%s)", type(exc).__name__)

    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=SETTINGS.IN_PROD,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return previous
