from datetime import datetime
from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field, model_validator

from schemas.polls import PollOptionResult


class VoteCreate(BaseModel):
    option_id: UUID
    idfx: str | None = Field(default=None, max_length=255)
    code: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def validate_private_credentials(self):
        if self.idfx is not None or self.code is not None:
            if not self.idfx or not self.idfx.strip() or not self.code or not self.code.strip():
                raise ValueError("Identifier and code are required together")
        return self


class VoteRead(BaseModel):
    # The public/private RPCs return id; accept legacy vote_id as input only.
    id: int = Field(gt=0, validation_alias=AliasChoices("id", "vote_id"))
    created_at: datetime

    @property
    def vote_id(self) -> int:
        return self.id


class SecureVoteRegister(VoteRead):
    user_id: UUID | None = None
    voter_identifier: str | None = None


class VoteCastResponse(BaseModel):
    message: str = "Vote recorded successfully"
    vote: VoteRead
    # Private voting intentionally returns no option results.
    votes: list[PollOptionResult] | None = None
