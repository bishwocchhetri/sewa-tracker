"""Request lifecycle and query services.

Routers stay thin: everything here checks ownership, tenant and ward scope.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import UploadFile
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import mask_value
from app.core.errors import AppError, bad_request, conflict, not_found, validation_error
from app.core.security import as_utc
from app.models import (
    Feedback,
    Payment,
    Request,
    RequestDocument,
    Service,
    ServiceWard,
    User,
    Ward,
    utcnow,
)
from app.services import forms, notifications, sla, storage, tracking, workflow
from app.services.audit import audit
from app.utils.bs_date import bs_to_ad_from_str, nepal_day_range
from app.workers.queue import dispatch_task

STAFF_ROLES = ("ward_clerk", "ward_officer")
SORT_FIELDS = {
    "created_at": Request.created_at,
    "submitted_at": Request.submitted_at,
    "due_date": Request.due_date,
    "updated_at": Request.updated_at,
    "status": Request.status,
    "tracking_code": Request.tracking_code,
}
SEARCH_NAME_KEYS = ("child_name_en", "child_name_ne", "applicant_full_name_en", "applicant_full_name_ne")


# ------------------------------------------------------------------ scoping helpers
def _is_staff(viewer: User) -> bool:
    return viewer.role in (*STAFF_ROLES, "municipality_admin")


def scope_condition(viewer: User) -> Any:
    """Return an SQL condition limiting requests to what ``viewer`` may see."""
    if viewer.role == "citizen":
        return and_(Request.citizen_id == viewer.id, Request.municipality_id == viewer.municipality_id)
    if viewer.role in STAFF_ROLES:
        return and_(
            Request.municipality_id == viewer.municipality_id,
            Request.ward_id == viewer.ward_id,
            Request.status != "DRAFT",
        )
    if viewer.role == "municipality_admin":
        return and_(Request.municipality_id == viewer.municipality_id, Request.status != "DRAFT")
    return Request.id == -1


def get_visible_request(db: Session, request_id: int, viewer: User, *, lock: bool = False) -> Request:
    """Load a request only if it is visible to the viewer; otherwise raise 404."""
    stmt = select(Request).where(Request.id == request_id, scope_condition(viewer))
    if lock:
        stmt = stmt.with_for_update()
    req = db.execute(stmt).scalar_one_or_none()
    if req is None:
        raise not_found("Request")
    return req


def get_owned_request(db: Session, request_id: int, citizen: User) -> Request:
    """Load a request owned by the citizen; otherwise raise 404."""
    req = db.execute(
        select(Request).where(
            Request.id == request_id, Request.citizen_id == citizen.id, Request.municipality_id == citizen.municipality_id
        )
    ).scalar_one_or_none()
    if req is None:
        raise not_found("Request")
    return req


def applicant_name_from_data(schema: dict[str, Any], data: dict[str, Any]) -> str:
    """Pick the most relevant applicant/child name from form data."""
    for key in SEARCH_NAME_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for entry in forms.readable_entries(schema, data, "en"):
        if entry["value"]:
            return entry["value"]
    return ""


# ------------------------------------------------------------------ serialization
def _payment_summary(payment: Payment) -> dict[str, Any]:
    return {
        "id": payment.id,
        "amount": float(payment.amount),
        "gateway": payment.gateway,
        "status": payment.status,
        "transaction_id": payment.transaction_id,
        "verified_at": payment.verified_at,
        "created_at": payment.created_at,
    }


def _document_summary(doc: RequestDocument) -> dict[str, Any]:
    return {
        "id": doc.id,
        "doc_type": doc.doc_type,
        "original_filename": doc.original_filename,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "scan_status": doc.scan_status,
        "verified": doc.verified,
        "verified_by": doc.verified_by,
        "verified_at": doc.verified_at,
        "uploaded_at": doc.uploaded_at,
    }


def serialize_request(
    db: Session,
    req: Request,
    viewer: User,
    *,
    detail: bool = False,
    reveal_sensitive: bool = False,
    commit_audit: bool = True,
) -> dict[str, Any]:
    """Serialize a request for its owner or scoped staff.

    Staff see sensitive form values masked unless they explicitly request a
    reveal; each reveal is written to the audit log.
    """
    service = req.service
    schema = service.form_schema or {}
    is_owner = viewer.role == "citizen"
    is_staff_viewer = _is_staff(viewer)
    revealed = forms.reveal_form_data(schema, req.form_data or {})
    if is_staff_viewer and reveal_sensitive:
        shown = revealed
        audit(
            db, "request.sensitive_viewed", "request", req.id, user=viewer,
            municipality_id=req.municipality_id, details={"tracking_code": req.tracking_code},
        )
        if commit_audit:
            db.commit()
    elif is_owner:
        shown = revealed
    else:
        shown = forms.masked_form_data(schema, revealed)
    applicant_name = applicant_name_from_data(schema, shown) or applicant_name_from_data(schema, revealed)
    citizen = req.citizen
    phone_plain = ""
    if citizen and citizen.phone:
        from app.core.encryption import decrypt_value

        phone_plain = decrypt_value(citizen.phone)
    if is_staff_viewer and not reveal_sensitive:
        phone_display = mask_value(phone_plain)
    else:
        phone_display = phone_plain
    now = utcnow()
    remaining = sla.remaining_seconds(req, now)
    certificate = req.certificate
    base: dict[str, Any] = {
        "id": req.id,
        "tracking_code": req.tracking_code,
        "status": req.status,
        "service_version": req.service_version,
        "service": {
            "id": service.id,
            "code": service.code,
            "version": service.version,
            "name_en": service.name_en,
            "name_ne": service.name_ne,
            "category": service.category,
            "sla_days": service.sla_days,
            "fee_amount": float(service.fee_amount),
            "requires_payment": service.requires_payment,
            "requires_officer_approval": service.requires_officer_approval,
            "is_verified": service.is_verified,
        },
        "municipality": {
            "id": req.municipality.id,
            "name_en": req.municipality.name_en,
            "name_ne": req.municipality.name_ne,
        },
        "ward": {
            "id": req.ward.id,
            "ward_number": req.ward.ward_number,
            "name_en": req.ward.name_en,
            "name_ne": req.ward.name_ne,
        },
        "applicant": {
            "id": citizen.id if citizen else None,
            "name": applicant_name,
            "full_name_en": citizen.full_name_en if citizen else "",
            "full_name_ne": citizen.full_name_ne if citizen else "",
            "email": citizen.email if citizen else "",
            "phone": phone_display,
        },
        "assigned_to": req.assigned_to,
        "assigned_to_name": req.assignee.full_name_en if req.assignee else None,
        "submitted_at": req.submitted_at,
        "due_date": req.due_date,
        "remaining_seconds": remaining,
        "is_overdue": sla.is_overdue(req, now),
        "completed_at": req.completed_at,
        "created_at": req.created_at,
        "updated_at": req.updated_at,
        "certificate": (
            {
                "id": certificate.id,
                "certificate_no": certificate.certificate_no,
                "verification_code": certificate.verification_code,
                "issued_at": certificate.issued_at,
                "revoked_at": certificate.revoked_at,
            }
            if certificate
            else None
        ),
        "feedback": {"rating": req.feedback.rating, "comment": req.feedback.comment} if req.feedback else None,
        "latest_payment": _payment_summary(req.payments[-1]) if req.payments else None,
        "can_pay": req.status == "PAYMENT_PENDING" and is_owner,
        "can_edit": req.status in workflow.EDITABLE_BY_CITIZEN and is_owner,
        "can_cancel": is_owner and req.status in ("DRAFT", "SUBMITTED"),
        "can_feedback": is_owner and req.status == "COMPLETED" and req.feedback is None,
    }
    if detail:
        base.update(
            {
                "form_data": shown,
                "form_schema": schema,
                "required_documents": service.required_documents or [],
                "documents": [_document_summary(d) for d in req.documents],
                "history": serialize_history(req),
                "payments": [_payment_summary(p) for p in req.payments],
                "notes": (
                    [
                        {
                            "id": n.id,
                            "body": n.body,
                            "author_id": n.author_id,
                            "author_name": next((u.full_name_en for u in [db.get(User, n.author_id)] if u), "") if n.author_id else "",
                            "created_at": n.created_at,
                        }
                        for n in req.notes
                    ]
                    if is_staff_viewer
                    else []
                ),
                "allowed_transitions": workflow.allowed_for_user(db, req, viewer) if (is_owner or is_staff_viewer) else [],
                "sensitive_revealed": bool(reveal_sensitive and is_staff_viewer),
                "applicant": {**base["applicant"], "phone": phone_display},
            }
        )
    return base


def serialize_history(req: Request) -> list[dict[str, Any]]:
    """Return the status timeline; internal staff notes are never included."""
    return [
        {
            "id": h.id,
            "from_status": h.from_status,
            "to_status": h.to_status,
            "remarks": h.remarks,
            "changed_by": h.changed_by,
            "changed_at": h.changed_at,
        }
        for h in req.history
    ]


# ------------------------------------------------------------------ citizen operations
def _validate_ward_and_service(db: Session, municipality_id: int, service_id: int, ward_id: int) -> tuple[Service, Ward]:
    service = db.execute(
        select(Service).where(
            Service.id == service_id, Service.municipality_id == municipality_id, Service.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if service is None:
        raise not_found("Service")
    ward = db.execute(
        select(Ward).where(Ward.id == ward_id, Ward.municipality_id == municipality_id, Ward.is_active.is_(True))
    ).scalar_one_or_none()
    if ward is None:
        raise not_found("Ward")
    link = db.execute(
        select(ServiceWard).where(ServiceWard.service_id == service.id, ServiceWard.ward_id == ward.id)
    ).scalar_one_or_none()
    if link is None:
        raise bad_request("This service is not offered in the selected ward.", "SERVICE_NOT_IN_WARD")
    return service, ward


def create_request(
    db: Session,
    citizen: User,
    *,
    service_id: int | None = None,
    ward_id: int | None = None,
    copy_from_id: int | None = None,
) -> Request:
    """Create a DRAFT request and generate its tracking code."""
    if citizen.municipality_id is None:
        raise bad_request("Your account is not attached to a municipality.", "NO_MUNICIPALITY")
    form_data: dict[str, Any] = {}
    source_service_code: str | None = None
    if copy_from_id is not None:
        old = get_owned_request(db, copy_from_id, citizen)
        if old.status != "REJECTED":
            raise conflict("Only a rejected request can be copied into a new request.", "COPY_NOT_ALLOWED")
        source_service_code = old.service.code
        latest = db.execute(
            select(Service).where(
                Service.municipality_id == citizen.municipality_id,
                Service.code == source_service_code,
                Service.is_active.is_(True),
            ).order_by(Service.version.desc()).limit(1)
        ).scalar_one_or_none()
        if latest is None:
            raise not_found("Service")
        service = latest
        ward_candidate = ward_id or old.ward_id
        try:
            service, ward = _validate_ward_and_service(db, citizen.municipality_id, service.id, ward_candidate)
        except AppError:
            raise bad_request("The service is no longer offered in this ward.", "SERVICE_NOT_IN_WARD") from None
        old_fields = forms.reveal_form_data(old.service.form_schema or {}, old.form_data or {})
        source_service_code = old.service.code
        allowed_old = {f["key"] for f in (old.service.form_schema or {}).get("fields", [])}
        candidate = {k: v for k, v in old_fields.items() if k in allowed_old}
        new_keys = {f["key"] for f in (service.form_schema or {}).get("fields", [])}
        filtered = {k: v for k, v in candidate.items() if k in new_keys}
        clean = forms.validate_form_data(service.form_schema or {}, filtered, require_required=False)
        form_data = forms.protect_form_data(service.form_schema or {}, clean)
    else:
        if service_id is None or ward_id is None:
            raise validation_error("service_id and ward_id are required.", {"service_id": "Required"})
        service, ward = _validate_ward_and_service(db, citizen.municipality_id, service_id, ward_id)
    code = tracking.generate_tracking_code(db, ward)
    req = Request(
        municipality_id=citizen.municipality_id,
        tracking_code=code,
        citizen_id=citizen.id,
        service_id=service.id,
        service_version=service.version,
        ward_id=ward.id,
        status="DRAFT",
        form_data=form_data,
    )
    db.add(req)
    db.flush()
    audit(
        db, "request.created", "request", req.id, user=citizen, municipality_id=citizen.municipality_id,
        details={"tracking_code": code, "service_id": service.id, "ward_id": ward.id, "copied_from": copy_from_id},
    )
    notifications.create_notification(
        db, user_id=citizen.id, request_id=req.id,
        message_en=f"Draft {code} for {service.name_en} was created.",
        message_ne=f"{service.name_ne} का लागि मस्यौदा {code} सिर्जना गरियो।",
    )
    db.commit()
    db.refresh(req)
    return req


def update_request_form(db: Session, req: Request, citizen: User, form_data: dict[str, Any]) -> Request:
    """Validate and save form data for a DRAFT or NEEDS_CORRECTION request."""
    if req.citizen_id != citizen.id:
        raise not_found("Request")
    if req.status not in workflow.EDITABLE_BY_CITIZEN:
        raise conflict("This request can no longer be edited.", "REQUEST_NOT_EDITABLE")
    schema = req.service.form_schema or {}
    clean = forms.validate_form_data(schema, form_data, require_required=False)
    req.form_data = forms.protect_form_data(schema, clean)
    req.updated_at = utcnow()
    db.flush()
    audit(db, "request.updated", "request", req.id, user=citizen, municipality_id=req.municipality_id, details={"tracking_code": req.tracking_code})
    db.commit()
    db.refresh(req)
    return req


def submit_request(db: Session, req: Request, citizen: User) -> Request:
    """Validate the complete form and documents, then move the request forward."""
    if req.citizen_id != citizen.id:
        raise not_found("Request")
    if req.status not in ("DRAFT", "NEEDS_CORRECTION"):
        raise conflict("This request cannot be submitted in its current status.", "ALREADY_SUBMITTED")
    service = req.service
    schema = service.form_schema or {}
    fields = forms.reveal_form_data(schema, req.form_data or {})
    clean_docs = {d.doc_type for d in req.documents if d.scan_status == "clean"}
    pending_docs = {d.doc_type for d in req.documents if d.scan_status == "pending"}
    full = forms.validate_form_data(schema, fields, require_required=True, uploaded_doc_types=clean_docs)
    # A required file must not be "pending" when nothing clean exists for it.
    required_file_keys = {
        f["key"] for f in schema.get("fields", []) if f.get("type") == "file" and f.get("required")
    }
    for doc in service.required_documents or []:
        if doc.get("required", True):
            required_file_keys.add(doc["key"])
    missing_docs = sorted(k for k in required_file_keys if k not in clean_docs and k not in pending_docs)
    if missing_docs:
        raise validation_error(
            "Required documents are missing.",
            {key: "Please upload the required file." for key in missing_docs},
        )
    missing_pending = sorted(k for k in required_file_keys if k in pending_docs and k not in clean_docs)
    if missing_pending:
        raise conflict("Some documents are still being scanned. Try again in a moment.", "DOCUMENTS_PENDING_SCAN")
    normalized = forms.validate_form_data(schema, full, require_required=True, uploaded_doc_types=clean_docs)
    req.form_data = forms.protect_form_data(schema, normalized)
    req.updated_at = utcnow()
    db.flush()
    if req.status == "DRAFT":
        target = "PAYMENT_PENDING" if service.requires_payment else "SUBMITTED"
    else:
        target = "SUBMITTED"
    return workflow.transition(db, req.id, target, citizen, remarks=None)


def cancel_request(db: Session, req: Request, citizen: User) -> Request:
    """Cancel a DRAFT or SUBMITTED request."""
    if req.citizen_id != citizen.id:
        raise not_found("Request")
    return workflow.transition(db, req.id, "CANCELLED", citizen, remarks="Cancelled by citizen")


def allowed_doc_types(req: Request) -> dict[str, str]:
    """Return valid upload doc_type keys mapped to labels."""
    service = req.service
    result: dict[str, str] = {}
    for doc in service.required_documents or []:
        result[str(doc["key"])] = str(doc.get("label_en") or doc["key"])
    for field in (service.form_schema or {}).get("fields", []):
        if field.get("type") == "file":
            result.setdefault(str(field["key"]), str(field.get("label_en") or field["key"]))
    return result


async def add_document(db: Session, req: Request, citizen: User, doc_type: str, upload: UploadFile) -> RequestDocument:
    """Validate, sanitize, store and queue a scan for an uploaded document."""
    if req.citizen_id != citizen.id:
        raise not_found("Request")
    if req.status not in workflow.EDITABLE_BY_CITIZEN:
        raise conflict("Documents can only be changed while the request is editable.", "REQUEST_NOT_EDITABLE")
    doc_types = allowed_doc_types(req)
    if doc_type not in doc_types:
        raise validation_error("Unknown document type.", {"doc_type": "Not a required document for this service."})
    existing_count = db.execute(select(func.count(RequestDocument.id)).where(RequestDocument.request_id == req.id)).scalar_one()
    if existing_count >= settings.max_files_per_request:
        raise conflict("A request can have at most 10 files.", "TOO_MANY_FILES")
    data = await upload.read(settings.max_upload_bytes + 1)
    clean, mime, extension, safe_name = storage.sanitize_upload(upload.filename or "upload", data)
    stored = storage.store_upload(req.municipality_id, req.id, clean, mime, extension)
    doc = RequestDocument(
        request_id=req.id,
        doc_type=doc_type,
        original_filename=safe_name,
        stored_filename=stored.stored_filename,
        storage_key=stored.storage_key,
        mime_type=stored.mime_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        scan_status="pending",
    )
    db.add(doc)
    db.flush()
    audit(db, "document.uploaded", "request_document", doc.id, user=citizen, municipality_id=req.municipality_id, details={"request_id": req.id, "doc_type": doc_type, "size_bytes": stored.size_bytes})
    db.commit()
    dispatch_task("scan_document_task", document_id=doc.id)
    db.refresh(doc)
    return doc


def delete_document(db: Session, req: Request, citizen: User, doc_id: int) -> None:
    """Delete an uploaded document while the request is editable."""
    if req.citizen_id != citizen.id:
        raise not_found("Request")
    if req.status not in workflow.EDITABLE_BY_CITIZEN:
        raise conflict("Documents can only be changed while the request is editable.", "REQUEST_NOT_EDITABLE")
    doc = db.execute(select(RequestDocument).where(RequestDocument.id == doc_id, RequestDocument.request_id == req.id)).scalar_one_or_none()
    if doc is None:
        raise not_found("Document")
    storage.storage.delete(doc.storage_key)
    audit(db, "document.deleted", "request_document", doc.id, user=citizen, municipality_id=req.municipality_id, details={"request_id": req.id})
    db.delete(doc)
    db.commit()


def download_document(db: Session, req: Request, doc_id: int, viewer: User) -> tuple[RequestDocument, bytes]:
    """Return document metadata and bytes to an authorized viewer."""
    doc = db.execute(select(RequestDocument).where(RequestDocument.id == doc_id, RequestDocument.request_id == req.id)).scalar_one_or_none()
    if doc is None:
        raise not_found("Document")
    if doc.scan_status == "infected" or not storage.storage.exists(doc.storage_key):
        raise not_found("Document")
    try:
        data = storage.storage.read(doc.storage_key)
    except Exception:
        raise not_found("Document") from None
    audit(db, "document.downloaded", "request_document", doc.id, user=viewer, municipality_id=req.municipality_id, details={"request_id": req.id, "doc_type": doc.doc_type})
    db.commit()
    return doc, data


def verify_document(db: Session, doc_id: int, actor: User, verified: bool) -> RequestDocument:
    """Staff marks a scanned document as verified or unverified."""
    doc = db.get(RequestDocument, doc_id)
    if doc is None:
        raise not_found("Document")
    req = db.get(Request, doc.request_id)
    if req is None:
        raise not_found("Document")
    get_visible_request(db, req.id, actor)
    if doc.scan_status != "clean":
        raise conflict("Only clean, scanned documents can be verified.", "DOCUMENT_NOT_CLEAN")
    if req.status in ("DRAFT", "CANCELLED"):
        raise conflict("Documents cannot be verified in this status.", "INVALID_STATE")
    doc.verified = verified
    doc.verified_by = actor.id if verified else None
    doc.verified_at = utcnow() if verified else None
    audit(db, "document.verified" if verified else "document.unverified", "request_document", doc.id, user=actor, municipality_id=req.municipality_id, details={"request_id": req.id})
    db.commit()
    db.refresh(doc)
    return doc


def submit_feedback(db: Session, req: Request, citizen: User, rating: int, comment: str) -> Feedback:
    """Store feedback once for a COMPLETED request."""
    if req.citizen_id != citizen.id:
        raise not_found("Request")
    if req.status != "COMPLETED":
        raise conflict("Feedback is available only after completion.", "FEEDBACK_NOT_OPEN")
    if req.feedback is not None:
        raise conflict("Feedback has already been submitted.", "FEEDBACK_ALREADY_GIVEN")
    feedback = Feedback(request_id=req.id, rating=rating, comment=(comment or "").strip()[:2000] or None)
    db.add(feedback)
    audit(db, "feedback.submitted", "feedback", None, user=citizen, municipality_id=req.municipality_id, details={"request_id": req.id, "rating": rating})
    db.commit()
    db.refresh(feedback)
    db.refresh(req)
    return feedback


# ------------------------------------------------------------------ listing and search
def list_my_requests(db: Session, citizen: User, *, status: str | None, page: int, page_size: int) -> dict[str, Any]:
    """Paginated request list for the logged-in citizen."""
    conditions = [Request.citizen_id == citizen.id, Request.municipality_id == citizen.municipality_id]
    if status:
        wanted = [s.strip().upper() for s in status.split(",") if s.strip()]
        invalid = [s for s in wanted if s not in workflow.STATUSES]
        if invalid:
            raise bad_request("Unknown status filter.", "INVALID_FILTER")
        conditions.append(Request.status.in_(wanted))
    total = int(db.execute(select(func.count(Request.id)).where(*conditions)).scalar_one())
    rows = db.execute(
        select(Request).where(*conditions).order_by(Request.created_at.desc(), Request.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return {"items": [serialize_request(db, r, citizen) for r in rows], "total": total, "page": page, "page_size": page_size}


def _staff_filters(
    viewer: User,
    *,
    status: str | None = None,
    service_id: int | None = None,
    ward_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    overdue: bool | None = None,
    assigned: str | None = None,
    search: str | None = None,
) -> list[Any]:
    conditions: list[Any] = [Request.municipality_id == viewer.municipality_id]
    if viewer.role in STAFF_ROLES:
        conditions.append(Request.ward_id == viewer.ward_id)
    elif ward_id is not None:
        conditions.append(Request.ward_id == ward_id)
    # DRAFT requests are private to the citizen.
    conditions.append(Request.status != "DRAFT")
    if status:
        wanted = [s.strip().upper() for s in status.split(",") if s.strip()]
        invalid = [s for s in wanted if s not in workflow.STATUSES]
        if invalid:
            raise bad_request("Unknown status filter.", "INVALID_FILTER")
        conditions.append(Request.status.in_(wanted))
    if service_id is not None:
        conditions.append(Request.service_id == service_id)
    if date_from is not None or date_to is not None:
        start, end = nepal_day_range(date_from, date_to)
        if start is not None:
            conditions.append(Request.created_at >= start)
        if end is not None:
            conditions.append(Request.created_at < end)
    if overdue:
        conditions.append(
            and_(
                Request.due_date.is_not(None),
                Request.due_date < utcnow(),
                Request.status.in_(list(sla.ACTIVE_SLA_STATUSES)),
            )
        )
    if assigned:
        if assigned == "me":
            conditions.append(Request.assigned_to == viewer.id)
        elif assigned == "unassigned":
            conditions.append(Request.assigned_to.is_(None))
        elif assigned.isdigit():
            conditions.append(Request.assigned_to == int(assigned))
    if search:
        term = f"%{search.strip().lower()}%"
        name_clauses = [
            func.lower(cast(Request.form_data[key].as_string(), String)).like(term) for key in SEARCH_NAME_KEYS
        ]
        conditions.append(or_(func.lower(Request.tracking_code).like(term), *name_clauses))
    return conditions


def parse_date_filter(value: str | None, bs_value: str | None) -> date | None:
    """Parse an AD ISO date or a BS date string into an AD date."""
    if bs_value:
        try:
            return bs_to_ad_from_str(bs_value)
        except ValueError as exc:
            raise validation_error("Invalid BS date filter.", {"date": str(exc)}) from None
    if value:
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise validation_error("Dates must be in YYYY-MM-DD format.", {"date": str(exc)}) from None
    return None


def list_staff_requests(
    db: Session,
    viewer: User,
    *,
    status: str | None = None,
    service_id: int | None = None,
    ward_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    overdue: bool | None = None,
    assigned: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "due_date",
    sort_dir: str = "asc",
) -> dict[str, Any]:
    """Filtered, sorted, paginated staff queue."""
    conditions = _staff_filters(
        viewer, status=status, service_id=service_id, ward_id=ward_id, date_from=date_from, date_to=date_to,
        overdue=overdue, assigned=assigned, search=search,
    )
    total = int(db.execute(select(func.count(Request.id)).where(*conditions)).scalar_one())
    column = SORT_FIELDS.get(sort_by, Request.due_date)
    order = column.asc() if sort_dir.lower() != "desc" else column.desc()
    if sort_by in ("due_date", "submitted_at"):
        order = order.nulls_last()
    rows = db.execute(
        select(Request).where(*conditions).order_by(order, Request.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return {
        "items": [serialize_request(db, r, viewer) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "sort_by": sort_by,
        "sort_dir": sort_dir.lower(),
    }


def export_rows(
    db: Session,
    viewer: User,
    *,
    status: str | None = None,
    service_id: int | None = None,
    ward_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    overdue: bool | None = None,
    assigned: str | None = None,
    search: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    """Return flat rows for CSV export of the staff queue."""
    conditions = _staff_filters(
        viewer, status=status, service_id=service_id, ward_id=ward_id, date_from=date_from, date_to=date_to,
        overdue=overdue, assigned=assigned, search=search,
    )
    rows = db.execute(select(Request).where(*conditions).order_by(Request.created_at.desc()).limit(limit)).scalars().all()
    result: list[dict[str, Any]] = []
    for req in rows:
        result.append(
            {
                "tracking_code": req.tracking_code,
                "status": req.status,
                "service_en": req.service.name_en,
                "service_ne": req.service.name_ne,
                "service_version": req.service_version,
                "ward": req.ward.ward_number,
                "applicant": applicant_name_from_data(req.service.form_schema or {}, req.form_data or {}),
                "assigned_to": req.assignee.full_name_en if req.assignee else "",
                "submitted_at": req.submitted_at.isoformat() if req.submitted_at else "",
                "due_date": req.due_date.isoformat() if req.due_date else "",
                "completed_at": req.completed_at.isoformat() if req.completed_at else "",
                "created_at": req.created_at.isoformat() if req.created_at else "",
                "is_overdue": "yes" if sla.is_overdue(req) else "no",
                "certificate_no": req.certificate.certificate_no if req.certificate else "",
            }
        )
    return result


# ------------------------------------------------------------------ dashboard stats
def dashboard_stats(db: Session, viewer: User) -> dict[str, Any]:
    """Aggregate statistics for the staff dashboard."""
    conditions = _staff_filters(viewer)
    now = utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today_start + timedelta(days=1)
    status_rows = db.execute(
        select(Request.status, func.count(Request.id)).where(*conditions).group_by(Request.status)
    ).all()
    by_status = {status: int(count) for status, count in status_rows}
    active_statuses = list(sla.ACTIVE_SLA_STATUSES)
    overdue_conds = conditions + [
        Request.due_date.is_not(None), Request.due_date < now, Request.status.in_(active_statuses)
    ]
    overdue_count = int(db.execute(select(func.count(Request.id)).where(*overdue_conds)).scalar_one())
    due_today = int(
        db.execute(
            select(func.count(Request.id)).where(
                *conditions, Request.status.in_(active_statuses), Request.due_date >= now, Request.due_date < tomorrow
            )
        ).scalar_one()
    )
    completed = db.execute(
        select(Request.submitted_at, Request.completed_at).where(
            *conditions, Request.status == "COMPLETED", Request.submitted_at.is_not(None), Request.completed_at.is_not(None)
        )
    ).all()
    durations = []
    for submitted, done in completed:
        s = as_utc(submitted)
        c = as_utc(done)
        if s and c:
            durations.append(max(0.0, (c - s).total_seconds() / 3600.0))
    avg_hours = round(sum(durations) / len(durations), 2) if durations else 0.0
    service_rows = db.execute(
        select(Service.name_en, Service.name_ne, func.count(Request.id))
        .join(Service, Service.id == Request.service_id)
        .where(*conditions).group_by(Service.name_en, Service.name_ne).order_by(func.count(Request.id).desc()).limit(10)
    ).all()
    by_service = [{"name_en": en, "name_ne": ne, "count": int(count)} for en, ne, count in service_rows]
    # 8-week trend, bucketed in Python to stay portable between SQLite and PostgreSQL.
    since = now - timedelta(weeks=8)
    created_rows = db.execute(select(Request.created_at).where(*conditions, Request.created_at >= since)).scalars().all()
    buckets: dict[str, int] = {}
    for week_index in range(7, -1, -1):
        start = (now - timedelta(weeks=week_index)).date() - timedelta(days=(now - timedelta(weeks=week_index)).weekday())
        buckets[start.isoformat()] = 0
    keys = sorted(buckets.keys())
    for created in created_rows:
        created_utc = as_utc(created)
        if created_utc is None:
            continue
        start = created_utc.date() - timedelta(days=created_utc.weekday())
        key = start.isoformat()
        if key in buckets:
            buckets[key] += 1
        elif key < keys[0]:
            buckets[keys[0]] += 1
    trend = [{"week_start": k, "count": buckets[k]} for k in keys]
    overdue_rows = db.execute(
        select(Request).where(*overdue_conds).order_by(Request.due_date.asc()).limit(10)
    ).scalars().all()
    return {
        "cards": {
            "new": by_status.get("SUBMITTED", 0),
            "in_review": by_status.get("UNDER_REVIEW", 0) + by_status.get("PENDING_APPROVAL", 0),
            "pending_approval": by_status.get("PENDING_APPROVAL", 0),
            "needs_correction": by_status.get("NEEDS_CORRECTION", 0),
            "ready": by_status.get("READY_FOR_COLLECTION", 0),
            "overdue": overdue_count,
            "due_today": due_today,
            "avg_processing_hours": avg_hours,
            "total": int(sum(by_status.values())),
        },
        "by_status": [{"status": s, "count": by_status.get(s, 0)} for s in workflow.STATUSES if by_status.get(s, 0)],
        "by_service": by_service,
        "trend": trend,
        "overdue_list": [serialize_request(db, r, viewer) for r in overdue_rows],
    }


def history_for_request(req: Request) -> list[dict[str, Any]]:
    """Public/staff timeline list."""
    return serialize_history(req)
