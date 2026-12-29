from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status

from core.dependencies.auth import AuthContext, get_auth_context
from core.handler.factory import get_profile_controller
from core.security.limit import limiter
from schemas.user_profile import UserProfileCreate, UserProfileRead, UserProfileUpdate

UserRouter = APIRouter(prefix="/users", tags=["users"])

@UserRouter.get("/me", response_model=UserProfileRead)
def get_my_profile(response: Response, ctx: AuthContext = Depends(get_auth_context)):
    response.headers["Cache-Control"] = "no-store"
    return get_profile_controller(ctx).get_me()

@UserRouter.patch("/me", response_model=UserProfileRead)
def update_my_profile(
    response: Response,
    payload: UserProfileUpdate,
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    return get_profile_controller(ctx).update_me(payload)

@UserRouter.post("/me", response_model=UserProfileRead, status_code=status.HTTP_201_CREATED)
def create_my_profile(
    response: Response,
    payload: UserProfileCreate,
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    return get_profile_controller(ctx).create_me(payload)

@UserRouter.post("/me/set-avatar", status_code=status.HTTP_202_ACCEPTED, response_model=UserProfileRead)
@limiter.limit("10/minute")
async def upload_avatar(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_profile_controller(ctx).upload_avatar(file)

@UserRouter.get("/by-username/{username}", response_model=UserProfileRead)
def get_profile_by_username(username: str, ctx: AuthContext = Depends(get_auth_context)):
    return get_profile_controller(ctx).get_by_username(username)
