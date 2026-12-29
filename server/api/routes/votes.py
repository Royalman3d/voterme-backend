import re

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status
from supabase import PostgrestAPIError

from core.dependencies.auth import AuthContext, get_auth_context
from core.handler.factory import get_votes_controller
from core.security.limit import limiter
from schemas.polls import PollOptionResult
from schemas.votes import VoteCastResponse, VoteCreate
from utils.crypter import hash_anonymous_token
from utils.constants import VOTE_ERRORS


VoteRouter = APIRouter(prefix="/polls", tags=["votes"])


def _translate_vote_error(exc: Exception) -> None:
    # Controllers may wrap PostgrestAPIError with 'raise ... from exc'.
    source: BaseException | None = exc
    visited: set[int] = set()
    while source is not None and id(source) not in visited:
        visited.add(id(source))
        if isinstance(source, PostgrestAPIError):
            code = source.code
            http_status, fallback = VOTE_ERRORS.get(code or "", (500, "DATABASE_OPERATION_FAILED"))
            message = source.message or ""
            # Expose only deliberate RPC error codes, not raw database details.
            detail = (
                message
                if http_status < 500 and re.fullmatch(r"[A-Z][A-Z0-9_]{1,80}", message)
                else fallback
            )
            raise HTTPException(http_status, detail) from exc
        source = source.__cause__ or source.__context__


def _anonymous_hash(ctx: AuthContext) -> str | None:
    return hash_anonymous_token(ctx.anonymous_id) if ctx.anonymous_id else None


@VoteRouter.get("/{poll_id}/vote", response_model=list[PollOptionResult])
def get_poll_votes(
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    try:
        return get_votes_controller(ctx).get_poll_votes(poll_id)
    except Exception as exc:
        _translate_vote_error(exc)
        raise

@VoteRouter.post(
    "/{poll_id}/vote",
    response_model=VoteCastResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/minute")
def cast_vote(
    request: Request,
    payload: VoteCreate,
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    controller = get_votes_controller(ctx)
    option_id = str(payload.option_id)

    try:
        if payload.idfx is not None and payload.code is not None:
            vote = controller.cast_private_vote(
                poll_id=poll_id,
                option_id=option_id,
                idfx=payload.idfx,
                code=payload.code,
            )
            return VoteCastResponse(vote=vote)

        return controller.cast_vote(
            poll_id=poll_id,
            option_id=option_id,
            anonymous_key_hash=_anonymous_hash(ctx),
        )

    except Exception as exc:
        _translate_vote_error(exc)
        raise


@VoteRouter.get("/{poll_id}/check", response_model=list[PollOptionResult] | None)
def check_voted(
    response: Response,
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    user_id = ctx.user.id if ctx.user else None
    anonymous_key_hash = _anonymous_hash(ctx)

    if user_id is None and anonymous_key_hash is None:
        return None

    try:
        result = get_votes_controller(ctx).check_existing_vote(
            poll_id=poll_id,
            user_id=user_id,
            anonymous_key_hash=anonymous_key_hash,
        )
        return result
    except Exception as exc:
        _translate_vote_error(exc)
        raise
