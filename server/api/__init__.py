from .routes.votes import VoteRouter
from .routes.auth import AuthRouter
from .routes.polls import PollRouter
from .routes.utilities import UtilityRouter
from .routes.user import UserRouter

from fastapi import APIRouter

APIRoute = APIRouter(prefix="/v1", tags=["v1"])

APIRoute.include_router(AuthRouter)
APIRoute.include_router(UserRouter)
APIRoute.include_router(PollRouter)
APIRoute.include_router(UtilityRouter)
APIRoute.include_router(VoteRouter)