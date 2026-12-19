"""Nepal-specific value helpers: phones, citizenship numbers and names."""
from __future__ import annotations

import re

from app.utils.bs_date import from_nepali_digits

# Nepali mobile numbers are 10 digits and start with 97 or 98. The country code
# (+977) is optional. Spaces and dashes are accepted and removed.
_PHONE_RE = re.compile(r"^(?:\+?977[\s-]?)?(9[78]\d{8})$")
# Citizenship numbers vary by district and era (numeric, Devanagari digits,
# slash/hyphen separated). Keep this permissive: 3-30 safe characters.
_CITIZENSHIP_RE = re.compile(r"^[0-9A-Za-z\u0900-\u097F][0-9A-Za-z\u0900-\u097F/\- ]{2,29}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_phone(value: str) -> str | None:
    """Return a normalized ``+9779XXXXXXXXX`` phone or None if invalid."""
    raw = from_nepali_digits(str(value or "")).strip()
    match = _PHONE_RE.match(raw)
    if not match:
        return None
    return "+977" + match.group(1)


def is_valid_phone(value: str) -> bool:
    """Return True when the value is a valid Nepali mobile number."""
    return normalize_phone(value) is not None


def normalize_citizenship(value: str) -> str | None:
    """Validate and lightly normalize a citizenship number.

    Formats differ by district and issuance era, so only obviously invalid
    input is rejected. Returns None when invalid.
    """
    raw = from_nepali_digits(str(value or "")).strip()
    if not _CITIZENSHIP_RE.match(raw):
        return None
    return re.sub(r"\s+", " ", raw)


def is_valid_citizenship(value: str) -> bool:
    """Return True when the value looks like a citizenship number."""
    return normalize_citizenship(value) is not None


def is_valid_email(value: str) -> bool:
    """Return True when the value looks like an email address."""
    return bool(_EMAIL_RE.match(str(value or "").strip()))


def name_initial(full_name: str) -> str:
    """Return a single-letter initial for public verification pages."""
    name = (full_name or "").strip()
    if not name:
        return "?"
    return name[0].upper() + "."


def normalize_language(value: str | None) -> str:
    """Return ``ne`` or ``en``; Nepali is the default."""
    return "en" if (value or "").lower().startswith("en") else "ne"


def sanitize_text(value: str, max_length: int = 5000) -> str:
    """Trim, remove control characters (except newlines) and cap length."""
    text = "".join(ch for ch in str(value) if ch in "\n\t" or ord(ch) >= 32)
    return text.strip()[:max_length]


def placeholder(i18n_key: str) -> str:
    """Small helper used by template seeds for readable placeholder names."""
    return "{{ " + i18n_key + " }}"
