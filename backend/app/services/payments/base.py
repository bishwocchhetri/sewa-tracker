"""Payment gateway interface and result types."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.models import Payment, Request


@dataclass
class PaymentInit:
    """Result of starting a payment at a gateway."""

    gateway: str
    method: str = "GET"
    payment_url: str = ""
    form_fields: dict[str, str] = field(default_factory=dict)
    instructions_en: str = ""
    instructions_ne: str = ""
    gateway_ref: str | None = None


@dataclass
class PaymentVerification:
    """Result of server-side verification of a gateway callback."""

    verified: bool
    failed: bool = False
    gateway_ref: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class PaymentGateway(ABC):
    """Interface every payment adapter implements."""

    name: str = "base"

    @abstractmethod
    def create_payment(self, payment: Payment, request: Request, callback_url: str) -> PaymentInit:
        """Start a payment and return redirect information."""

    @abstractmethod
    def verify_callback(self, payment: Payment, params: dict[str, Any]) -> PaymentVerification:
        """Verify a callback server-side. Never trust client-provided status."""

    async def confirm_manual(self, payment: Payment, actor_id: int) -> PaymentVerification:  # pragma: no cover
        """Optional hook for manual confirmation."""
        return PaymentVerification(verified=False)
