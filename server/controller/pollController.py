
from datetime import datetime
from typing import Any

from supabase import Client, PostgrestAPIError

from utils.helpers import generate_invite_code
from utils.constants import ALLOWED_ORDER_COLUMNS, PUBLIC_STATUSES
from core.handler.exceptions import ClientSideError, NotFound, ServerSideError
from core.handler.rpc import one_row, rows as rpc_rows, poll_id_from_rpc, rpc_error
from schemas.polls import CreatePrivatePollExtension, PollCreate, PollRead, PollResults, PollStatus, PollUpdate, PrivatePollExtension, PollCreateResponse, PrivateBallotRead, CreatePrivatePollExtensionResponse
from .voteController import VoteController


class PollController:
    def __init__(self, client: Client, user_id: str | None):
        """
        client:
            Request-scoped Supabase client.
            Authenticated requests must use the user's verified JWT.
            Guest requests must use the anon/publishable key.

        user_id:
            Authenticated user's verified UUID, or None for guests.
        """
        self.client = client
        self.user_id = user_id
        self.__votes_ctrl = VoteController(client)

    @property
    def is_guest(self) -> bool:
        return self.user_id is None

    # ---------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------

    @staticmethod
    def _status_value(status: PollStatus | str) -> str:
        return status.value if isinstance(status, PollStatus) else status

    def _allowed_poll_ids(self) -> list[int]:
        # Private invitations are identifier/code based, not Supabase user IDs.
        # Non-owners must unlock with credentials through the private endpoint.
        return []

    def _apply_visibility(self, query):
        if self.is_guest:
            return query.eq("private", False).in_("status", PUBLIC_STATUSES)
        return query.or_(
            f"creator_id.eq.{self.user_id},"
            "and(private.eq.false,status.in.(open,closed))"
        )
    
    def _get_owned_poll(self, poll_id: int) -> dict:
        res = (
            self.client.table("poll")
            .select("*")
            .eq("id", poll_id)
            .eq("creator_id", self.user_id)
            .maybe_single()
            .execute()
        )

        if not res or not res.data:
            raise NotFound("Poll not found or not owned by you")

        return res.data # type: ignore

    @staticmethod
    def _validate_schedule(
        opens_at: datetime | None,
        closes_at: datetime | None,
    ) -> None:
        if opens_at is not None and closes_at is not None:
            if closes_at <= opens_at:
                raise ClientSideError("closes_at must be after opens_at")

    # ---------------------------------------------------------
    # List polls
    # ---------------------------------------------------------


    def list_polls(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[PollResults]:

        if limit < 1 or limit > 100:
            raise ClientSideError("limit must be between 1 and 100")

        if offset < 0:
            raise ClientSideError("offset cannot be negative")

        res = self.client.rpc(
            "list_polls_with_results",
            {
                "p_limit": limit,
                "p_offset": offset,
            },
        ).execute()

        polls = rpc_rows([] if res.data is None else res.data, operation="poll listing")

        return [
            PollResults.model_validate(poll)
            for poll in polls
        ]


    # ---------------------------------------------------------
    # Get one poll
    # ---------------------------------------------------------

    
    def get_poll(self, poll_id: int) -> PollResults:
        res = self.client.rpc(
            "get_poll_with_results",
            {"p_poll_id": poll_id},
        ).execute()

        if not res.data:
            raise NotFound(
                message="Poll not found or you do not have access"
            )

        return PollResults.model_validate(one_row(res.data, operation="poll detail"))

    # ---------------------------------------------------------
    # Create poll
    # ---------------------------------------------------------

    def create_poll(self, payload: PollCreate) -> PollResults | None:
        if self.is_guest:
            raise ClientSideError("Authentication required", 401)

        poll_data = payload.model_dump(
            mode="json",
            exclude={"options", "extension"},
            exclude_none=True,
        )

        options_data = [
            {"label": option.label}
            for option in payload.options
        ]

        try:
            # Create poll and options atomically
            creation = self.client.rpc(
                "create_public_poll",
                {
                    "p_poll": poll_data,
                    "p_options": options_data,
                }
            ).execute()

            if not creation.data:
                raise ServerSideError(
                    "Public poll creation returned no ID"
                )

            poll_id = poll_id_from_rpc(creation.data)

            # Reuse your existing retrieval RPC
            result = self.client.rpc(
                "get_poll_with_results",
                {
                    "p_poll_id": poll_id
                }
            ).execute()

            if not result.data:
                raise ServerSideError(
                    "Poll was created but could not be retrieved"
                )

            return PollResults.model_validate(one_row(result.data, operation="created poll"))

        except (ClientSideError, ServerSideError):
            raise

        except PostgrestAPIError as e:
            rpc_error(e, operation="Poll creation")
    # ---------------------------------------------------------
    # Update poll metadata
    # ---------------------------------------------------------

    
    def update_poll(
        self,
        poll_id: int,
        payload: PollUpdate,
    ) -> PollRead:

        if self.is_guest:
            raise ClientSideError("Authentication required", 401)

        updates = payload.model_dump(
            mode="json",
            exclude_unset=True
        )

        if not updates:
            raise ClientSideError("No fields to update")

        try:
            res = self.client.rpc(
                "update_poll",
                {
                    "p_poll_id": poll_id,
                    "p_updates": updates,
                },
            ).execute()

        except PostgrestAPIError as e:
            rpc_error(e, operation="Poll update")

        if not res.data:
            raise ClientSideError("Poll update failed")

        # The update RPC returns metadata only; fetch actual related options.
        return self.get_poll(poll_id)

    
    # ---------------------------------------------------------
    # Delete poll
    # ---------------------------------------------------------

    def delete_poll(self, poll_id: int) -> None:
        if self.is_guest:
            raise ClientSideError("Authentication required", 401)

        res = (
            self.client.table("poll")
            .delete()
            .eq("id", poll_id)
            .eq("creator_id", self.user_id)
            .execute()
        )

        if not res.data:
            raise NotFound(message="Poll not found or not owned by you")

        # poll_options should be deleted automatically
        # through ON DELETE CASCADE.

    # ---------------------------------------------------------
    # Polls by creator
    # ---------------------------------------------------------

    def get_polls_by_creator_id(
        self,
        creator_id: str,
        limit: int = 20,
        offset: int = 0,
        status: PollStatus | None = None,
    ) -> list[PollResults]:

        viewing_own = (
            self.user_id is not None
            and self.user_id == creator_id
        )

        res = self.client.rpc(
            "get_polls_by_creator_id",
            {
                "p_creator_id": creator_id,
                "p_limit": limit,
                "p_offset": offset,
                "p_status": (
                    self._status_value(status)
                    if status is not None
                    else None
                ),
                "p_allowed_ids": (
                    []
                    if viewing_own
                    else list(self._allowed_poll_ids() or [])
                ),
            },
        ).execute()

        return [
            PollResults.model_validate(poll)
            for poll in rpc_rows([] if res.data is None else res.data, operation="creator polls")
        ]
    
    # ---------------------------------------------------------
    # Generic filter
    # ---------------------------------------------------------

    def get_polls_by_filter(
        self,
        *,
        creator_id: str | None = None,
        status: PollStatus | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        search: str | None = None,
        is_private: bool | None = None,
        anonymous: bool | None = None,
        opens_before: datetime | None = None,
        opens_after: datetime | None = None,
        limit: int = 20,
        offset: int = 0,
        order_by: str = "created_at",
        order_desc: bool = True,
    ) -> list[PollResults]:

        if limit < 1 or limit > 100:
            raise ClientSideError("limit must be between 1 and 100")

        if offset < 0:
            raise ClientSideError("offset cannot be negative")

        if order_by not in ALLOWED_ORDER_COLUMNS:
            raise ClientSideError("Invalid order_by column")

        query = self._apply_visibility(
            self.client.table("poll").select("*")
        )

        if creator_id is not None:
            query = query.eq("creator_id", creator_id)

        if status is not None:
            query = query.eq(
                "status",
                self._status_value(status),
            )

        if category is not None:
            query = query.eq("category", category)

        if tags:
            # ALL supplied tags must exist on the poll.
            query = query.contains("tags", tags)

        if search:
            # Escape PostgREST filter delimiters in user input.
            safe_search = (
                search
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            query = query.ilike("title", f"%{safe_search}%")

        if is_private is not None:
            query = query.eq("private", is_private)

        if anonymous is not None:
            query = query.eq("anonymous", anonymous)

        if opens_after is not None:
            query = query.gte(
                "opens_at",
                opens_after.isoformat(),
            )

        if opens_before is not None:
            query = query.lte(
                "opens_at",
                opens_before.isoformat(),
            )

        res = (
            query
            .order(order_by, desc=order_desc)
            .range(offset, offset + limit - 1)
            .execute()
        )

        selected = rpc_rows(res.data, operation="poll filter")
        ids = [row["id"] for row in selected]
        if not ids:
            return []
        try:
            batch = self.client.rpc("get_polls_with_results_batch", {
                "p_poll_ids": ids,
            }).execute()
        except PostgrestAPIError as e:
            if e.code not in {"PGRST202", "42883"}:
                rpc_error(e, operation="Poll results")
            # Compatibility before the optional SQL migration is installed.
            return [self.get_poll(poll_id) for poll_id in ids]
        validated = [
            PollResults.model_validate(row)
            for row in rpc_rows(batch.data, operation="batched poll results")
        ]
        indexed = {row.id: row for row in validated}
        if set(indexed) != set(ids) or len(validated) != len(ids):
            # A deleted/changed-access poll can disappear between reads.
            # Do not return fake zero totals or unrelated polls.
            raise ClientSideError("Poll list changed; please retry", 409)
        return [indexed[poll_id] for poll_id in ids]

class PrivatePollController:

    def __init__(self, client: Client, user_id: str | None):
        """
        client:
            Request-scoped Supabase client.
            Authenticated requests must use the user's verified JWT.
            Guest requests must use the anon/publishable key.

        user_id:
            Authenticated user's verified UUID, or None for guests.
        """
        self.client = client
        self.user_id = user_id

    @property
    def is_guest(self) -> bool:
        return self.user_id is None

    def _require_auth(self):
        if self.is_guest:
            raise ClientSideError(
                message="Authentication required",
                status_code=401
            )
    
    def create_poll(self, payload: PollCreate) -> PollCreateResponse:
        self._require_auth()
        poll_data = payload.model_dump(
            mode="json", exclude={"options", "extension"}, exclude_none=True
        )
        options_data = [{"label": option.label} for option in payload.options]
        invitations, generated_codes = self._prepare_invitations(payload.extension or [])
        try:
            creation = self.client.rpc("create_private_poll", {
                "p_poll": poll_data,
                "p_options": options_data,
                "p_extension": invitations,
            }).execute()
            poll_id = poll_id_from_rpc(creation.data)
            result = self.client.rpc("get_poll_with_results", {
                "p_poll_id": poll_id,
            }).execute()
        except PostgrestAPIError as e:
            rpc_error(e, operation="Private poll creation")
        poll = PollRead.model_validate(one_row(result.data, operation="created private poll"))
        return PollCreateResponse(**poll.model_dump(), generated_codes=generated_codes)

    @staticmethod
    def _prepare_invitations(payload: list[CreatePrivatePollExtension]):
        invitations, generated = [], {}
        seen = set()
        for item in payload:
            identifier = item.identifier.strip()
            key = identifier.casefold()
            if not identifier or key in seen:
                raise ClientSideError("Invalid or duplicate invitation identifier", 422)
            seen.add(key)
            code = item.code if item.code is not None else generate_invite_code()
            if item.code is None:
                generated[identifier] = code
            invitations.append({"identifier": identifier, "code": code})
        return invitations, generated

    def update_poll(
        self,
        poll_id: str,
        payload: PollUpdate
    ) -> PollRead:
        self._require_auth()

        # TODO: Verify poll ownership
        # TODO: Update poll
        raise NotImplementedError

    def delete_poll(self, poll_id: str) -> bool:
        self._require_auth()

        # TODO: Verify poll ownership
        # TODO: Delete poll
        raise NotImplementedError

    def get_my_polls(self) -> list[PollRead]:
        self._require_auth()

        # TODO: Fetch polls belonging to current user
        raise NotImplementedError

    def get_poll(self, poll_id: int, identifier: str, code: str) -> PrivateBallotRead:
        if not identifier.strip() or not code.strip():
            raise ClientSideError("Identifier and access code are required", 422)
        try:
            result = self.client.rpc("get_private_poll", {
                "p_poll_id": poll_id,
                "p_identifier": identifier.strip(),
                "p_code": code,
            }).execute()
        except PostgrestAPIError as e:
            rpc_error(e, operation="Private poll access")
        if result.data is None or result.data == []:
            raise ClientSideError("Invalid poll credentials", 403)
        return PrivateBallotRead.model_validate(one_row(result.data, operation="private ballot"))

    def _require_owner(self, poll_id: int) -> None:
        self._require_auth()
        result = (
            self.client.table("poll").select("id")
            .eq("id", poll_id).eq("creator_id", self.user_id)
            .eq("private", True).maybe_single().execute()
        )
        if not result or not result.data:
            raise NotFound(message="Private poll not found or not owned by you")

    def get_poll_eligible_voters(self, poll_id: int) -> list[PrivatePollExtension]:
        self._require_owner(poll_id)
        result = (
            self.client.table("poll_allowed_users")
            .select("identifier, added_at, voted, status, voted_at")
            .eq("poll_id", poll_id).order("added_at", desc=False).execute()
        )
        return [
            PrivatePollExtension.model_validate(row)
            for row in rpc_rows(result.data, operation="private registrar")
        ]

    def add_poll_eligible_voters(
        self, poll_id: int, payload: list[CreatePrivatePollExtension]
    ) -> CreatePrivatePollExtensionResponse:
        self._require_auth()
        if not payload:
            raise ClientSideError("At least one invitation is required", 422)
        invitations, generated = self._prepare_invitations(payload)
        try:
            result = self.client.rpc("add_poll_eligible_voters", {
                "p_poll_id": poll_id,
                "p_extensions": invitations,
            }).execute()
        except PostgrestAPIError as e:
            rpc_error(e, operation="Invitation registration")
        voters = [
            PrivatePollExtension.model_validate(row)
            for row in rpc_rows(result.data, operation="invitation registration")
        ]
        if len(voters) != len(invitations) or {v.identifier for v in voters} != {i["identifier"] for i in invitations}:
            raise ServerSideError("Invitation registration returned incomplete data")
        return CreatePrivatePollExtensionResponse(voters=voters, generated_codes=generated)

    def add_poll_eligible_voter(
        self, poll_id: int, payload: CreatePrivatePollExtension
    ) -> CreatePrivatePollExtensionResponse:
        return self.add_poll_eligible_voters(poll_id, [payload])

    def delete_poll_eligible_voters(self, poll_id: int, identifiers: list[str]) -> None:
        self._require_auth()
        cleaned = list(dict.fromkeys(identifier.strip() for identifier in identifiers if identifier.strip()))
        if not cleaned:
            raise ClientSideError("At least one valid identifier is required", 422)
        try:
            self.client.rpc("delete_poll_eligible_voters", {
                "p_poll_id": poll_id,
                "p_identifiers": cleaned,
            }).execute()
        except PostgrestAPIError as e:
            rpc_error(e, operation="Invitation deletion")
