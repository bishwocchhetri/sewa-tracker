"""FastAPI dependencies for authentication, roles, tenancy and wards."""
from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError, forbidden
from app.core.security import decode_access_token
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]

STAFF_ROLES = ("ward_clerk", "ward_officer")
ADMIN_ROLES = ("municipality_admin",)
ALL_STAFF_ROLES = ("ward_clerk", "ward_officer", "municipality_admin")
MFA_EXEMPT_ROLES = ("citizen",)


def _unauthorized(detail: str = "Authentication required.", code: str = "UNAUTHORIZED") -> AppError:
    return AppError(401, detail, code, headers={"WWW-Authenticate": "Bearer"})


def _load_user(db: Session, credentials: HTTPAuthorizationCredentials | None) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise _unauthorized("Access token is invalid or expired.", "TOKEN_INVALID")
    try:
        user_id = int(payload.get("sub", "0"))
    except (TypeError, ValueError):
        raise _unauthorized("Access token is invalid.", "TOKEN_INVALID") from None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.anonymized_at is not None:
        raise _unauthorized("Account is not active.", "ACCOUNT_INACTIVE")
    return user


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
) -> User:
    """Return the authenticated user or raise 401."""
    user = _load_user(db, credentials)
    if user is None:
        raise _unauthorized()
    return user


def optional_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
) -> User | None:
    """Return the authenticated user when a valid token is present, else None."""
    try:
        return _load_user(db, credentials)
    except AppError:
        return None


def require_roles(*roles: str) -> Callable[..., User]:
    """Build a dependency that requires one of the given roles.

    Deny by default: every protected route declares its roles. Staff and admin
    roles must also have TOTP enabled when mandatory 2FA is switched on.
    """

    def dependency(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in roles:
            raise forbidden("Your role is not allowed to perform this action.")
        if settings.require_2fa_for_staff and user.role not in MFA_EXEMPT_ROLES and not user.totp_enabled:
            raise AppError(
                403,
                "Two-factor authentication must be enabled before using staff features.",
                "TOTP_SETUP_REQUIRED",
            )
        if user.role in ("ward_clerk", "ward_officer") and user.ward_id is None:
            raise forbidden("Staff account is not assigned to a ward.")
        return user

    return dependency


CitizenUser = Annotated[User, Depends(require_roles("citizen"))]
AnyStaffUser = Annotated[User, Depends(require_roles(*ALL_STAFF_ROLES))]
WardStaffUser = Annotated[User, Depends(require_roles(*STAFF_ROLES))]
ClerkUser = Annotated[User, Depends(require_roles("ward_clerk"))]
OfficerUser = Annotated[User, Depends(require_roles("ward_officer"))]
AdminUser = Annotated[User, Depends(require_roles("municipality_admin"))]
SuperAdminUser = Annotated[User, Depends(require_roles("super_admin"))]


def require_municipality(user: User) -> int:
    """Return the user's municipality id or raise 403 for tenant-less users."""
    if user.municipality_id is None:
        raise forbidden("This account is not attached to a municipality.")
    return user.municipality_id


def ensure_ward_scope(user: User, ward_id: int) -> None:
    """Raise 404 if ward staff try to touch a request outside their ward."""
    if user.role in STAFF_ROLES and user.ward_id != ward_id:
        raise AppError(404, "Request not found.", "NOT_FOUND")


def get_request_ip(request: Request) -> str:
    """Return the caller IP, preferring the first X-Forwarded-For entry."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
