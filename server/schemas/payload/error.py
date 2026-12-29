from pydantic import BaseModel


class ValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class ErrorMessage(BaseModel):
    detail: str | list[ValidationIssue]
    datestamp: str | None = None
