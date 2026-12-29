"""One error envelope for API validation, HTTP and controller failures."""
import logging
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from supabase import PostgrestAPIError

from core.handler.exceptions import ApplicationExceptions
from core.handler.rpc import rpc_error
from schemas.payload.error import ErrorMessage, ValidationIssue

logger = logging.getLogger(__name__)


def error_response(status: int, detail, headers=None) -> JSONResponse:
    body = ErrorMessage(
        detail=detail, datestamp=datetime.now(timezone.utc).isoformat()
    )
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"), headers=headers)


def install_contract_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        issues = [
            ValidationIssue(loc=list(issue["loc"]), msg=issue["msg"], type=issue["type"])
            for issue in exc.errors()
        ]
        return error_response(422, issues)

    @app.exception_handler(ValidationError)
    @app.exception_handler(ResponseValidationError)
    async def invalid_response(_request: Request, exc: ResponseValidationError | ValidationError):
        logger.error("Response contract violation: %s",
                     [(issue["loc"], issue["type"]) for issue in exc.errors()])
        return error_response(500, "INVALID_SERVER_RESPONSE")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException):
        # Preserve authentication/cookie/retry headers and known service errors.
        detail = exc.detail if isinstance(exc.detail, str) else "REQUEST_FAILED"
        if exc.status_code >= 500 and detail not in {
            "SESSION_SERVICE_UNAVAILABLE", "VOTE_SERVICE_UNAVAILABLE",
            "DATABASE_OPERATION_FAILED", "AUTH_USER_MISSING",
        }:
            detail = "SERVER_OPERATION_FAILED"
        return error_response(exc.status_code, detail, exc.headers)

    @app.exception_handler(ApplicationExceptions)
    async def application_error(_request: Request, exc: ApplicationExceptions):
        # Existing controllers sometimes interpolate raw database errors.
        # Never return those internal details for server-side failures.
        if exc.status >= 500:
            logger.warning("Application failure (%s, status=%s)", type(exc).__name__, exc.status)
            return error_response(exc.status, "SERVER_OPERATION_FAILED")
        return error_response(exc.status, exc.message)

    @app.exception_handler(PostgrestAPIError)
    async def database_error(_request: Request, exc: PostgrestAPIError):
        try:
            rpc_error(exc, operation="Database operation")
        except ApplicationExceptions as normalized:
            return await application_error(_request, normalized)

    @app.exception_handler(Exception)
    async def unexpected_error(_request: Request, exc: Exception):
        logger.error("Unhandled application failure (%s)", type(exc).__name__)
        return error_response(500, "INTERNAL_SERVER_ERROR")
