from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query, Response, status

from api.routes.privatePoll import PrivatePollRouter
from core.handler._http import auth_required
from core.handler.factory import get_private_poll_controller, poll_from_context
from core.dependencies.auth import AuthContext, get_auth_context
from schemas.polls import PollCreate, PollRead, PollResults, PollStatus, PollUpdate, PollCreateResponse

PollRouter = APIRouter(prefix="/polls", tags=["polls"])
PollRouter.include_router(PrivatePollRouter)
# ---------------------------------------------------------------- list all
@PollRouter.get("", response_model=list[PollResults])
def list_polls(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    return poll_from_context(ctx).list_polls(limit=limit, offset=offset)


# ---------------------------------------------------------------- create
@PollRouter.post("", response_model=PollCreateResponse, status_code=status.HTTP_201_CREATED)
def create_poll(
    payload: PollCreate,
    response: Response,
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    if payload.private:
        return get_private_poll_controller(ctx).create_poll(payload)
    return poll_from_context(ctx).create_poll(payload)

# ---------------------------------------------------------------- default public poll
@PollRouter.get("/default", response_model=PollResults)
def default_poll(
    ctx: AuthContext = Depends(get_auth_context),
):
    return poll_from_context(ctx).get_poll(40)

# ---------------------------------------------------------------- my polls
@PollRouter.get("/me", response_model=list[PollResults])
def my_polls(
    response: Response,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status_filter: PollStatus | None = Query(None, alias="status"),
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    user_id = auth_required(ctx)
    return poll_from_context(ctx).get_polls_by_creator_id(
        creator_id=user_id,
        limit=limit,
        offset=offset,
        status=status_filter,
    )

# ---------------------------------------------------------------- by creator
@PollRouter.get("/creator/{creator_id}", response_model=list[PollResults])
def polls_by_creator(
    creator_id: str,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status_filter: PollStatus | None = Query(None, alias="status"),
    ctx: AuthContext = Depends(get_auth_context),
):
    return poll_from_context(ctx).get_polls_by_creator_id(
        creator_id=creator_id,
        limit=limit,
        offset=offset,
        status=status_filter,
    )

# ---------------------------------------------------------------- filter
@PollRouter.get("/filter", response_model=list[PollResults])
def filter_polls(
    creator_id: str | None = Query(None),
    status_filter: PollStatus | None = Query(None, alias="status"),
    category: str | None = Query(None, max_length=100),
    tags: list[str] | None = Query(None, description="Repeat for AND-matching"),
    q: str | None = Query(None, max_length=100, description="Title search"),
    is_private: bool | None = Query(None),
    anonymous: bool | None = Query(None),
    opens_after: datetime | None = Query(None),
    opens_before: datetime | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    order_by: str = Query(
        "created_at",
        pattern="^(created_at|opens_at|closes_at|title)$",
    ),
    order_desc: bool = Query(True),
    ctx: AuthContext = Depends(get_auth_context),
):
    return poll_from_context(ctx).get_polls_by_filter(
        creator_id=creator_id,
        status=status_filter,
        category=category,
        tags=tags,
        search=q,
        is_private=is_private,
        anonymous=anonymous,
        opens_before=opens_before,
        opens_after=opens_after,
        limit=limit,
        offset=offset,
        order_by=order_by,
        order_desc=order_desc,
    )

# ---------------------------------------------------------------- get one
@PollRouter.get("/{poll_id}", response_model=PollResults)
def get_poll(
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    return poll_from_context(ctx).get_poll(poll_id)


# ---------------------------------------------------------------- update
@PollRouter.patch("/{poll_id}", response_model=PollRead)
def update_poll(
    payload: PollUpdate,
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    return poll_from_context(ctx).update_poll(poll_id, payload)


# ---------------------------------------------------------------- delete
@PollRouter.delete("/{poll_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_poll(
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    poll_from_context(ctx).delete_poll(poll_id)