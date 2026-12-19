"""Password hashing, JWT access tokens, opaque refresh tokens and TOTP."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.core.encryption import decrypt_value, encrypt_value

# argon2id with conservative memory cost. The parameters are stored in the hash.
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)

COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "password", "password1", "password12", "password123", "1234567890", "12345678910",
        "qwertyuiop", "qwerty12345", "letmein12345", "welcome12345", "admin123456",
        "iloveyou123", "abc123456789", "sewatracker", "sewatracker1", "sewatracker123",
        "nepal123456", "municipality", "changeme123", "passw0rd1234", "password@123",
        "qwerty@1234", "1q2w3e4r5t6", "0987654321", "1111111111", "aaaaaaaaaa",
    }
)


class PasswordPolicyError(ValueError):
    """Raised when a password does not meet the password policy."""


def validate_password_strength(password: str) -> None:
    """Enforce password rules: 10+ chars, not common, mixed character classes."""
    if len(password) < 10:
        raise PasswordPolicyError("Password must be at least 10 characters long.")
    if len(password) > 128:
        raise PasswordPolicyError("Password must be at most 128 characters long.")
    if password.lower() in COMMON_PASSWORDS:
        raise PasswordPolicyError("This password is too common. Choose a less predictable password.")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        raise PasswordPolicyError(
            "Password must contain at least three of: lowercase, uppercase, numbers, symbols."
        )


def hash_password(password: str) -> str:
    """Hash a password with argon2id."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against an argon2id hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if the stored hash uses outdated parameters."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except Exception:
        return False


def utcnow() -> datetime:
    """Return the current UTC time as a timezone-aware datetime."""
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """Attach UTC to naive datetimes (SQLite loses timezone info)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def create_access_token(user_id: int, role: str, municipality_id: int | None, ward_id: int | None) -> str:
    """Create a short-lived JWT access token."""
    now = utcnow()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "mid": municipality_id,
        "wid": ward_id,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode and validate an access token. Returns None when invalid."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "type"]},
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    return payload


def new_refresh_token() -> str:
    """Return a new opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest used to store refresh/reset tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_csrf_token() -> str:
    """Return a random CSRF token for the double-submit cookie pattern."""
    return secrets.token_urlsafe(24)


def constant_time_equals(a: str | None, b: str | None) -> bool:
    """Compare two strings in constant time."""
    if a is None or b is None:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def new_totp_secret() -> str:
    """Generate a new base32 TOTP secret."""
    return pyotp.random_base32()


def encrypt_totp_secret(secret: str) -> str:
    """Encrypt a TOTP secret for storage."""
    return encrypt_value(secret)


def decrypt_totp_secret(encrypted: str | None) -> str:
    """Decrypt a stored TOTP secret."""
    return decrypt_value(encrypted)


def totp_provisioning_uri(secret: str, email: str, issuer: str = "Sewa Tracker") -> str:
    """Return an otpauth:// URI for authenticator apps."""
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def verify_totp(secret: str, code: str) -> bool:
    """Verify a 6-digit TOTP code with a one-step clock tolerance."""
    try:
        return bool(pyotp.TOTP(secret).verify(str(code).strip(), valid_window=1))
    except Exception:
        return False
