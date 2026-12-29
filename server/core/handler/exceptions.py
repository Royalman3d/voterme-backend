from datetime import datetime, timezone

from fastapi import HTTPException, status


class ApplicationExceptions(Exception):
    def __init__(
            self,
            *,
            status_code: int,
            datestamp: str | None = None,
            message: str="Application Level Error Occurred."
    ):
        self.message = message
        self.status = status_code
        self.datestamp = datestamp or datetime.now(timezone.utc).isoformat()
        super().__init__(message)

class NotFound(ApplicationExceptions):
    def __init__(self, datestamp: str | None=None, message: str="Data/Records not found"):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            message=message,
            datestamp=datestamp
        )

class ServerSideError(ApplicationExceptions):
    def __init__(self, message: str = "An error occurred.", status_code: int=status.HTTP_500_INTERNAL_SERVER_ERROR):
        super().__init__(
            status_code=status_code,
            message=message,
        )

class ClientSideError(ApplicationExceptions):
    def __init__(self, message: str, status_code:int=status.HTTP_400_BAD_REQUEST):
        super().__init__(
            status_code=status_code,
            message=message,
        )


def handle_vote_error(exc: Exception):
    code = getattr(exc, "code", None)

    if code == "23505":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already voted in this poll",
        ) from exc

    if code == "P0002":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Poll not found",
        ) from exc

    if code == "42501":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Voting is not permitted. Check your poll access or invitation credentials.",
        ) from exc

    if code == "55000":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This poll is not currently open",
        ) from exc

    if code == "22023":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid voting data or voter token",
        ) from exc

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unable to record vote",
    ) from exc
