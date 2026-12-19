"""Application error type and consistent error payloads."""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    """An expected error with an HTTP status, machine code and safe detail."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        code: str = "ERROR",
        *,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code
        self.headers = headers or {}
        self.extra = extra or {}

    def payload(self) -> dict[str, Any]:
        """Return the JSON body for this error."""
        body: dict[str, Any] = {"detail": self.detail, "code": self.code}
        body.update(self.extra)
        return body


def not_found(resource: str = "Resource") -> AppError:
    """Return a 404 that does not reveal whether a hidden record exists."""
    return AppError(404, f"{resource} not found.", "NOT_FOUND")


def forbidden(detail: str = "You do not have permission to perform this action.") -> AppError:
    """Return a 403 error."""
    return AppError(403, detail, "FORBIDDEN")


def bad_request(detail: str, code: str = "BAD_REQUEST", extra: dict[str, Any] | None = None) -> AppError:
    """Return a 400 error."""
    return AppError(400, detail, code, extra=extra)


def conflict(detail: str, code: str = "CONFLICT", extra: dict[str, Any] | None = None) -> AppError:
    """Return a 409 error."""
    return AppError(409, detail, code, extra=extra)


def invalid_transition(detail: str = "This status change is not allowed.") -> AppError:
    """Return the required 409 response for invalid workflow transitions."""
    return AppError(409, detail, "INVALID_TRANSITION")


def validation_error(detail: str = "Validation failed.", errors: dict[str, str] | None = None) -> AppError:
    """Return a 422 error with optional per-field messages."""
    extra = {"errors": errors} if errors else None
    return AppError(422, detail, "VALIDATION_ERROR", extra=extra)
