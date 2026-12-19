"""Workflow state machine: data-driven transitions, locking, history, audit.

The allowed edges for each service are stored in ``workflow_transitions``.
This module is the only place that changes ``requests.status``.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, forbidden, invalid_transition, not_found, validation_error
from app.models import Request, RequestNote, Service, StatusHistory, User, WorkflowTransition, utcnow
from app.services import notifications
from app.services.audit import audit
from app.services.certificates import generate_certificate
from app.services.sla import compute_due_date, municipality_holidays
from app.workers.queue import dispatch_task

logger = logging.getLogger(__name__)

STATUSES = (
    "DRAFT", "SUBMITTED", "PAYMENT_PENDING", "UNDER_REVIEW", "NEEDS_CORRECTION",
    "PENDING_APPROVAL", "APPROVED", "REJECTED", "READY_FOR_COLLECTION", "COMPLETED", "CANCELLED",
)
TERMINAL_STATUSES = frozenset({"REJECTED", "COMPLETED", "CANCELLED"})
EDITABLE_BY_CITIZEN = frozenset({"DRAFT", "NEEDS_CORRECTION"})
SAFE_BULK_TARGETS = frozenset({("SUBMITTED", "UNDER_REVIEW"), ("UNDER_REVIEW", "PENDING_APPROVAL")})

# Baseline transition table. Conditions map to the service flags:
#   always, requires_payment, no_payment, requires_officer, no_officer
DEFAULT_TRANSITIONS: tuple[dict[str, Any], ...] = (
    {"from": "DRAFT", "to": "SUBMITTED", "role": "citizen", "remarks": False, "label_en": "Submit request", "label_ne": "अनुरोध पेश गर्नुहोस्", "when": "no_payment"},
    {"from": "DRAFT", "to": "PAYMENT_PENDING", "role": "citizen", "remarks": False, "label_en": "Continue to payment", "label_ne": "भुक्तानीमा जानुहोस्", "when": "requires_payment"},
    {"from": "PAYMENT_PENDING", "to": "SUBMITTED", "role": "system", "remarks": False, "label_en": "Payment verified", "label_ne": "भुक्तानी प्रमाणित", "when": "requires_payment"},
    {"from": "SUBMITTED", "to": "UNDER_REVIEW", "role": "ward_clerk", "remarks": False, "label_en": "Start review", "label_ne": "समीक्षा सुरु गर्नुहोस्", "when": "always"},
    {"from": "UNDER_REVIEW", "to": "NEEDS_CORRECTION", "role": "ward_clerk", "remarks": True, "label_en": "Request correction", "label_ne": "सुधार माग गर्नुहोस्", "when": "always"},
    {"from": "NEEDS_CORRECTION", "to": "SUBMITTED", "role": "citizen", "remarks": False, "label_en": "Resubmit", "label_ne": "पुनः पेश गर्नुहोस्", "when": "always"},
    {"from": "UNDER_REVIEW", "to": "PENDING_APPROVAL", "role": "ward_clerk", "remarks": False, "label_en": "Forward to officer", "label_ne": "अधिकृतसमक्ष पठाउनुहोस्", "when": "requires_officer"},
    {"from": "UNDER_REVIEW", "to": "READY_FOR_COLLECTION", "role": "ward_clerk", "remarks": False, "label_en": "Approve and issue certificate", "label_ne": "स्वीकृत गरी प्रमाणपत्र जारी गर्नुहोस्", "when": "no_officer"},
    {"from": "PENDING_APPROVAL", "to": "APPROVED", "role": "ward_officer", "remarks": False, "label_en": "Approve", "label_ne": "स्वीकृत गर्नुहोस्", "when": "requires_officer"},
    {"from": "PENDING_APPROVAL", "to": "REJECTED", "role": "ward_officer", "remarks": True, "label_en": "Reject", "label_ne": "अस्वीकृत गर्नुहोस्", "when": "requires_officer"},
    {"from": "APPROVED", "to": "READY_FOR_COLLECTION", "role": "ward_officer", "remarks": False, "label_en": "Mark ready for collection", "label_ne": "संकलनका लागि तयार गर्नुहोस्", "when": "always"},
    {"from": "READY_FOR_COLLECTION", "to": "COMPLETED", "role": "ward_officer", "remarks": False, "label_en": "Complete", "label_ne": "सम्पन्न गर्नुहोस्", "when": "always"},
    {"from": "DRAFT", "to": "CANCELLED", "role": "citizen", "remarks": False, "label_en": "Cancel draft", "label_ne": "मस्यौदा रद्द गर्नुहोस्", "when": "always"},
    {"from": "SUBMITTED", "to": "CANCELLED", "role": "citizen", "remarks": False, "label_en": "Cancel request", "label_ne": "अनुरोध रद्द गर्नुहोस्", "when": "always"},
)


def _condition_applies(when: str, service: Service) -> bool:
    if when == "always":
        return True
    if when == "requires_payment":
        return bool(service.requires_payment)
    if when == "no_payment":
        return not bool(service.requires_payment)
    if when == "requires_officer":
        return bool(service.requires_officer_approval)
    if when == "no_officer":
        return not bool(service.requires_officer_approval)
    return False


def configure_service_transitions(db: Session, service: Service) -> None:
    """(Re)build the transition rows for a service version."""
    db.execute(delete(WorkflowTransition).where(WorkflowTransition.service_id == service.id))
    db.flush()
    for item in DEFAULT_TRANSITIONS:
        if not _condition_applies(item["when"], service):
            continue
        db.add(
            WorkflowTransition(
                service_id=service.id,
                from_status=item["from"],
                to_status=item["to"],
                allowed_role=item["role"],
                requires_remarks=bool(item["remarks"]),
                label_en=item["label_en"],
                label_ne=item["label_ne"],
                is_active=True,
            )
        )
    db.flush()


def get_allowed_transitions(db: Session, service_id: int, status: str, role: str) -> list[WorkflowTransition]:
    """Return active transitions available from ``status`` for a role."""
    return list(
        db.execute(
            select(WorkflowTransition).where(
                WorkflowTransition.service_id == service_id,
                WorkflowTransition.from_status == status,
                WorkflowTransition.allowed_role == role,
                WorkflowTransition.is_active.is_(True),
            ).order_by(WorkflowTransition.id)
        ).scalars().all()
    )


def _ensure_visible(req: Request | None, actor: User | None, system: bool) -> Request:
    if req is None:
        raise not_found("Request")
    if system:
        return req
    if actor is None:
        raise not_found("Request")
    if actor.role == "citizen":
        if req.citizen_id != actor.id:
            raise not_found("Request")
        return req
    if actor.role in ("ward_clerk", "ward_officer"):
        if actor.municipality_id != req.municipality_id or actor.ward_id != req.ward_id:
            raise not_found("Request")
        return req
    raise forbidden("Your role cannot change request status.")


def transition(
    db: Session,
    request_id: int,
    to_status: str,
    actor: User | None = None,
    *,
    remarks: str | None = None,
    system: bool = False,
) -> Request:
    """Apply one workflow transition atomically.

    Steps: lock row, verify scope/role/status/remarks, conditional UPDATE,
    insert status history, insert audit log, create citizen notification, issue
    certificate where needed, commit. Invalid edges raise HTTP 409 with code
    ``INVALID_TRANSITION``.
    """
    if to_status not in STATUSES:
        raise invalid_transition(f"Unknown status: {to_status}.")
    stmt = select(Request).where(Request.id == request_id).with_for_update()
    req = db.execute(stmt).scalar_one_or_none()
    req = _ensure_visible(req, actor, system)
    prev_status = req.status
    role = "system" if system else (actor.role if actor else "")
    edge = db.execute(
        select(WorkflowTransition).where(
            WorkflowTransition.service_id == req.service_id,
            WorkflowTransition.from_status == prev_status,
            WorkflowTransition.to_status == to_status,
            WorkflowTransition.allowed_role == role,
            WorkflowTransition.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if edge is None:
        raise invalid_transition(f"Cannot change status from {prev_status} to {to_status}.")
    clean_remarks = (remarks or "").strip()[:2000] or None
    if edge.requires_remarks and not clean_remarks:
        raise validation_error("Remarks are required for this transition.", {"remarks": "Remarks are required."})
    if prev_status in TERMINAL_STATUSES:
        raise invalid_transition(f"Request is already {prev_status}.")
    now = utcnow()
    values: dict[str, Any] = {"status": to_status, "updated_at": now}
    if to_status == "SUBMITTED" and req.submitted_at is None:
        values["submitted_at"] = now
        holidays = municipality_holidays(db, req.municipality_id)
        sla_days = int(req.service.sla_days or 3)
        values["due_date"] = compute_due_date(now, sla_days, holidays)
    if to_status == "COMPLETED":
        values["completed_at"] = now
    # Conditional UPDATE is a second guard in addition to SELECT ... FOR UPDATE;
    # it also gives race safety on SQLite, which ignores FOR UPDATE.
    result = db.execute(
        update(Request).where(Request.id == req.id, Request.status == prev_status).values(**values)
    )
    if result.rowcount != 1:
        db.rollback()
        raise invalid_transition("The request changed while you were working. Reload and try again.")
    for key, value in values.items():
        setattr(req, key, value)
    db.add(
        StatusHistory(
            request_id=req.id,
            from_status=prev_status,
            to_status=to_status,
            changed_by=actor.id if actor else None,
            remarks=clean_remarks,
            changed_at=now,
        )
    )
    audit(
        db,
        "request.transition",
        "request",
        req.id,
        user=actor,
        municipality_id=req.municipality_id,
        details={"from": prev_status, "to": to_status, "tracking_code": req.tracking_code, "remarks": clean_remarks},
    )
    notification = notifications.notify_status_change(db, req, to_status, clean_remarks)
    # Certificate generation: at APPROVED for the default workflow, and at
    # READY_FOR_COLLECTION for services that skip officer approval.
    if to_status in ("APPROVED", "READY_FOR_COLLECTION") and req.certificate is None:
        generate_certificate(db, req, actor)
    db.commit()
    db.refresh(req)
    try:
        dispatch_task("send_notification_email_task", notification_id=notification.id)
    except Exception:  # pragma: no cover - email failure must not fail the transition
        logger.exception("notification_dispatch_failed")
    return req


def claim_request(db: Session, request_id: int, actor: User) -> Request:
    """Assign a request to the calling ward clerk."""
    if actor.role != "ward_clerk":
        raise forbidden("Only ward clerks can claim requests.")
    req = db.execute(select(Request).where(Request.id == request_id).with_for_update()).scalar_one_or_none()
    req = _ensure_visible(req, actor, False)
    if req.status in TERMINAL_STATUSES or req.status == "DRAFT":
        raise conflict("This request cannot be claimed in its current status.", "INVALID_STATE")
    if req.assigned_to is not None and req.assigned_to != actor.id:
        raise conflict("This request is already assigned to another staff member.", "ALREADY_CLAIMED")
    req.assigned_to = actor.id
    req.updated_at = utcnow()
    audit(db, "request.claimed", "request", req.id, user=actor, municipality_id=req.municipality_id, details={"tracking_code": req.tracking_code})
    db.commit()
    db.refresh(req)
    return req


def bulk_transition(
    db: Session,
    request_ids: list[int],
    to_status: str,
    actor: User,
    remarks: str | None = None,
) -> list[dict[str, Any]]:
    """Apply a safe transition to many visible requests.

    Only ``SUBMITTED -> UNDER_REVIEW`` and ``UNDER_REVIEW -> PENDING_APPROVAL``
    are permitted, because these never need per-row remarks, payments or
    certificate generation. Each request is processed in its own transaction.
    """
    results: list[dict[str, Any]] = []
    for request_id in request_ids[:100]:
        req = db.execute(select(Request).where(Request.id == request_id)).scalar_one_or_none()
        try:
            req = _ensure_visible(req, actor, False)
        except AppError as exc:
            results.append({"id": request_id, "ok": False, "code": exc.code})
            continue
        if (req.status, to_status) not in SAFE_BULK_TARGETS:
            results.append({"id": request_id, "ok": False, "code": "INVALID_TRANSITION"})
            continue
        try:
            transition(db, req.id, to_status, actor, remarks=remarks)
            results.append({"id": req.id, "ok": True, "status": to_status, "tracking_code": req.tracking_code})
        except AppError as exc:
            db.rollback()
            results.append({"id": req.id, "ok": False, "code": exc.code, "detail": exc.detail})
    return results


def add_internal_note(db: Session, request_id: int, actor: User, body: str) -> RequestNote:
    """Add a staff-only note to a visible request."""
    req = db.execute(select(Request).where(Request.id == request_id)).scalar_one_or_none()
    req = _ensure_visible(req, actor, False)
    text = (body or "").strip()
    if not text:
        raise validation_error("Note cannot be empty.", {"body": "Note is required."})
    note = RequestNote(request_id=req.id, author_id=actor.id, body=text[:4000])
    db.add(note)
    audit(db, "request.note_added", "request", req.id, user=actor, municipality_id=req.municipality_id)
    db.commit()
    db.refresh(note)
    return note


def allowed_for_user(db: Session, req: Request, user: User | None) -> list[dict[str, object]]:
    """Return allowed next steps for the UI (system transitions are hidden)."""
    role = user.role if user else None
    if role in ("ward_clerk", "ward_officer"):
        rows = get_allowed_transitions(db, req.service_id, req.status, role)
    elif role == "citizen" and user is not None and req.citizen_id == user.id:
        rows = get_allowed_transitions(db, req.service_id, req.status, role)
    else:
        return []
    transitions = []
    for row in rows:
        if row.to_status == "PAYMENT_PENDING":
            transitions.append({"to": row.to_status, "label_en": row.label_en, "label_ne": row.label_ne, "requires_remarks": row.requires_remarks})
        elif row.to_status == "SUBMITTED" and req.status == "DRAFT":
            transitions.append({"to": row.to_status, "label_en": row.label_en, "label_ne": row.label_ne, "requires_remarks": row.requires_remarks})
        elif req.status != "DRAFT":
            transitions.append({"to": row.to_status, "label_en": row.label_en, "label_ne": row.label_ne, "requires_remarks": row.requires_remarks})
    return transitions
