"""Fake payment gateway for tests and local demos. Never enable in production."""
from __future__ import annotations

import hashlib
import hmac
from typing import Any
from urllib.parse import urlencode

from app.core.config import settings
from app.models import Payment, Request
from app.services.payments.base import PaymentGateway, PaymentInit, PaymentVerification


class FakeGateway(PaymentGateway):
    """Deterministic signed gateway that completes without external calls."""

    name = "fake"

    def _sign(self, transaction_id: str, status: str) -> str:
        message = f"{transaction_id}:{status}".encode()
        return hmac.new(settings.fake_gateway_secret.encode(), message, hashlib.sha256).hexdigest()[:32]

    def create_payment(self, payment: Payment, request: Request, callback_url: str) -> PaymentInit:
        """Return a signed callback URL that simulates a successful payment."""
        status = "COMPLETE"
        return PaymentInit(
            gateway=self.name,
            method="GET",
            payment_url="",
            form_fields={"txn": payment.transaction_id, "status": status, "sig": self._sign(payment.transaction_id, status)},
            instructions_en="Test gateway: payment is confirmed automatically.",
            instructions_ne="परीक्षण गेटवे: भुक्तानी स्वतः प्रमाणित हुन्छ।",
        )

    def verify_callback(self, payment: Payment, params: dict[str, Any]) -> PaymentVerification:
        """Verify the HMAC signature and transaction id before accepting a callback."""
        txn = str(params.get("txn", ""))
        status = str(params.get("status", "")).upper()
        signature = str(params.get("sig", ""))
        expected = self._sign(payment.transaction_id, status)
        raw = {"txn": txn, "status": status, "signature_valid": False}
        if txn != payment.transaction_id or not hmac.compare_digest(signature, expected):
            return PaymentVerification(verified=False, raw=raw)
        raw["signature_valid"] = True
        if status == "COMPLETE":
            return PaymentVerification(verified=True, gateway_ref=f"FAKE-{txn}", raw=raw)
        return PaymentVerification(verified=False, failed=True, gateway_ref=f"FAKE-{txn}", raw=raw)


def build_fake_callback_url(payment_id: int, transaction_id: str, status: str = "COMPLETE", callback_base: str | None = None) -> str:
    """Build a signed fake callback URL (used by tests, demos and the adapter)."""
    base = callback_base or f"{settings.public_url.rstrip('/')}/api/v1/payments/{payment_id}/callback"
    gateway = FakeGateway()
    query = urlencode({"txn": transaction_id, "status": status, "sig": gateway._sign(transaction_id, status), "redirect": "1"})
    return f"{base}?{query}"
