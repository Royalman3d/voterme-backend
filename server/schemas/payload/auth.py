
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator

from schemas.user_profile import UserProfileRead
from utils.helpers import normalize_username, strip_full_name

class SignupRequest(BaseModel):
    """
    Signup body. Username is REQUIRED — clients choose their own handle,
    we check availability. `full_name` defaults to username if omitted.
    `avatar_url` is rare at signup but allowed.
    """
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str | None = Field(default=None, min_length=1, max_length=200)

    _v_username = field_validator("username")(normalize_username)

    @field_validator("full_name")
    @classmethod
    def _strip_full_name(cls, v: str | None) -> str | None:
        return strip_full_name(v) if v else v


class SignupConfirmationResponse(BaseModel):
    status: Literal["confirmation_required"] = "confirmation_required"
    message: str = "Check your email to confirm your account."


# LoginRequest stays unchanged
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

class UserOut(BaseModel):
    id: str

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        return str(UUID(value))
    email: str | None = None
    profile: UserProfileRead | None = None

class SessionResponse(BaseModel):
    # Browser receives session state and user, never Supabase credentials.
    authenticated: Literal[True] = True
    user: UserOut


class AuthVisitResponse(BaseModel):
    authenticated: bool


class UsernameAvailabilityResponse(BaseModel):
    username: str
    available: bool


# Internal controller-to-router transport (not a browser response).
class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int | None = None
    user: UserOut | None = None