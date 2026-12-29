from controller.voteController import VoteController
from controller.authController import AuthController
from controller.userProfileController import UserProfileController
from controller.pollController import PollController, PrivatePollController
from core.dependencies.auth import AuthContext


def poll_from_context(ctx: AuthContext) -> PollController:
    return PollController(
        client=ctx.client,
        user_id=ctx.user.id if ctx.user else None,
    )

def get_private_poll_controller(ctx: AuthContext) -> PrivatePollController:
    return PrivatePollController(
        client=ctx.client,
        user_id=ctx.user.id if ctx.user else None,
    )

def get_profile_controller(ctx: AuthContext) -> UserProfileController:
    return UserProfileController(
        client=ctx.client,
        user_id=ctx.user.id if ctx.user else None,
    )

def get_auth_controller() -> AuthController:
    return AuthController()

def get_votes_controller(ctx: AuthContext) -> VoteController:
    return VoteController(
        client=ctx.client
    )