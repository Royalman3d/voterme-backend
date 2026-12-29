
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client

from core.security.sessions import resolve_access_token
from core.settings import SETTINGS
from core.security.jwts import verify_access_token
from core.plugins._supabase import (
    get_supabase_for_user,
    get_supabase_guest,
)
from schemas.payload.auth import UserOut


_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )


# ---------------------------------------------------------
# Required bearer token
# ---------------------------------------------------------

def get_bearer_token(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    if (
        creds is None
        or creds.scheme.lower() != "bearer"
        or not creds.credentials
    ):
        raise _unauthorized()

    return creds.credentials


# ---------------------------------------------------------
# Auth context
# ---------------------------------------------------------
@dataclass(frozen=True)
class AuthContext:
    user: UserOut | None
    access_token: str | None
    client: Client
    anonymous_id: UUID | None = None

    @property
    def is_guest(self) -> bool:
        return self.user is None

def get_auth_context(request: Request) -> AuthContext:

    session_id = request.cookies.get(SETTINGS.SES_NAME)
    anonymous_id = getattr(request.state, "anonymous_id", None)

    if not session_id:
        return AuthContext(
            user=None,
            access_token=None,
            client=get_supabase_guest(),
            anonymous_id=anonymous_id,
        )

    # Refresh happens internally if necessary.
    try:
        token = resolve_access_token(session_id)
        return _authenticate(token, anonymous_id)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        # Do not silently turn a vote or other mutation into a guest action.
        # The failed request stays unauthorized; the next can use a new session.
        empty = Response()
        empty.delete_cookie(SETTINGS.SES_NAME, path="/", secure=SETTINGS.IN_PROD,
                            httponly=True, samesite="lax")
        headers = {**(exc.headers or {}), "Set-Cookie": empty.headers["set-cookie"]}
        raise HTTPException(401, "SESSION_EXPIRED", headers=headers) from exc


def get_required_auth_context(
    auth: AuthContext = Depends(get_auth_context),
) -> AuthContext:

    if auth.is_guest:
        raise _unauthorized()

    return auth

def _authenticate(
    token: str,
    anonymous_id: UUID | None,
) -> AuthContext:

    claims = verify_access_token(token)

    try:
        user_id = UUID(claims["sub"])
    except (ValueError, TypeError, KeyError):
        raise _unauthorized()

    if claims.get("role") != "authenticated":
        raise _unauthorized()

    user = UserOut(
        id=str(user_id),
        email=claims.get("email"),
    )

    return AuthContext(
        user=user,
        access_token=token,
        client=get_supabase_for_user(token),
        anonymous_id=anonymous_id,
    )
# ---------------------------------------------------------
# Required current user
# ---------------------------------------------------------

def get_current_user(
    auth: AuthContext = Depends(get_required_auth_context),
) -> UserOut:
    """
    Returns the verified user and their profile.

    Profile lookup uses the user's JWT, so the user_profile
    table must have a SELECT policy allowing users to read
    their own profile.
    """
    
    profile = (
        auth.client.table("user_profile")
        .select("*")
        .eq("id", auth.user.id) # type: ignore
        .maybe_single()
        .execute()
    )
    return UserOut(
        id=auth.user.id, # type: ignore
        email=auth.user.email, # type: ignore
        profile=profile.data if profile is not None else None, # type: ignore
    )


def get_user_client(
    auth: AuthContext = Depends(get_required_auth_context),
) -> Client:
    return auth.client
