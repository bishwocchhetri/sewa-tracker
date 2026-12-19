"""SMS delivery for mobile verification.

Providers are pluggable. ``console`` (the development default) logs the message
instead of sending it, mirroring the e-mail console fallback. For Nepal the
Sparrow SMS HTTP API is supported; production refuses to start with the console
provider while phone verification is enabled (see ``Settings.validate_production``).
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def send_sms(to: str, text: str) -> bool:
    """Send an SMS to ``to``. Returns False when a real provider fails."""
    if settings.sms_provider == "sparrow" and settings.sparrow_sms_token:
        try:
            response = httpx.post(
                settings.sparrow_sms_url,
                data={
                    "token": settings.sparrow_sms_token,
                    "from": settings.sparrow_sms_identity,
                    "to": to,
                    "text": text,
                },
                timeout=10.0,
            )
            if response.status_code == 200:
                return True
            logger.warning("sms_send_failed", extra={"extra_data": {"status": response.status_code}})
            return False
        except Exception as exc:
            logger.warning("sms_send_failed", extra={"extra_data": {"error": str(exc)}})
            return False
    logger.info("sms_console_fallback", extra={"extra_data": {"to": to, "text": text}})
    return True
