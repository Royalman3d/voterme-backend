import logging
import time

from supabase import AuthApiError, AuthInvalidCredentialsError, PostgrestAPIError, create_client
from supabase.lib.client_options import ClientOptions, SyncClientOptions

from schemas.user_profile import UserProfileRead
from core.handler.exceptions import ClientSideError, ServerSideError
from schemas.payload.auth import TokenResponse, UserOut

logger = logging.getLogger(__name__)


class AuthController:
    def __init__(self):
        from core.plugins._supabase import (
            get_supabase_admin,
            get_supabase_auth
        )

        self.client = get_supabase_auth()
        self.admin = get_supabase_admin()

    def _fetch_profile(self, user_id: str) -> UserProfileRead | None:
        try:
            res = (
                self.admin.table("user_profile")
                .select("*")
                .eq("id", user_id)
                .maybe_single()
                .execute()
            )
            if not res or not res.data:
                return None

            return UserProfileRead.model_validate(res.data)

        except PostgrestAPIError as e:
            logger.warning("Profile database operation failed (code=%s)", e.code)
            raise ServerSideError(
                message="Unable to retrieve user profile",
                status_code=500
            )

        except Exception as e:
            logger.warning("Profile processing failed (%s)", type(e).__name__)
            raise ServerSideError(
                message="Unable to process user profile",
                status_code=500
            )
    
    # -------------------------------------------------------------- login
    def login(self, email: str, password: str) -> TokenResponse:
        """
        Sign in with email + password.

        Raises:
        ClientSideError(401) — bad email/password (generic message, no enumeration)
        ClientSideError(403) — email not confirmed yet
        ClientSideError(429) — rate-limited by Supabase
        ServerSideError()    — network/backend failure
        """
        try:
            res = self.client.auth.sign_in_with_password(
                {"email": email, "password": password}
            )
        except AuthInvalidCredentialsError:
            # Wrong email OR wrong password. Never leak which.
            raise ClientSideError(
                message="Invalid email or password", status_code=401
            )

        except AuthApiError as e:
            # AuthApiError is a grab-bag. Classify by message.
            raw = str(e)
            lowered = raw.lower()

            if "email not confirmed" in lowered:
                raise ClientSideError(
                    message="Please confirm your email before signing in",
                    status_code=403,
                )
            if "too many requests" in lowered or "rate limit" in lowered:
                raise ClientSideError(
                    message="Too many attempts. Please wait a moment and try again.",
                    status_code=429,
                )
            if "invalid login credentials" in lowered:
                # Supabase sometimes raises this instead of AuthInvalidCredentialsError
                raise ClientSideError(
                    message="Invalid email or password", status_code=401
                )
            raise ServerSideError()

        if not res.session or not res.user:
            raise ServerSideError()
        profile = self._fetch_profile(res.user.id)
        return self._to_token_response(res, profile=profile)
    # -------------------------------------------------------------- signup

    def signup(
        self,
        email: str,
        password: str,
        username: str,
        full_name: str | None = None,
    ) -> TokenResponse | None:

        try:
            res = self.client.auth.sign_up({
                "email": email,
                "password": password,
                "options": {
                    "data": {
                        "username": username,
                        "full_name": full_name or username,
                    }
                }
            })

        except AuthApiError as e:
            raise ClientSideError(
                message="Account registration failed",
                status_code=409,
            ) from e

        if not res.user:
            raise ServerSideError(
                message="Failed to create user",
                status_code=500,
            )

        # PostgreSQL trigger creates the user profile.

        if res.session is None:
            return None

        return self._to_token_response(res, profile=self._fetch_profile(res.user.id))

    # -------------------------------------------------------------- password recovery
    def _recovery_client(self):
        # Never install a recovery session on a shared or service-role client.
        # Copy the configured publishable/anon credentials, not its session.
        return create_client(
            str(self.client.supabase_url),
            self.client.supabase_key,
            options=SyncClientOptions(
                auto_refresh_token=False,
                persist_session=False,
            ),
        )

    def forgot_password(self, email: str) -> None:
        auth = self._recovery_client().auth

        try:
            auth.reset_password_for_email(email)
        except AuthApiError as exc:
            # Same outward response for nonexistent accounts and rejected sends.
            # Do not log email addresses, OTPs, passwords or raw provider errors.
            logger.warning(
                "Password recovery email not sent (code=%s, status=%s)",
                getattr(exc, "code", None),
                getattr(exc, "status", None),
            )
        except Exception as exc:
            logger.warning("Password recovery email request failed (%s)", type(exc).__name__)

    def reset_password(self, email: str, code: str, password: str) -> None:
        auth = self._recovery_client().auth

        # Verification consumes the recovery OTP and creates an isolated session.
        try:
            result = auth.verify_otp({
                "email": email,
                "token": code,
                "type": "recovery",
            })
        except (AuthApiError, AuthInvalidCredentialsError) as exc:
            provider_status = getattr(exc, "status", None)
            if provider_status == 429:
                raise ClientSideError(
                    message="Too many attempts. Please wait and try again.",
                    status_code=429,
                ) from None
            if isinstance(provider_status, int) and provider_status >= 500:
                raise ServerSideError() from None
            raise ClientSideError(
                message="Invalid or expired recovery code.",
                status_code=400,
            ) from None
        except Exception:
            raise ServerSideError() from None

        if not result.session or not result.user:
            raise ClientSideError(
                message="Invalid or expired recovery code.",
                status_code=400,
            )

        # The password was validated by Pydantic before consuming the code.
        # Supabase still applies its configured password-strength policy.
        try:
            updated = auth.update_user({"password": password})
        except (AuthApiError, AuthInvalidCredentialsError) as exc:
            provider_status = getattr(exc, "status", None)
            if isinstance(provider_status, int) and provider_status >= 500:
                raise ServerSideError() from None
            raise ClientSideError(
                message="Password was not accepted. Request a new code and choose a different password.",
                status_code=400,
            ) from None
        except Exception:
            raise ServerSideError() from None

        if not updated.user:
            raise ServerSideError()

        # By default, global sign-out revokes refresh tokens for all sessions.
        # A failure to revoke must not misreport a committed password update.
        try:
            auth.sign_out()
        except Exception as exc:
            logger.warning("Password updated but session revocation failed (%s)", type(exc).__name__)

    # -------------------------------------------------------------- refresh
    def refresh(self, refresh_token: str) -> TokenResponse:
        try:
            res = self.client.auth.refresh_session(refresh_token)
        except AuthApiError as e:
            raise ClientSideError(message="Invalid or expired refresh token", status_code=404)
        except Exception as e:
            raise ServerSideError()

        if not res.session or not res.user:
            raise ServerSideError()

        return self._to_token_response(res)

    # -------------------------------------------------------------- logout
    def logout(
        self,
        access_token: str,
        *,
        refresh_token: str | None = None,
        expires_at: float | None = None,
    ) -> bool:
        """Best-effort revocation of this device's Supabase session.

        The caller must first invalidate the application's Redis session.
        An upstream failure is logged without exposing tokens.
        """
        try:
            # Supabase logout requires an unexpired access token. If it is
            # expired (or about to expire), use the detached refresh token.
            if (
                refresh_token
                and expires_at is not None
                and expires_at <= time.time() + 10
            ):
                result = self.client.auth.refresh_session(refresh_token)
                if not result.session:
                    logger.warning("Upstream logout: no renewed session")
                    return False
                access_token = result.session.access_token

            # Use the privileged client; local scope preserves other devices.
            self.admin.auth.admin.sign_out(access_token, scope="local")
            return True

        except Exception as exc:
            # Local logout is already complete; upstream revocation may fail.
            logger.warning(
                "Supabase session revocation failed (%s)",
                type(exc).__name__,
            )
            return False

    def is_username_available(self, username: str) -> bool:
        try:
            res = (
                self.client.table("user_profile")
                .select("id")
                .eq("username", username)
                .limit(1)
                .execute()
            )
            return not res.data
        except PostgrestAPIError as exc:
            raise ServerSideError("Username lookup unavailable", 503) from exc

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _to_token_response(res, profile: UserProfileRead | None = None) -> TokenResponse:
        return TokenResponse(
            access_token=res.session.access_token,
            refresh_token=res.session.refresh_token,
            expires_in=res.session.expires_in,
            user=UserOut(
                id=res.user.id,
                email=res.user.email,
                profile=profile
            )
        )
