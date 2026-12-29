"""Normalize the known Supabase JSON/row transports at the database boundary."""
from collections.abc import Mapping
from typing import Any

from supabase import PostgrestAPIError

from core.handler.exceptions import ClientSideError, NotFound, ServerSideError


def one_row(data: Any, *, operation: str) -> dict:
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, Mapping):
        raise ServerSideError(f"Invalid {operation} response")
    return dict(data)


def rows(data: Any, *, operation: str) -> list:
    if not isinstance(data, list) or any(not isinstance(r, Mapping) for r in data):
        raise ServerSideError(f"Invalid {operation} response")
    return data


def poll_id_from_rpc(data: Any) -> int:
    # Scalar bigint is the current create RPC contract; accept explicit
    # singleton row transports without guessing from arbitrary dictionaries.
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if isinstance(data, Mapping):
        data = data.get("poll_id", data.get("id"))
    if isinstance(data, bool) or not isinstance(data, int) or data <= 0:
        raise ServerSideError("Invalid poll creation response")
    return data


def rpc_error(exc: PostgrestAPIError, *, operation: str) -> None:
    """Preserve expected SQLSTATE statuses while suppressing raw DB errors."""
    code = exc.code
    if code == "P0002":
        raise NotFound(message="Poll not found or not accessible") from exc
    if code == "42501":
        raise ClientSideError("Access denied or invalid credentials", 403) from exc
    if code == "23505":
        raise ClientSideError("Record already exists or has already been used", 409) from exc
    if code == "55000":
        raise ClientSideError("Operation is not available in the current state", 409) from exc
    if code == "22023":
        raise ClientSideError("Invalid request fields", 422) from exc
    if code in {"57014", "55P03"}:
        raise ServerSideError("Database operation timed out", 503) from exc
    raise ServerSideError(f"{operation} failed") from exc
