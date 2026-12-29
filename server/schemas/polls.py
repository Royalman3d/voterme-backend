from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

TagItem = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


# ===============================================================
# ENUMS
# ===============================================================

class PollStatus(str, Enum):
    draft = "draft"
    open = "open"
    closed = "closed"
    archived = "archived"

class VoterRollStatus(str, Enum):
    pending = "pending"
    voted = "voted"
    blocked = "blocked"
    active = "active"

# ===============================================================
# POLL OPTIONS
# Corresponds to public.poll_options
# ===============================================================

class PollOptionCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=500)


class PollOptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    poll_id: int
    label: str
    position: int
    created_at: datetime


class PollOptionResult(PollOptionRead):
    vote_count: int = Field(ge=0)
    percentage: Decimal = Field(ge=0, le=100)
    option_rank: int | None = Field(ge=1)
    total_votes: int | None = Field(default=None, ge=0)

class PollOptionsResult(BaseModel):
    poll_id: int
    total_votes: int = 0
    options: list[PollOptionResult] = Field(default_factory=list)

class PrivatePollExtension(BaseModel):
    added_at: datetime
    identifier: str
    voted: bool
    voted_at: datetime | None = None
    status: VoterRollStatus | None = None

class CreatePrivatePollExtension(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    identifier: str = Field(min_length=1, max_length=255)
    code: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def validate_invitation(self):
        self.identifier = self.identifier.strip()
        if not self.identifier or (self.code is not None and not self.code.strip()):
            raise ValueError("Identifier and supplied code must not be blank")
        return self

class PrivatePollAccess(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)
    code: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_access_credentials(self):
        self.identifier = self.identifier.strip()
        if not self.identifier or not self.code.strip():
            raise ValueError("Identifier and code must not be blank")
        return self

class CreatePrivatePollExtensionResponse(BaseModel):
    voters: list[PrivatePollExtension]
    generated_codes: dict[str, str]

# ===============================================================
# SHARED POLL FIELDS
# Corresponds to public.poll
# ===============================================================

class PollBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)

    question: str = Field(..., min_length=1, max_length=2000)

    category: str = Field(..., min_length=1, max_length=100)

    context: str | None = Field(default="", max_length=5000)

    tags: list[TagItem] | None = Field(default=None, max_length=20)

    thumb_url: HttpUrl | None = None

    anonymous: bool = True

    private: bool = False

    opens_at: datetime | None = None

    closes_at: datetime | None = None

    status: PollStatus = PollStatus.open

    @model_validator(mode="after")
    def validate_time_window(self):
        if (
            self.opens_at is not None
            and self.closes_at is not None
        ):
            if (self.opens_at.utcoffset() is None) != (self.closes_at.utcoffset() is None):
                raise ValueError("opens_at and closes_at must use the same timezone convention")
            if self.closes_at <= self.opens_at:
                raise ValueError("closes_at must be after opens_at")

        return self


# ===============================================================
# CREATE POLL
# ===============================================================

# class PollCreate(PollBase):
#     """
#     Frontend payload.

#     creator_id is NOT accepted from the frontend.
#     It is obtained from the verified authenticated user.
#     """

#     options: list[PollOptionCreate] = Field(..., min_length=2)

#     @model_validator(mode="after")
#     def validate_options(self):
#         labels = [option.label.strip().casefold() for option in self.options]

#         if any(not label for label in labels):
#             raise ValueError("Option labels cannot be empty")

#         if len(labels) != len(set(labels)):
#             raise ValueError("Duplicate option labels are not allowed")

#         return self

class PollCreate(PollBase):

    options: list[PollOptionCreate] = Field(..., min_length=2, max_length=50)
    extension: list[CreatePrivatePollExtension] | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_options(self):
        labels = [option.label.strip().casefold() for option in self.options]

        if any(not label for label in labels):
            raise ValueError("Option labels cannot be empty")

        if len(labels) != len(set(labels)):
            raise ValueError("Duplicate option labels are not allowed")

        return self

# ===============================================================
# UPDATE POLL
# ===============================================================

class PollUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)

    question: str | None = Field(default=None, min_length=1, max_length=2000)

    category: str | None = Field(default=None, min_length=1, max_length=100)

    context: str | None = Field(default=None, max_length=5000)

    tags: list[TagItem] | None = Field(default=None, max_length=20)

    thumb_url: HttpUrl | None = None

    anonymous: bool | None = None

    opens_at: datetime | None = None

    closes_at: datetime | None = None

    status: PollStatus | None = None

    @model_validator(mode="after")
    def validate_time_window(self):
        for name in ("title", "question", "category", "status", "anonymous"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        if (
            self.opens_at is not None
            and self.closes_at is not None
        ):
            if (self.opens_at.utcoffset() is None) != (self.closes_at.utcoffset() is None):
                raise ValueError("opens_at and closes_at must use the same timezone convention")
            if self.closes_at <= self.opens_at:
                raise ValueError("closes_at must be after opens_at")

        return self


# ===============================================================
# READ POLL
# ===============================================================

class PollRead(PollBase):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(gt=0)
    anonymous: bool
    private: bool
    status: PollStatus

    creator_id: UUID

    created_at: datetime

    options: list[PollOptionRead]


# ===============================================================
# POLL WITH RESULTS
# ===============================================================

class PollResults(PollRead):
    options: list[PollOptionResult]  # type: ignore[assignment]
    total_votes: int = Field(ge=0)


class PollCreateResponse(PollRead):
    # Only newly generated invitation codes, available to the creator once.
    generated_codes: dict[str, str] = Field(default_factory=dict)


# Private ballot response deliberately does not expose results or owner data.
class PrivateBallotOptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    label: str
    position: int


class PrivateBallotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    question: str
    anonymous: bool
    status: PollStatus
    private: Literal[True]
    context: str | None = None
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    options: list[PrivateBallotOptionRead]


class PrivatePollAccessResponse(BaseModel):
    message: str
    poll: PrivateBallotRead


# ===============================================================
# STATUS UPDATE
# ===============================================================

class PollStatusUpdate(BaseModel):
    status: PollStatus
