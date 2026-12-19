"""Payment adapters and payment lifecycle services."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, bad_request, conflict, not_found
from app.models import IdempotencyKey, Payment, Request, User, utcnow
from app.services import workflow
from app.services.audit import audit
from app.services.payments.base import PaymentGateway, PaymentInit, PaymentVerification
from app.services.payments.esewa import EsewaGateway
from app.services.payments.fake import FakeGateway, build_fake_callback_url
from app.services.payments.khalti import KhaltiGateway
from app.services.payments.manual import ManualGateway

GATEWAYS: dict[str, PaymentGateway] = {
    "fake": FakeGateway(),
    "manual": ManualGateway(),
    "esewa": EsewaGateway(),
    "khalti": KhaltiGateway(),
}


def get_gateway(name: str) -> PaymentGateway:
    """Return a gateway adapter by name."""
    gateway = GATEWAYS.get(name)
    if gateway is None:
        raise bad_request("Unknown payment gateway.", "UNKNOWN_GATEWAY")
    return gateway


def available_gateways() -> list[str]:
    """Return gateway names allowed in the current environment."""
    names = ["manual", "esewa", "khalti"]
    if not settings.is_production:
        names.insert(0, "fake")
    return names


def _callback_url(payment: Payment) -> str:
    return f"{settings.public_url.rstrip('/')}/api/v1/payments/{payment.id}/callback?redirect=1"


def initiate_payment(db: Session, request: Request, actor: User, gateway_name: str) -> dict[str, Any]:
    """Start a payment for a PAYMENT_PENDING request owned by the citizen."""
    if request.citizen_id != actor.id:
        raise not_found("Request")
    if gateway_name not in available_gateways():
        raise bad_request("This payment gateway is not available.", "GATEWAY_NOT_AVAILABLE")
    if request.status != "PAYMENT_PENDING":
        raise conflict("This request is not waiting for payment.", "PAYMENT_NOT_DUE")
    service = request.service
    if not service.requires_payment or float(service.fee_amount) <= 0:
        raise conflict("This service does not require payment.", "PAYMENT_NOT_REQUIRED")
    gateway = get_gateway(gateway_name)
    payment = Payment(
        request_id=request.id,
        amount=service.fee_amount,
        gateway=gateway_name,
        transaction_id=f"ST-{request.id}-{uuid.uuid4().hex[:16].upper()}",
        status="INITIATED",
        raw_response={},
    )
    db.add(payment)
    db.flush()
    init: PaymentInit = gateway.create_payment(payment, request, _callback_url(payment))
    if init.gateway_ref:
        payment.gateway_ref = init.gateway_ref
    payment.raw_response = {"init": {"gateway": gateway_name, "method": init.method, "payment_url": init.payment_url}}
    audit(db, "payment.initiated", "payment", payment.id, user=actor, municipality_id=request.municipality_id, details={"request_id": request.id, "gateway": gateway_name, "amount": str(payment.amount)})
    db.commit()
    payload: dict[str, Any] = {
        "payment_id": payment.id,
        "request_id": request.id,
        "gateway": gateway_name,
        "amount": float(payment.amount),
        "currency": "NPR",
        "status": payment.status,
        "transaction_id": payment.transaction_id,
        "method": init.method,
        "payment_url": init.payment_url,
        "form_fields": init.form_fields,
        "instructions_en": init.instructions_en,
        "instructions_ne": init.instructions_ne,
    }
    if gateway_name == "fake":
        payload["payment_url"] = build_fake_callback_url(payment.id, payment.transaction_id)
        payload["method"] = "REDIRECT"
    return payload


def _payment_result(payment: Payment, idempotent: bool = False) -> dict[str, Any]:
    return {
        "payment_id": payment.id,
        "request_id": payment.request_id,
        "gateway": payment.gateway,
        "status": payment.status,
        "idempotent": idempotent,
        "verified_at": payment.verified_at.isoformat() if payment.verified_at else None,
    }


def handle_callback(db: Session, payment_id: int, params: dict[str, Any]) -> dict[str, Any]:
    """Verify a gateway callback server-side and advance the request.

    Idempotent: a replayed valid callback for a completed payment returns the
    completed result without changing anything.
    """
    payment = db.execute(select(Payment).where(Payment.id == payment_id).with_for_update()).scalar_one_or_none()
    if payment is None:
        raise not_found("Payment")
    if payment.gateway == "manual":
        raise bad_request("Manual payments cannot be verified online.", "MANUAL_PAYMENT")
    gateway = get_gateway(payment.gateway)
    result: PaymentVerification = gateway.verify_callback(payment, params)
    if not result.verified:
        if result.failed:
            if payment.status == "COMPLETED":
                return _payment_result(payment, idempotent=True)
            payment.status = "FAILED"
            payment.gateway_ref = result.gateway_ref or payment.gateway_ref
            payment.raw_response = {**(payment.raw_response or {}), "verification": result.raw}
            failed_request = db.get(Request, payment.request_id)
            audit(db, "payment.failed", "payment", payment.id, municipality_id=(failed_request.municipality_id if failed_request else None), details={"gateway": payment.gateway})
            db.commit()
            return _payment_result(payment)
        raise AppError(400, "Payment verification failed.", "PAYMENT_VERIFICATION_FAILED")
    if payment.status == "COMPLETED":
        return _payment_result(payment, idempotent=True)
    request = db.execute(select(Request).where(Request.id == payment.request_id).with_for_update()).scalar_one_or_none()
    if request is None:
        raise not_found("Request")
    payment.status = "COMPLETED"
    payment.gateway_ref = result.gateway_ref or payment.gateway_ref
    payment.raw_response = {**(payment.raw_response or {}), "verification": result.raw}
    payment.verified_at = utcnow()
    db.flush()
    audit(db, "payment.completed", "payment", payment.id, municipality_id=request.municipality_id, details={"request_id": request.id, "gateway": payment.gateway, "amount": str(payment.amount)})
    if request.status == "PAYMENT_PENDING":
        workflow.transition(db, request.id, "SUBMITTED", None, system=True, remarks="Payment verified")
    else:
        db.commit()
    db.refresh(payment)
    return _payment_result(payment)


def confirm_manual_payment(db: Session, payment_id: int, actor: User) -> Payment:
    """Mark a manual (cash) payment as received and submit the request."""
    payment = db.execute(select(Payment).where(Payment.id == payment_id).with_for_update()).scalar_one_or_none()
    if payment is None:
        raise not_found("Payment")
    request = db.execute(select(Request).where(Request.id == payment.request_id)).scalar_one_or_none()
    if request is None:
        raise not_found("Request")
    workflow._ensure_visible(request, actor, False)  # noqa: SLF001 - shared scope guard
    if payment.gateway != "manual":
        raise bad_request("Only manual payments can be confirmed at the counter.", "NOT_MANUAL_PAYMENT")
    if payment.status == "COMPLETED":
        return payment
    payment.status = "COMPLETED"
    payment.verified_at = utcnow()
    payment.raw_response = {**(payment.raw_response or {}), "confirmed_by": actor.id, "method": "cash_at_counter"}
    payment.gateway_ref = f"MANUAL-{actor.id}-{payment.id}"
    db.flush()
    audit(db, "payment.manual_confirmed", "payment", payment.id, user=actor, municipality_id=request.municipality_id, details={"request_id": request.id, "amount": str(payment.amount)})
    if request.status == "PAYMENT_PENDING":
        workflow.transition(db, request.id, "SUBMITTED", None, system=True, remarks="Cash payment confirmed at counter")
    else:
        db.commit()
    db.refresh(payment)
    return payment


def get_idempotent(db: Session, user_id: int, endpoint: str, key: str | None) -> IdempotencyKey | None:
    """Return a stored idempotent response for this user/endpoint/key."""
    if not key:
        return None
    return db.execute(
        select(IdempotencyKey).where(
            IdempotencyKey.user_id == user_id, IdempotencyKey.endpoint == endpoint, IdempotencyKey.key == key
        )
    ).scalar_one_or_none()


def save_idempotent(db: Session, user_id: int, endpoint: str, key: str | None, response: dict[str, Any], status_code: int = 200) -> None:
    """Store an idempotent response (no-op without a key)."""
    if not key:
        return
    db.add(IdempotencyKey(user_id=user_id, endpoint=endpoint, key=key[:128], response_json=response, status_code=status_code))
    db.commit()


__all__ = [
    "GATEWAYS",
    "available_gateways",
    "confirm_manual_payment",
    "get_gateway",
    "get_idempotent",
    "handle_callback",
    "initiate_payment",
    "save_idempotent",
]
