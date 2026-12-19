"""Manual cash-at-counter payment adapter. A staff member confirms receipt."""
from __future__ import annotations

from typing import Any

from app.models import Payment, Request
from app.services.payments.base import PaymentGateway, PaymentInit, PaymentVerification


class ManualGateway(PaymentGateway):
    """Cash payment at the ward office. No online callback is accepted."""

    name = "manual"

    def create_payment(self, payment: Payment, request: Request, callback_url: str) -> PaymentInit:
        """Tell the citizen to pay at the counter and keep the payment pending."""
        return PaymentInit(
            gateway=self.name,
            method="COUNTER",
            payment_url="",
            instructions_en="Pay the fee in cash at the ward office counter. A staff member will confirm your payment, then your request is submitted automatically.",
            instructions_ne="वडा कार्यालयको काउन्टरमा नगदमा शुल्क तिर्नुहोस्। कर्मचारीले भुक्तानी पुष्टि गरेपछि तपाईंको अनुरोध स्वतः पेश हुनेछ।",
        )

    def verify_callback(self, payment: Payment, params: dict[str, Any]) -> PaymentVerification:
        """Manual payments have no online callback; always reject them."""
        return PaymentVerification(verified=False, raw={"error": "manual payment cannot be verified online"})
