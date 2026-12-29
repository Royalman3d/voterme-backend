from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator, model_validator

from utils.helpers import normalize_username, strip_full_name

class AccountBase(BaseModel):
    uid: str
    email: EmailStr | None = None
    phone: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    provider: str | None = None


# Backwards-compatible alias — existing code keeps compiling.
SupabaseAcct = AccountBase


class UserRole(str, Enum):
    publisher = "publisher"
    voter = "voter"

def dedupe_roles(v: list[UserRole]) -> list[UserRole]:
    seen: set[UserRole] = set()
    out: list[UserRole] = []
    for r in v:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


class UserProfileBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = Field(..., min_length=1, max_length=200)
    avatar_url: HttpUrl | None = None
    role: list[UserRole] = Field(
        default_factory=lambda: [UserRole.publisher, UserRole.voter],
        min_length=1,
    )

    _v_username = field_validator("username")(normalize_username)
    _v_full_name = field_validator("full_name")(strip_full_name)
    _v_role = field_validator("role")(dedupe_roles)


class UserProfileUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=50)
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    avatar_url: HttpUrl | None = None
    avatar_public_id: str | None = None
    role: list[UserRole] | None = Field(default=None, min_length=1)

    @field_validator("username", "full_name")
    @classmethod
    def normalize_text(cls, v, info):
        if v is None:
            raise ValueError(f"{info.field_name} cannot be null")
        return normalize_username(v) if info.field_name == "username" else strip_full_name(v)

    @field_validator("role")
    @classmethod
    def normalize_roles(cls, v):
        return dedupe_roles(v) if v is not None else None

class UserProfileCreate(UserProfileBase):
    """Client body. `id` is injected server-side from the JWT."""
    pass

class UserProfileRead(UserProfileBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: list[UserRole] = Field(min_length=1)
    created_at: datetime
    avatar_public_id: str | None = None