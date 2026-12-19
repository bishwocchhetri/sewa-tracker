"""Authentication, token rotation, account lockout, 2FA and account privacy."""
from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import decrypt_value, encrypt_value
from app.core.errors import AppError, bad_request, conflict, not_found, validation_error
from app.core.security import (
    PasswordPolicyError,
    as_utc,
    create_access_token,
    decrypt_totp_secret,
    encrypt_totp_secret,
    hash_password,
    hash_token,
    new_refresh_token,
    new_totp_secret,
    totp_provisioning_uri,
    utcnow,
    validate_password_strength,
    verify_password,
    verify_totp,
)
from app.models import Municipality, PasswordResetToken, RefreshToken, User, Ward
from app.services.audit import audit
from app.utils.nepali import is_valid_phone, normalize_language, normalize_phone

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
RESET_TOKEN_MINUTES = 30


def serialize_user(user: User) -> dict[str, Any]:
    """Return the safe public shape of a user."""
    municipality = user.municipality
    ward = user.ward
    return {
        "id": user.id,
        "email": user.email,
        "full_name_en": user.full_name_en,
        "full_name_ne": user.full_name_ne,
        "phone": decrypt_value(user.phone) if user.phone else None,
        "role": user.role,
        "municipality_id": user.municipality_id,
        "municipality": (
            {
                "id": municipality.id,
                "name_en": municipality.name_en,
                "name_ne": municipality.name_ne,
                "primary_color": municipality.primary_color,
                "logo_path": municipality.logo_path,
            }
            if municipality
            else None
        ),
        "ward_id": user.ward_id,
        "ward": {"id": ward.id, "ward_number": ward.ward_number, "name_en": ward.name_en, "name_ne": ward.name_ne} if ward else None,
        "is_active": user.is_active,
        "totp_enabled": user.totp_enabled,
        "preferred_language": user.preferred_language,
        "created_at": user.created_at,
    }


def _check_password(password: str) -> None:
    try:
        validate_password_strength(password)
    except PasswordPolicyError as exc:
        raise AppError(422, str(exc), "WEAK_PASSWORD") from exc


def register_citizen(db: Session, data: dict[str, Any]) -> User:
    """Register a citizen account. Staff accounts cannot be self-registered."""
    email = str(data["email"]).strip().lower()
    if db.execute(select(User.id).where(User.email == email)).first():
        raise conflict("An account with this email already exists.", "EMAIL_TAKEN")
    _check_password(data["password"])
    municipality = db.get(Municipality, int(data["municipality_id"]))
    if municipality is None or not municipality.is_active:
        raise validation_error("Selected municipality is not available.", {"municipality_id": "Invalid municipality."})
    ward_id = data.get("ward_id")
    if ward_id is not None:
        ward = db.get(Ward, int(ward_id))
        if ward is None or ward.municipality_id != municipality.id or not ward.is_active:
            raise validation_error("Selected ward is not valid for this municipality.", {"ward_id": "Invalid ward."})
    phone_plain = str(data.get("phone") or "").strip()
    if phone_plain and not is_valid_phone(phone_plain):
        raise validation_error("Enter a valid Nepali mobile number.", {"phone": "Invalid phone number."})
    user = User(
        municipality_id=municipality.id,
        full_name_en=str(data["full_name_en"]).strip()[:160],
        full_name_ne=str(data.get("full_name_ne") or "").strip()[:160],
        email=email,
        phone=encrypt_value(normalize_phone(phone_plain) or "") if phone_plain else None,
        password_hash=hash_password(data["password"]),
        role="citizen",
        ward_id=ward_id,
        preferred_language=normalize_language(data.get("preferred_language")),
        is_active=True,
    )
    db.add(user)
    db.flush()
    audit(db, "auth.registered", "user", user.id, user=user, municipality_id=municipality.id, details={"role": "citizen"})
    db.commit()
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str, totp_code: str | None, ip: str | None = None) -> tuple[User | None, bool]:
    """Check credentials and lockout state.

    Returns ``(user, requires_2fa)``. ``requires_2fa`` is True when the account
    has TOTP enabled but no code was supplied.
    """
    email = email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    now = utcnow()
    if user is None:
        audit(db, "auth.login_failed", "user", None, ip_address=ip, details={"reason": "unknown_email"})
        db.commit()
        raise AppError(401, "Invalid email or password.", "INVALID_CREDENTIALS")
    locked = as_utc(user.locked_until)
    if locked is not None and locked > now:
        retry = int((locked - now).total_seconds())
        raise AppError(423, "Account is temporarily locked. Try again later.", "ACCOUNT_LOCKED", headers={"Retry-After": str(max(1, retry))})
    if not user.is_active or user.anonymized_at is not None:
        raise AppError(401, "Invalid email or password.", "INVALID_CREDENTIALS")
    if not verify_password(password, user.password_hash):
        user.failed_logins = int(user.failed_logins or 0) + 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            audit(db, "auth.account_locked", "user", user.id, user=user, ip_address=ip, details={"minutes": LOCK_MINUTES})
            db.commit()
            raise AppError(423, "Too many failed attempts. Account locked for 15 minutes.", "ACCOUNT_LOCKED", headers={"Retry-After": str(LOCK_MINUTES * 60)})
        audit(db, "auth.login_failed", "user", user.id, user=user, ip_address=ip, details={"failed_attempts": user.failed_logins})
        db.commit()
        raise AppError(401, "Invalid email or password.", "INVALID_CREDENTIALS")
    if user.totp_enabled:
        if not totp_code:
            return None, True
        secret = decrypt_totp_secret(user.totp_secret_encrypted)
        if not secret or not verify_totp(secret, totp_code):
            audit(db, "auth.totp_failed", "user", user.id, user=user, ip_address=ip)
            db.commit()
            raise AppError(401, "Invalid two-factor authentication code.", "INVALID_TOTP")
    user.failed_logins = 0
    user.locked_until = None
    audit(db, "auth.login", "user", user.id, user=user, ip_address=ip, details={"role": user.role})
    db.commit()
    db.refresh(user)
    return user, False


def issue_tokens(db: Session, user: User, family_id: str | None = None) -> tuple[str, str, RefreshToken]:
    """Create an access token and a rotating refresh token."""
    access = create_access_token(user.id, user.role, user.municipality_id, user.ward_id)
    raw_refresh = new_refresh_token()
    row = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_refresh),
        family_id=family_id or str(uuid.uuid4()),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
    )
    db.add(row)
    db.flush()
    return access, raw_refresh, row


def rotate_refresh(db: Session, raw_token: str | None) -> tuple[User, str, str]:
    """Rotate a refresh token. Reuse of an old token revokes the whole family."""
    if not raw_token:
        raise AppError(401, "Refresh token is missing.", "REFRESH_INVALID")
    token_hash = hash_token(raw_token)
    row = db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).scalar_one_or_none()
    if row is None:
        raise AppError(401, "Refresh token is invalid.", "REFRESH_INVALID")
    now = utcnow()
    if row.revoked_at is not None:
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == row.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        audit(db, "auth.refresh_reuse_detected", "user", row.user_id, municipality_id=None, details={"family_id": row.family_id})
        db.commit()
        raise AppError(401, "Refresh token reuse detected. Please sign in again.", "REFRESH_REUSED")
    expires = as_utc(row.expires_at)
    if expires is None or expires <= now:
        raise AppError(401, "Refresh token has expired.", "REFRESH_EXPIRED")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active or user.anonymized_at is not None:
        raise AppError(401, "Account is not active.", "ACCOUNT_INACTIVE")
    row.revoked_at = now
    access, new_raw, _new_row = issue_tokens(db, user, family_id=row.family_id)
    audit(db, "auth.refreshed", "user", user.id, user=user, details={"family_id": row.family_id})
    db.commit()
    return user, access, new_raw


def logout(db: Session, raw_token: str | None) -> None:
    """Revoke the refresh token family for the presented token."""
    if not raw_token:
        return
    row = db.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))).scalar_one_or_none()
    if row is None:
        return
    now = utcnow()
    db.execute(
        update(RefreshToken).where(RefreshToken.family_id == row.family_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=now)
    )
    audit(db, "auth.logout", "user", row.user_id, municipality_id=None)
    db.commit()


def revoke_all_for_user(db: Session, user_id: int) -> None:
    """Revoke every active refresh token for a user (no commit)."""
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))


def forgot_password(db: Session, email: str, ip: str | None = None) -> tuple[str | None, User | None]:
    """Create a single-use reset token if the account exists.

    Returns ``(raw_token, user)`` for the caller to email. The API response is
    always the same, so it never reveals whether an email exists.
    """
    user = db.execute(select(User).where(User.email == email.strip().lower())).scalar_one_or_none()
    if user is None or not user.is_active or user.anonymized_at is not None:
        return None, None
    now = utcnow()
    db.execute(
        update(PasswordResetToken).where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)).values(used_at=now)
    )
    raw = secrets.token_urlsafe(36)
    db.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), expires_at=now + timedelta(minutes=RESET_TOKEN_MINUTES)))
    audit(db, "auth.password_reset_requested", "user", user.id, user=user, ip_address=ip)
    db.commit()
    return raw, user


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    """Consume a single-use reset token and set a new password."""
    _check_password(new_password)
    token_hash = hash_token(raw_token)
    row = db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)).scalar_one_or_none()
    now = utcnow()
    expires = as_utc(row.expires_at) if row else None
    if row is None or row.used_at is not None or expires is None or expires <= now:
        raise AppError(400, "This password reset link is invalid or has expired.", "INVALID_RESET_TOKEN")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AppError(400, "This password reset link is invalid or has expired.", "INVALID_RESET_TOKEN")
    user.password_hash = hash_password(new_password)
    user.failed_logins = 0
    user.locked_until = None
    row.used_at = now
    revoke_all_for_user(db, user.id)
    audit(db, "auth.password_reset", "user", user.id, user=user)
    db.commit()


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    """Change a password after verifying the current one; revoke all sessions."""
    if not verify_password(current_password, user.password_hash):
        raise bad_request("Current password is incorrect.", "INVALID_CURRENT_PASSWORD")
    _check_password(new_password)
    user.password_hash = hash_password(new_password)
    revoke_all_for_user(db, user.id)
    audit(db, "auth.password_changed", "user", user.id, user=user)
    db.commit()


def setup_totp(db: Session, user: User) -> dict[str, str]:
    """Generate and store a new TOTP secret (not enabled until verified)."""
    if user.totp_enabled:
        raise conflict("Two-factor authentication is already enabled.", "TOTP_ALREADY_ENABLED")
    secret = new_totp_secret()
    user.totp_secret_encrypted = encrypt_totp_secret(secret)
    user.totp_enabled = False
    audit(db, "auth.totp_setup_started", "user", user.id, user=user)
    db.commit()
    return {"secret": secret, "otpauth_uri": totp_provisioning_uri(secret, user.email)}


def verify_totp_setup(db: Session, user: User, code: str) -> None:
    """Enable 2FA after the user proves possession of the authenticator."""
    if user.totp_enabled:
        raise conflict("Two-factor authentication is already enabled.", "TOTP_ALREADY_ENABLED")
    secret = decrypt_totp_secret(user.totp_secret_encrypted)
    if not secret:
        raise conflict("Start two-factor setup first.", "TOTP_NOT_SETUP")
    if not verify_totp(secret, code):
        raise AppError(400, "Invalid authenticator code.", "INVALID_TOTP")
    user.totp_enabled = True
    audit(db, "auth.totp_enabled", "user", user.id, user=user)
    db.commit()


def anonymize_citizen(db: Session, citizen: User, actor: User) -> User:
    """Irreversibly anonymize a citizen and scrub their personal request data.

    Documents are deleted, certificates are revoked, and form data is reduced
    to non-identifying values. Audit rows are kept because the trail is
    append-only and they contain no sensitive values.
    """
    if citizen.role != "citizen":
        raise bad_request("Only citizen accounts can be anonymized.", "NOT_A_CITIZEN")
    if citizen.municipality_id != actor.municipality_id:
        raise not_found("Citizen")
    from app.models import Request
    from app.services import forms, storage
    from app.services.certificates import revoke_certificate

    now = utcnow()
    requests = db.execute(select(Request).where(Request.citizen_id == citizen.id)).scalars().all()
    for req in requests:
        schema = req.service.form_schema or {}
        fields = forms.reveal_form_data(schema, req.form_data or {})
        scrubbed: dict[str, Any] = {}
        for field in schema.get("fields", []):
            key = field["key"]
            if key not in fields:
                continue
            if field.get("type") in ("select", "radio", "checkbox", "date_bs", "number"):
                scrubbed[key] = fields[key]
            elif field.get("type") == "address":
                scrubbed[key] = {"province": "", "district": "", "municipality": "", "ward": "", "tole": ""}
            else:
                scrubbed[key] = "[redacted]"
        # Scrubbed values contain no real personal data; store them directly so
        # the redaction markers remain readable in audit and verification flows.
        req.form_data = scrubbed
        for doc in list(req.documents):
            storage.storage.delete(doc.storage_key)
            db.delete(doc)
        if req.certificate is not None and req.certificate.revoked_at is None:
            revoke_certificate(db, req.certificate, actor, "Citizen data anonymized")
        req.assigned_to = req.assigned_to
    citizen.full_name_en = "Anonymized Citizen"
    citizen.full_name_ne = "अज्ञात नागरिक"
    citizen.email = f"anon-{citizen.id}@anonymized.invalid"
    citizen.phone = None
    citizen.password_hash = hash_password(secrets.token_urlsafe(48))
    citizen.is_active = False
    citizen.anonymized_at = now
    revoke_all_for_user(db, citizen.id)
    audit(db, "citizen.anonymized", "user", citizen.id, user=actor, municipality_id=actor.municipality_id, details={"requests": len(requests)})
    db.commit()
    db.refresh(citizen)
    return citizen
