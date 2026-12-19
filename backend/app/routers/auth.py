"""Authentication routes: register, login, refresh rotation, 2FA and passwords."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, Request, Response, status

from app.core.config import settings
from app.core.deps import CitizenUser, DbSession, get_current_user, get_request_ip
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit, forgot_ip_limit, login_ip_limit, register_ip_limit, verify_captcha
from app.core.security import new_csrf_token
from app.models import User
from app.schemas import (
    ChangePasswordIn,
    ForgotPasswordIn,
    LoginIn,
    PhoneOtpIn,
    RegisterIn,
    ResetPasswordIn,
    TotpVerifyIn,
)
from app.services import auth as auth_service
from app.services import notifications, phone_otp
from app.utils.nepali import normalize_phone

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "sewa_refresh"
CSRF_COOKIE = "sewa_csrf"


def _set_auth_cookies(response: Response, refresh_token: str) -> None:
    """Set the HttpOnly refresh cookie and the readable CSRF double-submit cookie."""
    max_age = settings.refresh_token_days * 24 * 3600
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api/v1/auth",
        domain=settings.cookie_domain,
    )
    response.set_cookie(
        CSRF_COOKIE,
        new_csrf_token(),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
        domain=settings.cookie_domain,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth", domain=settings.cookie_domain)
    response.delete_cookie(CSRF_COOKIE, path="/", domain=settings.cookie_domain)


def _check_csrf(csrf_cookie: str | None, csrf_header: str | None) -> None:
    """Double-submit CSRF check for cookie-authenticated endpoints."""
    from app.core.security import constant_time_equals

    if not csrf_cookie or not csrf_header or not constant_time_equals(csrf_cookie, csrf_header):
        raise AppError(403, "CSRF token is missing or invalid.", "CSRF_FAILED")


def _token_response(user: User, access: str) -> dict[str, object]:
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "user": auth_service.serialize_user(user),
    }


@router.post("/phone-otp")
def phone_otp_send(
    payload: PhoneOtpIn,
    request: Request,
) -> dict[str, object]:
    """Send a 6-digit mobile verification code for registration."""
    ip = get_request_ip(request)
    normalized = normalize_phone(payload.phone) or payload.phone
    enforce_rate_limit(f"phone-otp:ip:{ip}", 5, 600)
    enforce_rate_limit(f"phone-otp:phone:{normalized}", 3, 600)
    phone_otp.request_otp(payload.phone)
    return {"sent": True, "expires_in": max(60, settings.otp_valid_minutes * 60)}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: DbSession,
    _: None = Depends(register_ip_limit),
) -> dict[str, object]:
    """Register a citizen account and sign the citizen in."""
    verify_captcha(payload.captcha_token, get_request_ip(request))
    phone_verified = False
    if settings.phone_verification and payload.phone.strip():
        if not payload.phone_otp:
            raise AppError(400, "Mobile verification is required. Request a code and enter it.", "PHONE_OTP_REQUIRED")
        normalized = normalize_phone(payload.phone) or payload.phone
        enforce_rate_limit(f"phone-otp-verify:{normalized}", 5, 600)
        phone_otp.verify_otp(payload.phone, payload.phone_otp)
        phone_verified = True
    data = payload.model_dump()
    user = auth_service.register_citizen(db, data)
    access, refresh_token, _row = auth_service.issue_tokens(db, user)
    from app.services.audit import audit

    audit(db, "auth.session_created", "user", user.id, user=user, details={"via": "register", "phone_verified": phone_verified})
    db.commit()
    _set_auth_cookies(response, refresh_token)
    return _token_response(user, access)


@router.post("/login")
def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: DbSession,
    _: None = Depends(login_ip_limit),
) -> dict[str, object]:
    """Sign in with email and password (plus TOTP when enabled)."""
    enforce_rate_limit(f"login:account:{payload.email.lower()}", 10, 60)
    user, requires_2fa = auth_service.authenticate(db, payload.email, payload.password, payload.totp_code, get_request_ip(request))
    if requires_2fa:
        return {"requires_2fa": True, "access_token": None, "token_type": "bearer", "expires_in": 0, "user": None}
    assert user is not None
    access, refresh_token, _row = auth_service.issue_tokens(db, user)
    db.commit()
    _set_auth_cookies(response, refresh_token)
    return _token_response(user, access)


@router.post("/refresh")
def refresh(
    response: Response,
    db: DbSession,
    sewa_refresh: Annotated[str | None, Cookie()] = None,
    sewa_csrf: Annotated[str | None, Cookie()] = None,
    x_csrf_token: Annotated[str | None, Header()] = None,
) -> dict[str, object]:
    """Rotate the refresh token and return a new access token."""
    _check_csrf(sewa_csrf, x_csrf_token)
    try:
        user, access, new_refresh = auth_service.rotate_refresh(db, sewa_refresh)
    except AppError:
        _clear_auth_cookies(response)
        raise
    _set_auth_cookies(response, new_refresh)
    return {"access_token": access, "token_type": "bearer", "expires_in": settings.access_token_minutes * 60, "user": auth_service.serialize_user(user)}


@router.post("/logout")
def logout(
    response: Response,
    db: DbSession,
    sewa_refresh: Annotated[str | None, Cookie()] = None,
    sewa_csrf: Annotated[str | None, Cookie()] = None,
    x_csrf_token: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Revoke the refresh token family and clear auth cookies."""
    _check_csrf(sewa_csrf, x_csrf_token)
    auth_service.logout(db, sewa_refresh)
    _clear_auth_cookies(response)
    return {"detail": "Signed out.", "code": "OK"}


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    payload: ForgotPasswordIn,
    request: Request,
    db: DbSession,
    _: None = Depends(forgot_ip_limit),
) -> dict[str, str]:
    """Request a reset link. The response is identical for known and unknown emails."""
    enforce_rate_limit(f"forgot:account:{payload.email.lower()}", 3, 300)
    verify_captcha(payload.captcha_token, get_request_ip(request))
    raw_token, user = auth_service.forgot_password(db, payload.email, get_request_ip(request))
    if raw_token and user is not None:
        reset_url = f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw_token}"
        notifications.send_password_reset_email(user.email, reset_url)
    return {"detail": "If the email exists, a password reset link has been sent.", "code": "RESET_EMAIL_SENT"}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordIn, response: Response, db: DbSession) -> dict[str, str]:
    """Set a new password using a single-use reset token."""
    auth_service.reset_password(db, payload.token, payload.new_password)
    _clear_auth_cookies(response)
    return {"detail": "Password has been reset. Please sign in.", "code": "OK"}


@router.post("/change-password")
def change_password(payload: ChangePasswordIn, response: Response, db: DbSession, user: CitizenUser) -> dict[str, str]:
    """Change the signed-in user's password and revoke all sessions."""
    auth_service.change_password(db, user, payload.current_password, payload.new_password)
    _clear_auth_cookies(response)
    return {"detail": "Password changed. Please sign in again.", "code": "OK"}


@router.post("/2fa/setup")
def setup_2fa(db: DbSession, user: Annotated[User, Depends(get_current_user)]) -> dict[str, str]:
    """Start TOTP setup and return the secret and otpauth URI."""
    return auth_service.setup_totp(db, user)


@router.post("/2fa/verify")
def verify_2fa(payload: TotpVerifyIn, db: DbSession, user: Annotated[User, Depends(get_current_user)]) -> dict[str, object]:
    """Enable TOTP after verifying a code from the authenticator app."""
    auth_service.verify_totp_setup(db, user, payload.code)
    db.refresh(user)
    return {"detail": "Two-factor authentication enabled.", "code": "OK", "totp_enabled": True}


@router.get("/me")
def me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, object]:
    """Return the signed-in user's profile and permissions context."""
    data = auth_service.serialize_user(user)
    data["mfa_required"] = bool(settings.require_2fa_for_staff and user.role != "citizen")
    return data


@router.get("/csrf")
def csrf(sewa_csrf: Annotated[str | None, Cookie()] = None) -> dict[str, str | None]:
    """Return the current CSRF cookie value for single-page app bootstrap."""
    return {"csrf_token": sewa_csrf}
