"""Khalti ePayment (KPG-2) sandbox/live adapter with server-side lookup."""
from __future__ import annotations

from typing import Any

import httpx

from app.core.config import settings
from app.core.errors import AppError
from app.models import Payment, Request
from app.services.payments.base import PaymentGateway, PaymentInit, PaymentVerification


class KhaltiGateway(PaymentGateway):
    """Khalti payment initiation + lookup. Set KHALTI_* env vars for live."""

    name = "khalti"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"key {settings.khalti_secret_key}", "Content-Type": "application/json"}

    def create_payment(self, payment: Payment, request: Request, callback_url: str) -> PaymentInit:
        """Initiate a Khalti payment and return the hosted checkout URL."""
        payload = {
            "return_url": callback_url,
            "website_url": settings.frontend_url,
            "amount": int(round(float(payment.amount) * 100)),
            "purchase_order_id": payment.transaction_id,
            "purchase_order_name": f"Sewa Tracker {request.tracking_code}",
            "customer_info": {
                "name": request.citizen.full_name_en if request.citizen else "Citizen",
                "email": request.citizen.email if request.citizen else "citizen@example.com",
                "phone": "9800000000",
            },
        }
        try:
            response = httpx.post(f"{settings.khalti_base_url}/epayment/initiate/", json=payload, headers=self._headers(), timeout=15.0)
            data = response.json()
        except Exception as exc:
            raise AppError(502, "Khalti is unavailable. Please try again or pay at the counter.", "GATEWAY_UNAVAILABLE") from exc
        if response.status_code >= 400 or not data.get("payment_url"):
            raise AppError(502, "Khalti rejected the payment request.", "GATEWAY_ERROR")
        return PaymentInit(
            gateway=self.name,
            method="REDIRECT",
            payment_url=str(data["payment_url"]),
            gateway_ref=str(data.get("pidx", "")),
            instructions_en="You will be redirected to Khalti to complete the payment.",
            instructions_ne="भुक्तानी पूरा गर्न तपाईंलाई Khalti मा पठाइनेछ।",
        )

    def verify_callback(self, payment: Payment, params: dict[str, Any]) -> PaymentVerification:
        """Look up the payment with Khalti's server API; never trust callback params alone."""
        pidx = str(params.get("pidx") or payment.gateway_ref or "")
        raw: dict[str, Any] = {"pidx": pidx}
        if not pidx:
            return PaymentVerification(verified=False, raw=raw)
        try:
            response = httpx.post(f"{settings.khalti_base_url}/epayment/lookup/", json={"pidx": pidx}, headers=self._headers(), timeout=15.0)
            data = response.json()
        except Exception as exc:
            raw["lookup_error"] = str(exc)
            return PaymentVerification(verified=False, raw=raw)
        raw["lookup"] = data
        expected_paisa = int(round(float(payment.amount) * 100))
        status = str(data.get("status", "")).lower()
        if status == "completed" and int(data.get("total_amount", 0)) == expected_paisa and str(data.get("purchase_order_id", payment.transaction_id)) == payment.transaction_id:
            return PaymentVerification(verified=True, gateway_ref=pidx, raw=raw)
        if status in ("expired", "user canceled", "user cancelled", "failed"):
            return PaymentVerification(verified=False, failed=True, gateway_ref=pidx, raw=raw)
        return PaymentVerification(verified=False, raw=raw)
