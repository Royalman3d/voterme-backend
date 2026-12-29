from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from core.security.limit import limiter
from core.security.sessions import create_session, destroy_session
from controller.authController import AuthController
from core.handler.factory import get_auth_controller
from core.handler._http import clear_refresh_cookie
from utils.helpers import normalize_username
from core.settings import SETTINGS
from core.dependencies.auth import AuthContext, get_auth_context, get_current_user
from schemas.payload.auth import (
    AuthVisitResponse,
    LoginRequest,
    SessionResponse,
    SignupConfirmationResponse,
    SignupRequest,
    UsernameAvailabilityResponse,
    UserOut,
)

from schemas.payload.password_reset import ForgotPasswordRequest, ResetPasswordRequest, RecoveryRequestedResponse

AuthRouter = APIRouter(prefix="/auth", tags=["auth"])

@AuthRouter.post(
    "/sign-up",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        202: {
            "model": SignupConfirmationResponse,
            "description": "Email confirmation required",
        }
    },
)
@limiter.limit("5/minute")
def user_signup(
    request: Request,
    response: Response,
    payload: SignupRequest,
    ctrl: AuthController = Depends(get_auth_controller),
):
    tokens = ctrl.signup(
        email=payload.email,
        password=payload.password,
        username=payload.username,
        full_name=payload.full_name,
    )

    if tokens is None:
        return JSONResponse(
            content=SignupConfirmationResponse().model_dump(mode="json"),
            status_code=status.HTTP_202_ACCEPTED,
            headers={"Cache-Control": "no-store"},
        )
    
    if tokens.user is None:
        raise HTTPException(500, "AUTH_USER_MISSING")

    session = SessionResponse(user=tokens.user)
    create_session(
        response,
        tokens.access_token,
        tokens.refresh_token,
    )

    return session

@AuthRouter.post("/login", response_model=SessionResponse)
@limiter.limit("10/minute")
def user_login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    ctrl: AuthController = Depends(get_auth_controller),
):
    tokens = ctrl.login(
        payload.email,
        payload.password,
    )

    if tokens.user is None:
        raise HTTPException(500, "AUTH_USER_MISSING")

    session = SessionResponse(user=tokens.user)
    create_session(
        response,
        tokens.access_token,
        tokens.refresh_token,
    )

    return session


# No browser-facing refresh endpoint: AuthContext resolves/renews Redis sessions.


@AuthRouter.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
)
def user_logout(
    request: Request,
    response: Response,
    ctrl: AuthController = Depends(get_auth_controller),
):
    session = destroy_session(
        response,
        request.cookies.get(SETTINGS.SES_NAME),
    )

    if session is not None:
        ctrl.logout(
            session["access_token"],
            refresh_token=session.get("refresh_token"),
            expires_at=session.get("expires_at"),
        )

    clear_refresh_cookie(response)

@AuthRouter.get("/me", response_model=UserOut)
def me(
    response: Response,
    user: UserOut = Depends(get_current_user)
):
    response.headers["Cache-Control"] = "no-store"
    return user

@AuthRouter.get("", response_model=AuthVisitResponse)
def visit(response: Response, ctx: AuthContext = Depends(get_auth_context)):
    response.headers["Cache-Control"] = "no-store"
    return AuthVisitResponse(authenticated=not ctx.is_guest)


@AuthRouter.get("/check-username/{username}", response_model=UsernameAvailabilityResponse)
def check_username(
    username: str,
    ctrl: AuthController = Depends(get_auth_controller),
):
    """
    Returns 200 whether or not the username is available, with a boolean.
    Public (unauthenticated) — usernames are public anyway.
    """
    try:
        normalized = normalize_username(username)  # 400s on format errors via ValueError
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))

    available = ctrl.is_username_available(normalized)
    return UsernameAvailabilityResponse(username=normalized, available=available)

@AuthRouter.post(
    "/forgot-password",
    response_model=RecoveryRequestedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit("3/minute")
def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    response: Response,
    ctrl: AuthController = Depends(get_auth_controller),
):
    response.headers["Cache-Control"] = "no-store"
    ctrl.forgot_password(str(payload.email))
    return RecoveryRequestedResponse()


@AuthRouter.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    response: Response,
    ctrl: AuthController = Depends(get_auth_controller),
):
    ctrl.reset_password(
        email=str(payload.email),
        code=payload.code.get_secret_value(),
        password=payload.password.get_secret_value(),
    )
    clear_refresh_cookie(response)
    response.headers["Cache-Control"] = "no-store"
    return None

