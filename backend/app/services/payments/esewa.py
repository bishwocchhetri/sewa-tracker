"""eSewa ePay v2 sandbox/live adapter (server-side verification)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any

import httpx

from app.core.config import settings
from app.models import Payment, Request
from app.services.payments.base import PaymentGateway, PaymentInit, PaymentVerification


def _hmac_sha256_b64(secret: str, message: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


class EsewaGateway(PaymentGateway):
    """eSewa ePay v2. Switch to live by setting ESEWA_* env vars and URLs."""

    name = "esewa"

    def create_payment(self, payment: Payment, request: Request, callback_url: str) -> PaymentInit:
        """Build the signed ePay v2 form fields to POST to eSewa."""
        total = f"{payment.amount:.0f}"
        product_code = settings.esewa_product_code
        signed_fields = "total_amount,transaction_uuid,product_code"
        message = f"total_amount={total},transaction_uuid={payment.transaction_id},product_code={product_code}"
        fields = {
            "amount": total,
            "tax_amount": "0",
            "total_amount": total,
            "transaction_uuid": payment.transaction_id,
            "product_code": product_code,
            "product_service_charge": "0",
            "product_delivery_charge": "0",
            "success_url": callback_url,
            "failure_url": callback_url,
            "signed_field_names": signed_fields,
            "signature": _hmac_sha256_b64(settings.esewa_secret_key, message),
        }
        return PaymentInit(
            gateway=self.name,
            method="POST_FORM",
            payment_url=settings.esewa_base_url,
            form_fields=fields,
            instructions_en="You will be redirected to eSewa to complete the payment.",
            instructions_ne="भुक्तानी पूरा गर्न तपाईंलाई eSewa मा पठाइनेछ।",
        )

    def verify_callback(self, payment: Payment, params: dict[str, Any]) -> PaymentVerification:
        """Decode eSewa's signed response, then confirm the status server-side."""
        raw: dict[str, Any] = {}
        data_param = params.get("data")
        if not data_param:
            return PaymentVerification(verified=False, raw={"error": "missing data parameter"})
        try:
            decoded = json.loads(base64.b64decode(str(data_param)).decode("utf-8"))
        except Exception:
            return PaymentVerification(verified=False, raw={"error": "invalid base64/json"})
        raw["callback"] = decoded
        signed_names = str(decoded.get("signed_field_names", "")).split(",")
        message = ",".join(f"{name}={decoded.get(name, '')}" for name in signed_names)
        expected = _hmac_sha256_b64(settings.esewa_secret_key, message)
        raw["signature_valid"] = hmac.compare_digest(str(decoded.get("signature", "")), expected)
        if not raw["signature_valid"]:
            return PaymentVerification(verified=False, raw=raw)
        if decoded.get("transaction_uuid") != payment.transaction_id:
            return PaymentVerification(verified=False, raw=raw)
        if str(decoded.get("status", "")).upper() != "COMPLETE":
            return PaymentVerification(verified=False, failed=True, raw=raw)
        try:
            response = httpx.get(
                settings.esewa_status_url,
                params={
                    "product_code": settings.esewa_product_code,
                    "total_amount": decoded.get("total_amount", f"{payment.amount:.0f}"),
                    "transaction_uuid": payment.transaction_id,
                },
                timeout=10.0,
            )
            status_payload = response.json()
            raw["status_check"] = status_payload
            if (
                str(status_payload.get("status", "")).upper() == "COMPLETE"
                and str(status_payload.get("transaction_uuid")) == payment.transaction_id
                and float(status_payload.get("total_amount", 0)) == float(payment.amount)
            ):
                return PaymentVerification(verified=True, gateway_ref=str(status_payload.get("transaction_code") or decoded.get("transaction_code") or ""), raw=raw)
        except Exception as exc:
            raw["status_check_error"] = str(exc)
        return PaymentVerification(verified=False, raw=raw)
