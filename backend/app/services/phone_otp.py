"""Stateless 6-digit phone OTPs for account registration.

The code is an HMAC of the normalised phone number and a fixed time window, so
no database rows or cache entries are needed. Codes expire at the end of the
window (``OTP_VALID_MINUTES``); callers rate-limit sending and verification
attempts in the router.
"""
from __future__ import annotations

import hashlib
import hmac
import time

from app.core.config import settings
from app.core.errors import AppError
from app.services.sms import send_sms
from app.utils.nepali import is_valid_phone, normalize_phone


def _window() -> int:
    """Return the current OTP window index."""
    size = max(60, settings.otp_valid_minutes * 60)
    return int(time.time()) // size


def _code(phone: str, window: int) -> str:
    """Derive the 6-digit code for a phone number and window."""
    digest = hmac.new(settings.secret_key.encode(), f"phone-otp:{phone}:{window}".encode(), hashlib.sha256).hexdigest()
    return str(int(digest, 16) % 1_000_000).zfill(6)


def request_otp(phone: str) -> None:
    """Send a verification code to a Nepali mobile number."""
    if not is_valid_phone(phone):
        raise AppError(422, "Enter a valid Nepali mobile number.", "INVALID_PHONE")
    normalized = normalize_phone(phone) or phone
    code = _code(normalized, _window())
    minutes = max(1, settings.otp_valid_minutes)
    sent = send_sms(normalized, f"Sewa Tracker code: {code}. Valid for {minutes} minutes. Never share this code.")
    if not sent:
        raise AppError(503, "Could not send the verification SMS. Please try again.", "SMS_FAILED")


def verify_otp(phone: str, code: str) -> None:
    """Check a code against the current window; raise on mismatch or expiry."""
    if not is_valid_phone(phone):
        raise AppError(422, "Enter a valid Nepali mobile number.", "INVALID_PHONE")
    normalized = normalize_phone(phone) or phone
    expected = _code(normalized, _window())
    if not hmac.compare_digest(expected, (code or "").strip()):
        raise AppError(400, "The verification code is invalid or has expired.", "INVALID_OTP")
