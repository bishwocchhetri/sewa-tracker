"""Application-level field encryption.

Sensitive values (citizenship numbers, phone numbers, TOTP secrets) are
encrypted with Fernet (AES-128-CBC + HMAC-SHA256) before they reach the
database. ``FERNET_KEYS`` is an ordered comma-separated list: the first key is
used for new ciphertexts and every key is tried for decryption, which enables
zero-downtime key rotation.
"""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import settings

PREFIX = "enc:v1:"


def _multi_fernet() -> MultiFernet:
    keys = settings.fernet_key_list
    if not keys:
        raise RuntimeError("FERNET_KEYS is empty")
    return MultiFernet([Fernet(k.encode()) for k in keys])


def encrypt_value(value: str) -> str:
    """Encrypt a plaintext string and return a prefixed token."""
    if value is None:
        return ""
    token = _multi_fernet().encrypt(str(value).encode("utf-8")).decode("ascii")
    return PREFIX + token


def decrypt_value(value: str | None) -> str:
    """Decrypt a prefixed token. Unprefixed values are returned unchanged.

    This makes migration from legacy plaintext values safe while still letting
    new values be encrypted. Invalid ciphertext returns an empty string.
    """
    if value is None:
        return ""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return str(value)
    token = value[len(PREFIX):].encode("ascii")
    try:
        return _multi_fernet().decrypt(token).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def is_encrypted(value: object) -> bool:
    """Return True if ``value`` looks like an application-encrypted token."""
    return isinstance(value, str) and value.startswith(PREFIX)


def rotate_value(value: str) -> str:
    """Re-encrypt a value with the current primary key."""
    if not is_encrypted(value):
        return encrypt_value(value) if value else value
    plain = decrypt_value(value)
    return encrypt_value(plain)


def mask_value(value: str | None, visible_tail: int = 3) -> str:
    """Mask a sensitive value, showing only the last ``visible_tail`` chars."""
    if not value:
        return ""
    text = str(value)
    if len(text) <= visible_tail:
        return "•" * len(text)
    return "•" * max(3, len(text) - visible_tail) + text[-visible_tail:]
