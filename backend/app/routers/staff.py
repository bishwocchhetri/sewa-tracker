"""Staff routes: queue, review, transitions, documents, dashboard and export."""
from __future__ import annotations

import csv
import io
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core.deps import AnyStaffUser, DbSession, WardStaffUser
from app.core.errors import forbidden, not_found
from app.schemas import (
    BulkTransitionIn,
    NoteIn,
    RevokeCertificateIn,
    TransitionIn,
    VerifyDocumentIn,
)
from app.services import certificates as certificate_service
from app.services import notifications, payments as payment_service, requests as request_service, storage, workflow
from app.services.audit import audit
from app.workers.queue import dispatch_task

router = APIRouter(prefix="/staff", tags=["staff"])


@router.get("/requests")
def staff_queue(
    db: DbSession,
    user: AnyStaffUser,
    status_filter: Annotated[str | None, Query(alias="status", max_length=300)] = None,
    service_id: Annotated[int | None, Query(gt=0)] = None,
    ward_id: Annotated[int | None, Query(gt=0)] = None,
    date_from: str | None = None,
    date_to: str | None = None,
    date_from_bs: str | None = None,
    date_to_bs: str | None = None,
    overdue: bool | None = None,
    assigned_to: str | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    sort_by: str = "due_date",
    sort_dir: str = "asc",
) -> dict[str, object]:
    """Filtered, sorted, paginated queue scoped to the caller's municipality and ward."""
    start = request_service.parse_date_filter(date_from, date_from_bs)
    end = request_service.parse_date_filter(date_to, date_to_bs)
    return request_service.list_staff_requests(
        db, user, status=status_filter, service_id=service_id, ward_id=ward_id, date_from=start, date_to=end,
        overdue=overdue, assigned=assigned_to, search=search, page=page, page_size=page_size,
        sort_by=sort_by, sort_dir=sort_dir,
    )


@router.get("/requests/export")
def export_requests(
    db: DbSession,
    user: AnyStaffUser,
    status_filter: Annotated[str | None, Query(alias="status", max_length=300)] = None,
    service_id: Annotated[int | None, Query(gt=0)] = None,
    ward_id: Annotated[int | None, Query(gt=0)] = None,
    date_from: str | None = None,
    date_to: str | None = None,
    date_from_bs: str | None = None,
    date_to_bs: str | None = None,
    overdue: bool | None = None,
    assigned_to: str | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
) -> Response:
    """Export the filtered queue as a UTF-8 CSV file."""
    start = request_service.parse_date_filter(date_from, date_from_bs)
    end = request_service.parse_date_filter(date_to, date_to_bs)
    rows = request_service.export_rows(
        db, user, status=status_filter, service_id=service_id, ward_id=ward_id, date_from=start, date_to=end,
        overdue=overdue, assigned=assigned_to, search=search,
    )
    columns = [
        "tracking_code", "status", "service_en", "service_ne", "service_version", "ward", "applicant",
        "assigned_to", "submitted_at", "due_date", "completed_at", "created_at", "is_overdue", "certificate_no",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    audit(db, "requests.exported", "request", None, user=user, details={"rows": len(rows), "format": "csv"})
    db.commit()
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sewa-requests.csv"', "Cache-Control": "no-store"},
    )


@router.get("/requests/{request_id}")
def staff_request_detail(
    request_id: int,
    db: DbSession,
    user: AnyStaffUser,
    reveal_sensitive: bool = False,
) -> dict[str, object]:
    """Request detail for staff. Sensitive values stay masked unless reveal is requested."""
    req = request_service.get_visible_request(db, request_id, user)
    return request_service.serialize_request(db, req, user, detail=True, reveal_sensitive=reveal_sensitive)


@router.post("/requests/{request_id}/claim")
def claim(request_id: int, db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Claim a request for the calling ward clerk."""
    req = workflow.claim_request(db, request_id, user)
    return request_service.serialize_request(db, req, user, detail=True)


@router.post("/requests/{request_id}/transition")
def transition(request_id: int, payload: TransitionIn, db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Apply one workflow transition (validated by the service transition table)."""
    workflow.transition(db, request_id, payload.to_status, user, remarks=payload.remarks)
    req = request_service.get_visible_request(db, request_id, user)
    return request_service.serialize_request(db, req, user, detail=True)


@router.post("/requests/bulk-transition")
def bulk_transition(payload: BulkTransitionIn, db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Apply a safe transition (start review or forward to officer) to many requests."""
    results = workflow.bulk_transition(db, payload.request_ids, payload.to_status, user, remarks=payload.remarks)
    return {"results": results, "succeeded": sum(1 for r in results if r["ok"]), "failed": sum(1 for r in results if not r["ok"])}


@router.post("/requests/{request_id}/notes")
def add_note(request_id: int, payload: NoteIn, db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Add an internal staff-only note."""
    note = workflow.add_internal_note(db, request_id, user, payload.body)
    return {"id": note.id, "body": note.body, "author_id": note.author_id, "created_at": note.created_at}


@router.patch("/documents/{doc_id}/verify")
def verify_document(doc_id: int, payload: VerifyDocumentIn, db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Mark a clean document as verified or unverified."""
    doc = request_service.verify_document(db, doc_id, user, payload.verified)
    return {"id": doc.id, "verified": doc.verified, "verified_by": doc.verified_by, "verified_at": doc.verified_at}


@router.get("/requests/{request_id}/documents/{doc_id}/download")
def staff_download_document(request_id: int, doc_id: int, db: DbSession, user: AnyStaffUser) -> Response:
    """Download a document for a request visible to the staff member."""
    req = request_service.get_visible_request(db, request_id, user)
    doc, data = request_service.download_document(db, req, doc_id, user)
    from urllib.parse import quote

    filename = doc.original_filename.replace('"', "")
    headers = {
        "Content-Disposition": f"attachment; filename=\"document.{doc.mime_type.split('/')[-1]}\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content=data, media_type=doc.mime_type, headers=headers)


@router.get("/requests/{request_id}/certificate")
def staff_download_certificate(request_id: int, db: DbSession, user: AnyStaffUser) -> Response:
    """Download the certificate for a visible request."""
    req = request_service.get_visible_request(db, request_id, user)
    cert = req.certificate
    if cert is None:
        raise not_found("Certificate")
    try:
        data = storage.storage.read(cert.pdf_path)
    except Exception:
        raise not_found("Certificate") from None
    audit(db, "certificate.downloaded", "certificate", cert.id, user=user, municipality_id=req.municipality_id, details={"request_id": req.id})
    db.commit()
    return Response(
        content=data, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{cert.certificate_no}.pdf"', "Cache-Control": "no-store"},
    )


@router.post("/requests/{request_id}/certificate/revoke")
def revoke_certificate(request_id: int, payload: RevokeCertificateIn, db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Revoke an issued certificate (ward officer or municipality admin)."""
    if user.role not in ("ward_officer", "municipality_admin"):
        raise forbidden("Only a ward officer or municipality admin can revoke a certificate.")
    req = request_service.get_visible_request(db, request_id, user)
    cert = req.certificate
    if cert is None:
        raise not_found("Certificate")
    certificate_service.revoke_certificate(db, cert, user, payload.reason)
    notification = notifications.create_notification(
        db, user_id=req.citizen_id, request_id=req.id,
        message_en=f"Certificate {cert.certificate_no} for request {req.tracking_code} has been revoked. Reason: {payload.reason}",
        message_ne=f"अनुरोध {req.tracking_code} को प्रमाणपत्र {cert.certificate_no} रद्द गरिएको छ। कारण: {payload.reason}",
    )
    db.commit()
    dispatch_task("send_notification_email_task", notification_id=notification.id)
    return {"id": cert.id, "certificate_no": cert.certificate_no, "revoked_at": cert.revoked_at, "revocation_reason": cert.revocation_reason}


@router.post("/payments/{payment_id}/confirm-manual")
def confirm_manual(payment_id: int, db: DbSession, user: WardStaffUser) -> dict[str, object]:
    """Confirm that a citizen paid cash at the counter and submit the request."""
    payment = payment_service.confirm_manual_payment(db, payment_id, user)
    return {"id": payment.id, "status": payment.status, "verified_at": payment.verified_at, "request_id": payment.request_id}


@router.get("/dashboard/stats")
def dashboard_stats(db: DbSession, user: AnyStaffUser) -> dict[str, object]:
    """Cards, status/service charts, weekly trend and overdue list for the dashboard."""
    return request_service.dashboard_stats(db, user)
