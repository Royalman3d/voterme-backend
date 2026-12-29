import logging

from fastapi import UploadFile
from fastapi.concurrency import run_in_threadpool
from supabase import Client, PostgrestAPIError

from core.plugins._cloudinary import upload_owned_image, delete_owned_image
from core.handler.exceptions import ClientSideError, NotFound, ServerSideError
from core.handler.rpc import rpc_error, one_row
from schemas.user_profile import UserProfileCreate, UserProfileRead, UserProfileUpdate
from utils.constants import ALLOWED_TYPES, MAX_IMAGE_BYTES
from utils.helpers import detect_image_type, normalize_username

logger = logging.getLogger(__name__)


class UserProfileController:
    def __init__(self, client: Client, user_id: str | None):
        self.client = client
        self.user_id = user_id

    @property
    def is_guest(self) -> bool:
        return self.user_id is None

    def _require_user(self) -> str:
        if self.user_id is None:
            raise ClientSideError("Authentication required", 401)
        return self.user_id

    def get_me(self) -> UserProfileRead:
        user_id = self._require_user()
        result = (
            self.client.table("user_profile").select("*")
            .eq("id", user_id).maybe_single().execute()
        )
        if not result or not result.data:
            raise NotFound(message="Profile not found")
        return UserProfileRead.model_validate(result.data)

    def get_by_username(self, username: str) -> UserProfileRead:
        try:
            username = normalize_username(username)
        except ValueError as exc:
            raise ClientSideError("Invalid username", 422) from exc
        result = (
            self.client.table("user_profile").select("*")
            .eq("username", username).maybe_single().execute()
        )
        if not result or not result.data:
            raise NotFound(message="Profile not found")
        return UserProfileRead.model_validate(result.data)

    def update_me(
        self,
        payload: UserProfileUpdate,
        *,
        _allow_avatar: bool = False,
    ) -> UserProfileRead:
        user_id = self._require_user()
        updates = payload.model_dump(mode="json", exclude_unset=True)
        updates.pop("role", None)
        if not _allow_avatar and (
            "avatar_url" in updates or "avatar_public_id" in updates
        ):
            raise ClientSideError(
                "Use POST /users/me/set-avatar to update your avatar",
                422,
            )
        if not updates:
            raise ClientSideError("No fields to update", 422)
        try:
            result = self.client.table("user_profile").update(updates).eq("id", user_id).execute()
        except PostgrestAPIError as exc:
            if exc.code == "23505":
                raise ClientSideError("Username already taken", 409) from exc
            rpc_error(exc, operation="Profile update")
        if not result.data:
            raise NotFound(message="Profile not found")
        return UserProfileRead.model_validate(one_row(result.data, operation="profile update"))

    def create_me(self, payload: UserProfileCreate) -> UserProfileRead:
        user_id = self._require_user()
        row = payload.model_dump(mode="json")
        row.pop("role", None)
        row["id"] = user_id
        try:
            result = self.client.table("user_profile").insert(row).execute()
        except PostgrestAPIError as exc:
            if exc.code == "23505":
                raise ClientSideError("Profile or username already exists", 409) from exc
            rpc_error(exc, operation="Profile creation")
        return UserProfileRead.model_validate(one_row(result.data, operation="profile creation"))

    async def upload_avatar(self, file: UploadFile) -> UserProfileRead:
        # Per-request local variables only; never clean up another user's upload.
        user_id = self._require_user()
        try:
            if file.content_type not in ALLOWED_TYPES:
                raise ClientSideError("Unsupported image format", 400)
            contents = await file.read(MAX_IMAGE_BYTES + 1)
            if not contents:
                raise ClientSideError("Uploaded file is empty", 400)
            if len(contents) > MAX_IMAGE_BYTES:
                raise ClientSideError("Image must be smaller than 5MB", 413)
            if detect_image_type(contents) != file.content_type:
                raise ClientSideError("Invalid or mismatched image format", 400)
            # Verify profile before uploading and capture previous avatar for post-commit cleanup.
            existing = await run_in_threadpool(self.get_me)
            previous_public_id = existing.avatar_public_id
            try:
                uploaded = await run_in_threadpool(upload_owned_image, contents, owner_id=user_id)
            except Exception as exc:
                logger.warning("Avatar upload failed (%s)", type(exc).__name__)
                raise ServerSideError("Image upload failed", 502) from exc
            try:
                payload = UserProfileUpdate(
                    avatar_url=uploaded["url"], avatar_public_id=uploaded["public_id"]
                )
            except Exception:
                # The profile write has not started, so cleanup is safe.
                try:
                    await run_in_threadpool(delete_owned_image, uploaded["public_id"], owner_id=user_id)
                except Exception as exc:
                    logger.warning("Avatar cleanup failed (%s)", type(exc).__name__)
                raise
            # A response/network failure after an update can mean it committed;
            # do not delete a possibly live avatar in that ambiguous case.
            updated = await run_in_threadpool(self.update_me, payload, _allow_avatar=True)
            if previous_public_id and previous_public_id != uploaded["public_id"]:
                try:
                    await run_in_threadpool(
                        delete_owned_image, previous_public_id, owner_id=user_id
                    )
                except Exception as exc:
                    logger.warning(
                        "Previous avatar cleanup failed (%s)", type(exc).__name__
                    )
            return updated
        finally:
            await file.close()
