"""Citizen request routes, notifications and payment callbacks."""
from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, Response, UploadFile, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.deps import CitizenUser, DbSession, get_current_user
from app.core.errors import AppError, not_found
from app.core.rate_limit import payment_ip_limit, upload_ip_limit
from app.models import Notification, Request as RequestModel, User
from app.schemas import FeedbackIn, PayIn, RequestCreateIn, RequestUpdateIn
from app.services import payments as payment_service
from app.services import requests as request_service
from app.services import storage
from app.services.audit import audit

router = APIRouter(prefix="/requests", tags=["requests"])
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])
payments_router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_request(payload: RequestCreateIn, db: DbSession, user: CitizenUser) -> dict[str, object]:
    """Create a draft request. Use ``copy_from_id`` to copy a rejected request."""
    req = request_service.create_request(
        db, user, service_id=payload.service_id, ward_id=payload.ward_id, copy_from_id=payload.copy_from_id
    )
    return request_service.serialize_request(db, req, user, detail=True)


@router.get("/mine")
def my_requests(
    db: DbSession,
    user: CitizenUser,
    status_filter: Annotated[str | None, Query(alias="status", max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, object]:
    """List the caller's requests with pagination."""
    return request_service.list_my_requests(db, user, status=status_filter, page=page, page_size=page_size)


@router.get("/{request_id}")
def get_request(request_id: int, db: DbSession, user: CitizenUser) -> dict[str, object]:
    """Return full detail for one of the caller's requests."""
    req = request_service.get_owned_request(db, request_id, user)
    return request_service.serialize_request(db, req, user, detail=True)


@router.put("/{request_id}")
def update_request(request_id: int, payload: RequestUpdateIn, db: DbSession, user: CitizenUser) -> dict[str, object]:
    """Autosave form data for a DRAFT or NEEDS_CORRECTION request."""
    req = request_service.get_owned_request(db, request_id, user)
    req = request_service.update_request_form(db, req, user, payload.form_data)
    return request_service.serialize_request(db, req, user, detail=True)


@router.post("/{request_id}/documents", status_code=status.HTTP_201_CREATED, dependencies=[Depends(upload_ip_limit)])
async def upload_document(
    request_id: int,
    db: DbSession,
    user: CitizenUser,
    doc_type: Annotated[str, Form(max_length=80)],
    file: Annotated[UploadFile, File()],
) -> dict[str, object]:
    """Upload one supporting document (PDF/JPG/PNG, max 5 MB)."""
    req = request_service.get_owned_request(db, request_id, user)
    doc = await request_service.add_document(db, req, user, doc_type, file)
    return {
        "id": doc.id,
        "doc_type": doc.doc_type,
        "original_filename": doc.original_filename,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "scan_status": doc.scan_status,
        "verified": doc.verified,
        "uploaded_at": doc.uploaded_at,
        "detail": (
            "The file failed the virus scan and was deleted. Please upload a clean file."
            if doc.scan_status == "infected"
            else "File uploaded."
        ),
        "code": "FILE_INFECTED" if doc.scan_status == "infected" else "OK",
    }


@router.delete("/{request_id}/documents/{doc_id}")
def delete_document(request_id: int, doc_id: int, db: DbSession, user: CitizenUser) -> dict[str, str]:
    """Delete an uploaded document while the request is editable."""
    req = request_service.get_owned_request(db, request_id, user)
    request_service.delete_document(db, req, user, doc_id)
    return {"detail": "Document deleted.", "code": "OK"}


@router.post("/{request_id}/submit")
def submit_request(
    request_id: int,
    db: DbSession,
    user: CitizenUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> JSONResponse:
    """Validate and submit a request. Supports the Idempotency-Key header."""
    req = request_service.get_owned_request(db, request_id, user)
    endpoint = f"submit:{request_id}"
    existing = payment_service.get_idempotent(db, user.id, endpoint, idempotency_key)
    if existing is not None:
        return JSONResponse(content=jsonable_encoder(existing.response_json), status_code=existing.status_code, headers={"Idempotent-Replayed": "true"})
    req = request_service.submit_request(db, req, user)
    payload = request_service.serialize_request(db, req, user, detail=True)
    payment_service.save_idempotent(db, user.id, endpoint, idempotency_key, payload, 200)
    return JSONResponse(content=jsonable_encoder(payload), status_code=200)


@router.post("/{request_id}/cancel")
def cancel_request(request_id: int, db: DbSession, user: CitizenUser) -> dict[str, object]:
    """Cancel a DRAFT or SUBMITTED request."""
    req = request_service.get_owned_request(db, request_id, user)
    req = request_service.cancel_request(db, req, user)
    return request_service.serialize_request(db, req, user, detail=True)


@router.get("/{request_id}/history")
def request_history(request_id: int, db: DbSession, user: CitizenUser) -> dict[str, object]:
    """Return the status timeline for the caller's request."""
    req = request_service.get_owned_request(db, request_id, user)
    items = request_service.serialize_history(req)
    return {"items": items, "total": len(items)}


@router.get("/{request_id}/documents/{doc_id}/download")
def download_document(request_id: int, doc_id: int, db: DbSession, user: CitizenUser) -> Response:
    """Download an uploaded document as an attachment."""
    req = request_service.get_owned_request(db, request_id, user)
    doc, data = request_service.download_document(db, req, doc_id, user)
    filename = doc.original_filename.replace('"', "")
    headers = {
        "Content-Disposition": f"attachment; filename=\"document.{doc.mime_type.split('/')[-1]}\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content=data, media_type=doc.mime_type, headers=headers)


@router.get("/{request_id}/certificate")
def download_certificate(request_id: int, db: DbSession, user: CitizenUser) -> Response:
    """Download the issued certificate PDF for the caller's request."""
    req = request_service.get_owned_request(db, request_id, user)
    cert = req.certificate
    if cert is None:
        raise not_found("Certificate")
    try:
        data = storage.storage.read(cert.pdf_path)
    except Exception:
        raise not_found("Certificate") from None
    audit(db, "certificate.downloaded", "certificate", cert.id, user=user, municipality_id=req.municipality_id, details={"request_id": req.id, "certificate_no": cert.certificate_no})
    db.commit()
    headers = {
        "Content-Disposition": f'attachment; filename="{cert.certificate_no}.pdf"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content=data, media_type="application/pdf", headers=headers)


@router.post("/{request_id}/pay", dependencies=[Depends(payment_ip_limit)])
def pay_request(
    request_id: int,
    payload: PayIn,
    db: DbSession,
    user: CitizenUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> JSONResponse:
    """Start a payment for a PAYMENT_PENDING request. Supports Idempotency-Key."""
    req = request_service.get_owned_request(db, request_id, user)
    endpoint = f"pay:{request_id}"
    existing = payment_service.get_idempotent(db, user.id, endpoint, idempotency_key)
    if existing is not None:
        return JSONResponse(content=jsonable_encoder(existing.response_json), status_code=existing.status_code, headers={"Idempotent-Replayed": "true"})
    result = payment_service.initiate_payment(db, req, user, payload.gateway)
    payment_service.save_idempotent(db, user.id, endpoint, idempotency_key, result, 200)
    return JSONResponse(content=jsonable_encoder(result), status_code=200)


@router.post("/{request_id}/feedback", status_code=status.HTTP_201_CREATED)
def feedback(request_id: int, payload: FeedbackIn, db: DbSession, user: CitizenUser) -> dict[str, object]:
    """Submit feedback once for a COMPLETED request."""
    req = request_service.get_owned_request(db, request_id, user)
    fb = request_service.submit_feedback(db, req, user, payload.rating, payload.comment)
    return {"detail": "Thank you for your feedback.", "code": "OK", "feedback": {"id": fb.id, "rating": fb.rating, "comment": fb.comment, "created_at": fb.created_at}}


# ------------------------------------------------------------------ notifications
@notifications_router.get("")
def list_notifications(
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, object]:
    """List the signed-in user's in-app notifications, newest first."""
    total = int(db.execute(select(func.count(Notification.id)).where(Notification.user_id == user.id)).scalar_one())
    rows = db.execute(
        select(Notification).where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    items = []
    for n in rows:
        req = db.get(RequestModel, n.request_id) if n.request_id else None
        items.append(
            {
                "id": n.id,
                "request_id": n.request_id,
                "tracking_code": req.tracking_code if req else None,
                "message_en": n.message_en,
                "message_ne": n.message_ne,
                "channel": n.channel,
                "is_read": n.is_read,
                "sent_at": n.sent_at,
                "created_at": n.created_at,
            }
        )
    unread = int(db.execute(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.is_read.is_(False))).scalar_one())
    return {"items": items, "total": total, "page": page, "page_size": page_size, "unread": unread}


@notifications_router.patch("/{notification_id}/read")
def mark_notification_read(notification_id: int, db: DbSession, user: Annotated[User, Depends(get_current_user)]) -> dict[str, object]:
    """Mark one of the caller's notifications as read."""
    row = db.execute(select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)).scalar_one_or_none()
    if row is None:
        raise not_found("Notification")
    row.is_read = True
    db.commit()
    return {"detail": "Notification marked as read.", "code": "OK", "id": row.id, "is_read": True}


@notifications_router.post("/read-all")
def mark_all_notifications_read(db: DbSession, user: Annotated[User, Depends(get_current_user)]) -> dict[str, object]:
    """Mark all of the caller's notifications as read."""
    result = db.execute(update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False)).values(is_read=True))
    db.commit()
    return {"detail": "All notifications marked as read.", "code": "OK", "updated": int(result.rowcount or 0)}


# ------------------------------------------------------------------ payment callback
@payments_router.get("/{payment_id}/callback", dependencies=[Depends(payment_ip_limit)])
def payment_callback(payment_id: int, request: Request, db: DbSession) -> Response:
    """Gateway callback. It always verifies the payment server-side.

    Browser redirects (``redirect=1``) go back to the request page; direct
    calls receive JSON. Replays are idempotent.
    """
    params = dict(request.query_params)
    wants_redirect = params.get("redirect") in ("1", "true", "yes")
    try:
        result = payment_service.handle_callback(db, payment_id, params)
    except AppError:
        if wants_redirect:
            return RedirectResponse(f"{settings.frontend_url.rstrip('/')}/payments/result?status=failed", status_code=status.HTTP_303_SEE_OTHER)
        raise
    if wants_redirect:
        q = "success" if result["status"] == "COMPLETED" else "failed"
        return RedirectResponse(f"{settings.frontend_url.rstrip('/')}/payments/result?status={q}&request_id={result['request_id']}", status_code=status.HTTP_303_SEE_OTHER)
    return JSONResponse(content=jsonable_encoder(result), status_code=200)
