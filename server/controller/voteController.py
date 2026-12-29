from supabase import Client

from core.handler.exceptions import ClientSideError, ServerSideError
from core.handler.rpc import one_row, rows
from schemas.polls import PollOptionResult
from schemas.votes import VoteCastResponse, VoteRead


class VoteController:
    def __init__(self, client: Client):
        self.client = client

    def cast_vote(
        self, poll_id: int, *, option_id: str,
        anonymous_key_hash: str | None = None,
    ) -> VoteCastResponse:
        response = self.client.rpc("cast_public_vote", {
            "p_poll_id": poll_id,
            "p_option_id": option_id,
            "p_anonymous_key_hash": anonymous_key_hash,
        }).execute()
        if response.data is None or response.data == []:
            raise ServerSideError("Vote was not created")

        row = one_row(response.data, operation="public vote")
        receipt = VoteRead.model_validate(one_row(row.get("vote", row), operation="vote receipt"))
        # Older flat-receipt RPCs require a second read. Do not retry the insert.
        results = (
            [PollOptionResult.model_validate(r) for r in rows(row["votes"], operation="vote results")]
            if "votes" in row else self.get_poll_votes(poll_id)
        )
        return VoteCastResponse(vote=receipt, votes=results)

    def get_poll_votes(self, poll_id: int) -> list[PollOptionResult]:
        response = self.client.rpc("get_poll_options_with_results", {
            "p_poll_id": poll_id,
        }).execute()
        return [
            PollOptionResult.model_validate(row)
            for row in rows(response.data, operation="poll results")
        ]

    def check_existing_vote(
        self, poll_id: int, user_id: str | None = None,
        anonymous_key_hash: str | None = None,
    ) -> list[PollOptionResult] | None:
        if user_id is None and anonymous_key_hash is None:
            raise ClientSideError("A voter identity is required")
        response = self.client.rpc("check_existing_vote_results", {
            "p_poll_id": poll_id,
            "p_user_id": user_id,
            "p_anonymous_key_hash": anonymous_key_hash,
        }).execute()
        if response.data is None or response.data == []:
            return None
        return [
            PollOptionResult.model_validate(row)
            for row in rows(response.data, operation="vote check")
        ]

    def cast_private_vote(
        self, poll_id: int, *, option_id: str, idfx: str, code: str,
    ) -> VoteRead:
        response = self.client.rpc("cast_private_vote", {
            "p_poll_id": poll_id,
            "p_option_id": option_id,
            "p_identifier": idfx.strip(),
            "p_code": code,
        }).execute()
        return VoteRead.model_validate(one_row(response.data, operation="private vote"))
