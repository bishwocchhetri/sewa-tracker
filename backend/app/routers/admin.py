"""Municipality admin routes: services, templates, wards, staff, holidays, branding, reports."""
from __future__ import annotations

import csv
import io
import json
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.deps import AdminUser, DbSession
from app.core.errors import AppError, bad_request, conflict, not_found, validation_error
from app.core.rate_limit import upload_ip_limit
from app.models import (
    CertificateTemplate,
    Holiday,
    Municipality,
    NotificationTemplate,
    Request,
    Service,
    ServiceWard,
    User,
    Ward,
)
from app.schemas import (
    AdminResetPasswordIn,
    BrandingIn,
    FormSchemaIn,
    HolidayIn,
    NotificationTemplateIn,
    ServiceIn,
    TemplateIn,
    TemplatePreviewIn,
    UserInviteIn,
    UserUpdateIn,
    WardIn,
    WardUpdateIn,
)
from app.services import admin as admin_service
from app.services import auth as auth_service
from app.services import certificates as certificate_service
from app.services import notifications as notification_service
from app.services import requests as request_service
from app.services import storage
from app.services.audit import audit
from app.utils.bs_date import bs_to_ad_from_str

router = APIRouter(prefix="/admin", tags=["admin"])


# ------------------------------------------------------------------ services
@router.get("/services")
def list_services(db: DbSession, admin: AdminUser, include_inactive: bool = False) -> dict[str, object]:
    """List the latest version of each service in the admin's municipality."""
    rows = db.execute(
        select(Service).where(Service.municipality_id == admin.municipality_id).order_by(Service.code, Service.version.desc())
    ).scalars().all()
    latest: dict[str, Service] = {}
    for service in rows:
        if service.code not in latest:
            latest[service.code] = service
    items = [admin_service.serialize_admin_service(db, s) for s in latest.values() if include_inactive or s.is_active]
    items.sort(key=lambda s: (s["category"], s["name_en"]))
    return {"items": items, "total": len(items)}


@router.post("/services", status_code=201)
def create_service(payload: ServiceIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Create a new service (version 1) with its form schema and transition table."""
    service = admin_service.create_service(db, admin, payload.model_dump())
    return admin_service.serialize_admin_service(db, service)


@router.get("/services/{service_id}")
def get_service(service_id: int, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Return a service version with its transition table."""
    service = db.execute(select(Service).where(Service.id == service_id, Service.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if service is None:
        raise not_found("Service")
    return admin_service.serialize_admin_service(db, service)


@router.patch("/services/{service_id}")
def update_service(service_id: int, payload: ServiceIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Edit a service. A new version is created; existing requests keep their version."""
    service = admin_service.update_service(db, admin, service_id, payload.model_dump())
    return admin_service.serialize_admin_service(db, service)


@router.put("/services/{service_id}/form-schema")
def update_form_schema(service_id: int, payload: FormSchemaIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Replace the form schema by creating a new service version."""
    service = admin_service.update_form_schema(db, admin, service_id, payload.form_schema)
    return admin_service.serialize_admin_service(db, service)


@router.post("/services/{service_id}/deactivate")
def deactivate_service(service_id: int, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Soft-delete a service so citizens can no longer start new requests."""
    service = admin_service.set_service_active(db, admin, service_id, False)
    return admin_service.serialize_admin_service(db, service)


@router.post("/services/{service_id}/activate")
def activate_service(service_id: int, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Reactivate the latest version of a service."""
    service = admin_service.set_service_active(db, admin, service_id, True)
    return admin_service.serialize_admin_service(db, service)


@router.delete("/services/{service_id}")
def delete_service(service_id: int, db: DbSession, admin: AdminUser) -> dict[str, str]:
    """Soft-delete a service (same as deactivate)."""
    admin_service.set_service_active(db, admin, service_id, False)
    return {"detail": "Service deactivated.", "code": "OK"}


# ------------------------------------------------------------------ certificate templates
@router.get("/certificate-templates")
def list_templates(db: DbSession, admin: AdminUser) -> dict[str, object]:
    """List certificate templates for the municipality."""
    rows = db.execute(
        select(CertificateTemplate).where(CertificateTemplate.municipality_id == admin.municipality_id).order_by(CertificateTemplate.name)
    ).scalars().all()
    items = [{"id": t.id, "name": t.name, "html_template": t.html_template, "created_at": t.created_at, "updated_at": t.updated_at} for t in rows]
    return {"items": items, "total": len(items)}


@router.post("/certificate-templates", status_code=201)
def create_template(payload: TemplateIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Create a certificate template."""
    template = CertificateTemplate(municipality_id=admin.municipality_id, name=payload.name, html_template=payload.html_template)
    db.add(template)
    db.flush()
    audit(db, "certificate_template.created", "certificate_template", template.id, user=admin, details={"name": template.name})
    db.commit()
    db.refresh(template)
    return {"id": template.id, "name": template.name, "html_template": template.html_template, "created_at": template.created_at, "updated_at": template.updated_at}


@router.post("/certificate-templates/preview")
def preview_template(payload: TemplatePreviewIn, db: DbSession, admin: AdminUser) -> dict[str, str]:
    """Render an unsaved template with fake sample data (no PDF generated)."""
    municipality = db.get(Municipality, admin.municipality_id)
    if municipality is None:
        raise not_found("Municipality")
    service = None
    if payload.service_id:
        service = db.execute(select(Service).where(Service.id == payload.service_id, Service.municipality_id == municipality.id)).scalar_one_or_none()
        if service is None:
            raise not_found("Service")
    ward = None
    if payload.ward_id:
        ward = db.execute(select(Ward).where(Ward.id == payload.ward_id, Ward.municipality_id == municipality.id)).scalar_one_or_none()
        if ward is None:
            raise not_found("Ward")
    if ward is None:
        ward = db.execute(select(Ward).where(Ward.municipality_id == municipality.id).order_by(Ward.ward_number).limit(1)).scalar_one_or_none()
    context = certificate_service.preview_context(municipality, service, ward)
    try:
        html = certificate_service.render_html(payload.html_template, context)
    except Exception as exc:
        raise validation_error("Template could not be rendered.", {"html_template": str(exc)[:300]}) from None
    return {"html": html}


@router.get("/certificate-templates/{template_id}")
def get_template(template_id: int, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Return one certificate template."""
    template = db.execute(select(CertificateTemplate).where(CertificateTemplate.id == template_id, CertificateTemplate.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if template is None:
        raise not_found("Certificate template")
    return {"id": template.id, "name": template.name, "html_template": template.html_template, "created_at": template.created_at, "updated_at": template.updated_at}


@router.put("/certificate-templates/{template_id}")
def update_template(template_id: int, payload: TemplateIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Update a certificate template."""
    template = db.execute(select(CertificateTemplate).where(CertificateTemplate.id == template_id, CertificateTemplate.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if template is None:
        raise not_found("Certificate template")
    template.name = payload.name
    template.html_template = payload.html_template
    audit(db, "certificate_template.updated", "certificate_template", template.id, user=admin, details={"name": template.name})
    db.commit()
    db.refresh(template)
    return {"id": template.id, "name": template.name, "html_template": template.html_template, "created_at": template.created_at, "updated_at": template.updated_at}


@router.delete("/certificate-templates/{template_id}")
def delete_template(template_id: int, db: DbSession, admin: AdminUser) -> dict[str, str]:
    """Delete an unused certificate template."""
    template = db.execute(select(CertificateTemplate).where(CertificateTemplate.id == template_id, CertificateTemplate.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if template is None:
        raise not_found("Certificate template")
    used = db.execute(select(Service.id).where(Service.certificate_template_id == template.id, Service.is_active.is_(True))).first()
    if used:
        raise conflict("This template is used by an active service. Assign another template first.", "TEMPLATE_IN_USE")
    audit(db, "certificate_template.deleted", "certificate_template", template.id, user=admin, details={"name": template.name})
    db.delete(template)
    db.commit()
    return {"detail": "Template deleted.", "code": "OK"}


# ------------------------------------------------------------------ wards
@router.get("/wards")
def list_wards(db: DbSession, admin: AdminUser) -> dict[str, object]:
    """List all wards in the municipality."""
    rows = db.execute(select(Ward).where(Ward.municipality_id == admin.municipality_id).order_by(Ward.ward_number)).scalars().all()
    items = [
        {"id": w.id, "ward_number": w.ward_number, "name_en": w.name_en, "name_ne": w.name_ne, "chairperson_name_ne": w.chairperson_name_ne, "has_signature": bool(w.signature_path), "is_active": w.is_active}
        for w in rows
    ]
    return {"items": items, "total": len(items)}


@router.post("/wards", status_code=201)
def create_ward(payload: WardIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Add a ward."""
    ward = Ward(municipality_id=admin.municipality_id, ward_number=payload.ward_number, name_en=payload.name_en, name_ne=payload.name_ne, chairperson_name_ne=payload.chairperson_name_ne)
    db.add(ward)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("A ward with this number already exists.", "WARD_EXISTS") from None
    audit(db, "ward.created", "ward", ward.id, user=admin, details={"ward_number": ward.ward_number})
    db.commit()
    db.refresh(ward)
    return {"id": ward.id, "ward_number": ward.ward_number, "name_en": ward.name_en, "name_ne": ward.name_ne, "chairperson_name_ne": ward.chairperson_name_ne, "has_signature": False, "is_active": ward.is_active}


@router.patch("/wards/{ward_id}")
def update_ward(ward_id: int, payload: WardUpdateIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Update ward names, chairperson or active state."""
    ward = db.execute(select(Ward).where(Ward.id == ward_id, Ward.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if ward is None:
        raise not_found("Ward")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(ward, field, value)
    audit(db, "ward.updated", "ward", ward.id, user=admin, details={"fields": sorted(payload.model_dump(exclude_unset=True).keys())})
    db.commit()
    db.refresh(ward)
    return {"id": ward.id, "ward_number": ward.ward_number, "name_en": ward.name_en, "name_ne": ward.name_ne, "chairperson_name_ne": ward.chairperson_name_ne, "has_signature": bool(ward.signature_path), "is_active": ward.is_active}


@router.delete("/wards/{ward_id}")
def delete_ward(ward_id: int, db: DbSession, admin: AdminUser) -> dict[str, str]:
    """Delete a ward only when nothing references it. Otherwise deactivate it."""
    ward = db.execute(select(Ward).where(Ward.id == ward_id, Ward.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if ward is None:
        raise not_found("Ward")
    linked = (
        db.execute(select(func.count(Request.id)).where(Request.ward_id == ward.id)).scalar_one()
        or db.execute(select(func.count(User.id)).where(User.ward_id == ward.id)).scalar_one()
        or db.execute(select(func.count(ServiceWard.ward_id)).where(ServiceWard.ward_id == ward.id)).scalar_one()
    )
    if linked:
        ward.is_active = False
        audit(db, "ward.deactivated", "ward", ward.id, user=admin)
        db.commit()
        return {"detail": "Ward has linked records and was deactivated instead of deleted.", "code": "WARD_DEACTIVATED"}
    audit(db, "ward.deleted", "ward", ward.id, user=admin, details={"ward_number": ward.ward_number})
    db.delete(ward)
    db.commit()
    return {"detail": "Ward deleted.", "code": "OK"}


async def _store_branding_image(upload: UploadFile, stem: str, max_bytes: int = 2 * 1024 * 1024) -> str:
    """Validate, sanitize and store a branding image, returning its storage key."""
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(413, "Image is larger than 2 MB.", "FILE_TOO_LARGE")
    clean, mime, extension, _name = storage.sanitize_upload(upload.filename or "image.png", data)
    if mime not in ("image/png", "image/jpeg"):
        raise bad_request("Only PNG and JPG images are allowed.", "INVALID_FILE_TYPE")
    key = f"branding/{stem}.{extension}"
    storage.storage.save(key, clean)
    return key


@router.post("/wards/{ward_id}/signature", dependencies=[Depends(upload_ip_limit)])
async def upload_signature(ward_id: int, db: DbSession, admin: AdminUser, file: Annotated[UploadFile, File()]) -> dict[str, object]:
    """Upload the ward chairperson's signature image (PNG/JPG, max 2 MB)."""
    ward = db.execute(select(Ward).where(Ward.id == ward_id, Ward.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if ward is None:
        raise not_found("Ward")
    ward.signature_path = await _store_branding_image(file, f"ward-{ward.id}-signature")
    audit(db, "ward.signature_uploaded", "ward", ward.id, user=admin)
    db.commit()
    return {"id": ward.id, "has_signature": True, "signature_url": f"/api/v1/public/wards/{ward.id}/signature"}


# ------------------------------------------------------------------ users
@router.get("/users")
def list_users(
    db: DbSession, admin: AdminUser, role: str | None = None, ward_id: int | None = None,
    search: str | None = None, include_inactive: bool = True,
) -> dict[str, object]:
    """List staff and admin accounts."""
    items = admin_service.list_staff_users(db, admin, role=role, ward_id=ward_id, search=search, include_inactive=include_inactive)
    return {"items": items, "total": len(items)}


@router.post("/users", status_code=201)
def invite_user(payload: UserInviteIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Create a staff or admin account. The temporary password is returned once."""
    user, temporary_password = admin_service.invite_user(db, admin, payload.model_dump())
    return {"user": auth_service.serialize_user(user), "temporary_password": temporary_password}


@router.patch("/users/{user_id}")
def update_user(user_id: int, payload: UserUpdateIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Update a staff account (name, phone, ward, language, active state)."""
    target = admin_service.update_staff_user(db, admin, user_id, payload.model_dump(exclude_unset=True))
    return auth_service.serialize_user(target)


@router.post("/users/{user_id}/reset-2fa")
def reset_user_2fa(user_id: int, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Reset a staff member's two-factor authentication."""
    target = admin_service.reset_staff_2fa(db, admin, user_id)
    return {"detail": "Two-factor authentication reset. The user must set it up again.", "code": "OK", "user": auth_service.serialize_user(target)}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: int, payload: AdminResetPasswordIn, db: DbSession, admin: AdminUser) -> dict[str, str]:
    """Set a new temporary password for a staff member."""
    admin_service.admin_reset_password(db, admin, user_id, payload.new_password)
    return {"detail": "Password reset. Share it securely and ask the user to change it.", "code": "OK"}


@router.post("/citizens/{citizen_id}/anonymize")
def anonymize_citizen(citizen_id: int, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Anonymize a citizen on request and scrub their personal data."""
    citizen = db.get(User, citizen_id)
    if citizen is None or citizen.municipality_id != admin.municipality_id:
        raise not_found("Citizen")
    user = auth_service.anonymize_citizen(db, citizen, admin)
    return {"detail": "Citizen data anonymized.", "code": "OK", "citizen": {"id": user.id, "anonymized_at": user.anonymized_at}}


# ------------------------------------------------------------------ holidays
@router.get("/holidays")
def list_holidays(db: DbSession, admin: AdminUser, year_bs: int | None = None) -> dict[str, object]:
    """List holidays, optionally filtered by BS year."""
    stmt = select(Holiday).where(Holiday.municipality_id == admin.municipality_id)
    if year_bs is not None:
        stmt = stmt.where(Holiday.date_bs.like(f"{int(year_bs)}%"))
    rows = db.execute(stmt.order_by(Holiday.date_bs)).scalars().all()
    items = [{"id": h.id, "date_bs": h.date_bs, "date_ad": h.date_ad, "name_ne": h.name_ne, "name_en": h.name_en} for h in rows]
    return {"items": items, "total": len(items)}


@router.post("/holidays", status_code=201)
def create_holiday(payload: HolidayIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Add a holiday. SLA due dates skip Saturdays and these dates."""
    try:
        date_ad = bs_to_ad_from_str(payload.date_bs).isoformat()
    except ValueError as exc:
        raise validation_error("Invalid BS date.", {"date_bs": str(exc)}) from None
    existing = db.execute(select(Holiday.id).where(Holiday.municipality_id == admin.municipality_id, Holiday.date_bs == payload.date_bs)).first()
    if existing:
        raise conflict("This holiday date already exists.", "HOLIDAY_EXISTS")
    holiday = Holiday(municipality_id=admin.municipality_id, date_bs=payload.date_bs, date_ad=date_ad, name_ne=payload.name_ne, name_en=payload.name_en)
    db.add(holiday)
    db.flush()
    audit(db, "holiday.created", "holiday", holiday.id, user=admin, details={"date_bs": holiday.date_bs})
    db.commit()
    db.refresh(holiday)
    return {"id": holiday.id, "date_bs": holiday.date_bs, "date_ad": holiday.date_ad, "name_ne": holiday.name_ne, "name_en": holiday.name_en}


@router.delete("/holidays/{holiday_id}")
def delete_holiday(holiday_id: int, db: DbSession, admin: AdminUser) -> dict[str, str]:
    """Delete a holiday."""
    holiday = db.execute(select(Holiday).where(Holiday.id == holiday_id, Holiday.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if holiday is None:
        raise not_found("Holiday")
    audit(db, "holiday.deleted", "holiday", holiday.id, user=admin, details={"date_bs": holiday.date_bs})
    db.delete(holiday)
    db.commit()
    return {"detail": "Holiday deleted.", "code": "OK"}


# ------------------------------------------------------------------ notification templates
@router.get("/notification-templates")
def list_notification_templates(db: DbSession, admin: AdminUser) -> dict[str, object]:
    """List editable bilingual templates for each status."""
    rows = db.execute(
        select(NotificationTemplate).where(NotificationTemplate.municipality_id == admin.municipality_id).order_by(NotificationTemplate.status, NotificationTemplate.channel)
    ).scalars().all()
    existing = {(r.status, r.channel): r for r in rows}
    items: list[dict[str, object]] = []
    for status in notification_service.ALL_STATUSES:
        row = existing.get((status, "in_app"))
        if row is not None:
            items.append({"id": row.id, "status": row.status, "channel": row.channel, "body_en": row.body_en, "body_ne": row.body_ne, "is_default": False})
        else:
            body_en, body_ne = notification_service.DEFAULT_TEMPLATES.get(status, ("", ""))
            items.append({"id": None, "status": status, "channel": "in_app", "body_en": body_en, "body_ne": body_ne, "is_default": True})
    return {"items": items, "total": len(items), "placeholders": ["tracking_code", "service_en", "service_ne", "remarks", "municipality_en", "municipality_ne", "ward"]}


@router.put("/notification-templates/{template_id}")
def update_notification_template(template_id: int, payload: NotificationTemplateIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Update a notification template (creates it if the id is 0 and missing)."""
    template = db.execute(select(NotificationTemplate).where(NotificationTemplate.id == template_id, NotificationTemplate.municipality_id == admin.municipality_id)).scalar_one_or_none()
    if template is None:
        raise not_found("Notification template")
    if payload.status != template.status:
        raise validation_error("Status cannot be changed.", {"status": "Mismatch."})
    template.channel = payload.channel
    template.body_en = payload.body_en
    template.body_ne = payload.body_ne
    audit(db, "notification_template.updated", "notification_template", template.id, user=admin, details={"status": template.status})
    db.commit()
    db.refresh(template)
    return {"id": template.id, "status": template.status, "channel": template.channel, "body_en": template.body_en, "body_ne": template.body_ne, "is_default": False}


# ------------------------------------------------------------------ branding
@router.get("/branding")
def get_branding(db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Return the municipality's branding and contact details."""
    m = db.get(Municipality, admin.municipality_id)
    if m is None:
        raise not_found("Municipality")
    return {
        "id": m.id, "name_en": m.name_en, "name_ne": m.name_ne, "district": m.district, "province": m.province,
        "primary_color": m.primary_color, "address": m.address, "contact_email": m.contact_email, "contact_phone": m.contact_phone,
        "office_hours": m.office_hours, "logo_path": m.logo_path,
        "logo_url": f"/api/v1/public/municipalities/{m.id}/logo" if m.logo_path else None,
    }


@router.put("/branding")
def update_branding(payload: BrandingIn, db: DbSession, admin: AdminUser) -> dict[str, object]:
    """Update branding: names, colours, address, contacts and office hours."""
    m = db.get(Municipality, admin.municipality_id)
    if m is None:
        raise not_found("Municipality")
    m.name_en = payload.name_en
    m.name_ne = payload.name_ne
    m.district = payload.district
    m.province = payload.province
    m.primary_color = payload.primary_color.lower()
    m.address = payload.address
    m.contact_email = str(payload.contact_email) if payload.contact_email else ""
    m.contact_phone = payload.contact_phone
    m.office_hours = payload.office_hours
    audit(db, "branding.updated", "municipality", m.id, user=admin, details={"fields": ["name_en", "name_ne", "primary_color", "contact"]})
    db.commit()
    from app.core.cache import invalidate_prefix

    invalidate_prefix("public:services")
    return get_branding(db, admin)


@router.post("/branding/logo", dependencies=[Depends(upload_ip_limit)])
async def upload_logo(db: DbSession, admin: AdminUser, file: Annotated[UploadFile, File()]) -> dict[str, object]:
    """Upload the municipality logo (PNG/JPG, max 2 MB)."""
    m = db.get(Municipality, admin.municipality_id)
    if m is None:
        raise not_found("Municipality")
    m.logo_path = await _store_branding_image(file, f"logo-{m.id}")
    audit(db, "branding.logo_uploaded", "municipality", m.id, user=admin)
    db.commit()
    return {"logo_url": f"/api/v1/public/municipalities/{m.id}/logo", "logo_path": m.logo_path}


# ------------------------------------------------------------------ audit logs
def _audit_filters(action: str | None, entity: str | None, user_id: int | None, date_from: date | None, date_to: date | None) -> dict[str, object]:
    return {"action": action, "entity": entity, "user_id": user_id, "date_from": date_from, "date_to": date_to}


@router.get("/audit-logs")
def audit_logs(
    db: DbSession, admin: AdminUser,
    action: str | None = None, entity: str | None = None, user_id: int | None = None,
    date_from: date | None = None, date_to: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, object]:
    """Filtered, paginated, read-only audit trail for the municipality."""
    return admin_service.query_audit_logs(
        db, admin, action=action, entity=entity, user_id=user_id, date_from=date_from, date_to=date_to, page=page, page_size=page_size
    )


@router.get("/audit-logs/export")
def export_audit_logs(
    db: DbSession, admin: AdminUser,
    action: str | None = None, entity: str | None = None, user_id: int | None = None,
    date_from: date | None = None, date_to: date | None = None,
) -> Response:
    """Export filtered audit logs as CSV."""
    filters = _audit_filters(action, entity, user_id, date_from, date_to)
    rows = admin_service.audit_export_rows(db, admin, **filters)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "created_at", "user_id", "action", "entity", "entity_id", "ip_address", "user_agent", "details"])
    for row in rows:
        writer.writerow([row.id, row.created_at.isoformat() if row.created_at else "", row.user_id or "", row.action, row.entity, row.entity_id or "", row.ip_address or "", row.user_agent or "", json.dumps(row.details or {}, ensure_ascii=False)])
    audit(db, "audit.exported", "audit_log", None, user=admin, details={"rows": len(rows), "format": "csv"})
    db.commit()
    return Response(content="\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="sewa-audit-logs.csv"', "Cache-Control": "no-store"})


# ------------------------------------------------------------------ reports
def _report_range(date_from: str | None, date_to: str | None, date_from_bs: str | None, date_to_bs: str | None, fiscal_year: int | None) -> tuple[date, date]:
    if fiscal_year:
        return admin_service.resolve_report_range(None, None, fiscal_year)
    start = request_service.parse_date_filter(date_from, date_from_bs)
    end = request_service.parse_date_filter(date_to, date_to_bs)
    return admin_service.resolve_report_range(start, end, None)


@router.get("/reports/summary")
def report_summary(
    db: DbSession, admin: AdminUser,
    date_from: str | None = None, date_to: str | None = None,
    date_from_bs: str | None = None, date_to_bs: str | None = None,
    fiscal_year: int | None = None,
) -> dict[str, object]:
    """Summary report for a date range or BS fiscal year."""
    start, end = _report_range(date_from, date_to, date_from_bs, date_to_bs, fiscal_year)
    return admin_service.reports_summary(db, admin, start, end)


@router.get("/reports/export")
def export_report(
    db: DbSession, admin: AdminUser, format: Literal["csv", "xlsx"] = "csv",
    date_from: str | None = None, date_to: str | None = None,
    date_from_bs: str | None = None, date_to_bs: str | None = None,
    fiscal_year: int | None = None,
) -> Response:
    """Export the summary report as CSV or XLSX."""
    start, end = _report_range(date_from, date_to, date_from_bs, date_to_bs, fiscal_year)
    summary = admin_service.reports_summary(db, admin, start, end)
    audit(db, "report.exported", "report", None, user=admin, details={"format": format, "date_from": start.isoformat(), "date_to": end.isoformat()})
    db.commit()
    filename = f"sewa-report-{start.isoformat()}-to-{end.isoformat()}"
    if format == "xlsx":
        data = admin_service.report_xlsx(summary)
        return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"', "Cache-Control": "no-store"})
    return Response(content=admin_service.report_csv(summary), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}.csv"', "Cache-Control": "no-store"})
