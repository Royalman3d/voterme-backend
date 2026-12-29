from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Request, Response, status
from pydantic import StringConstraints

from core.security.limit import limiter
from core.dependencies.auth import AuthContext, get_auth_context
from core.handler.factory import get_private_poll_controller
from schemas.polls import CreatePrivatePollExtension, CreatePrivatePollExtensionResponse, PrivatePollAccess, PrivatePollAccessResponse, PrivatePollExtension

PrivatePollRouter = APIRouter(prefix="/private", tags=["private-polls"])

VoterIdentifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]

# ------------------------------------------------------------ private eligble voters
@PrivatePollRouter.get("/{poll_id}/registrar", response_model=list[PrivatePollExtension])
def get_poll_eligible_voters(
    response: Response,
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context)
):
    response.headers["Cache-Control"] = "no-store"
    controller = get_private_poll_controller(ctx)
    return controller.get_poll_eligible_voters(poll_id)

@PrivatePollRouter.delete("/{poll_id}/registrar", status_code=status.HTTP_204_NO_CONTENT)
def delete_poll_eligible_voters(
    poll_id: int = Path(..., gt=0),
    identifiers: list[VoterIdentifier] = Body(min_length=1, max_length=500),
    ctx: AuthContext = Depends(get_auth_context),
):
    controller = get_private_poll_controller(ctx)

    controller.delete_poll_eligible_voters(
        poll_id,
        identifiers,
    )

@PrivatePollRouter.post("/{poll_id}/register", response_model=CreatePrivatePollExtensionResponse)
def add_poll_eligible_voters(
    response: Response,
    poll_id: int = Path(..., gt=0),
    payload: list[CreatePrivatePollExtension] = Body(min_length=1, max_length=500),
    ctx: AuthContext = Depends(get_auth_context)
):
    response.headers["Cache-Control"] = "no-store"
    controller = get_private_poll_controller(ctx)
    return controller.add_poll_eligible_voters(poll_id, payload)


@PrivatePollRouter.post("/{poll_id}/eligible-voter", response_model=CreatePrivatePollExtensionResponse)
def add_poll_eligible_voter(
    response: Response,
    payload: CreatePrivatePollExtension,
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context)
):
    response.headers["Cache-Control"] = "no-store"
    controller = get_private_poll_controller(ctx)
    return controller.add_poll_eligible_voter(poll_id, payload)

@PrivatePollRouter.post("/{poll_id}/access", response_model=PrivatePollAccessResponse)
@limiter.limit("2/minute")
def access_private_poll(
    request: Request,
    response: Response,
    payload: PrivatePollAccess,
    poll_id: int = Path(..., gt=0),
    ctx: AuthContext = Depends(get_auth_context),
):
    response.headers["Cache-Control"] = "no-store"
    controller = get_private_poll_controller(ctx)
    poll = controller.get_poll(
        poll_id=poll_id,
        identifier=payload.identifier.strip(),
        code=payload.code,
    )

    return {
        "message": "Private poll accessed successfully",
        "poll": poll,
    }
