"""Admin service logic: service versioning, staff accounts, reports and exports."""
from __future__ import annotations

import io
import secrets
from datetime import date, timedelta
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.cache import invalidate_prefix
from app.core.encryption import encrypt_value
from app.core.errors import bad_request, conflict, not_found, validation_error
from app.core.security import PasswordPolicyError, as_utc, hash_password, validate_password_strength
from app.models import (
    AuditLog,
    CertificateTemplate,
    Feedback,
    Payment,
    Request,
    Service,
    ServiceWard,
    User,
    Ward,
    WorkflowTransition,
)
from app.services import catalog, forms, sla, workflow
from app.services.audit import audit
from app.services.auth import revoke_all_for_user, serialize_user
from app.services.notifications import send_email
from app.utils.bs_date import fiscal_year_bounds_ad, nepal_day_range
from app.utils.nepali import is_valid_phone, normalize_phone


# ------------------------------------------------------------------ services
def _validate_service_payload(db: Session, municipality_id: int, data: dict[str, Any]) -> dict[str, Any]:
    schema = forms.validate_form_schema(data.get("form_schema") or {"fields": []})
    ward_ids = list(dict.fromkeys(int(w) for w in data.get("ward_ids", [])))
    if not ward_ids:
        raise validation_error("Select at least one ward for this service.", {"ward_ids": "At least one ward is required."})
    wards = db.execute(
        select(Ward).where(Ward.id.in_(ward_ids), Ward.municipality_id == municipality_id, Ward.is_active.is_(True))
    ).scalars().all()
    if len(wards) != len(ward_ids):
        raise validation_error("One or more wards are invalid.", {"ward_ids": "Invalid ward selection."})
    template_id = data.get("certificate_template_id")
    if template_id is not None:
        from app.models import CertificateTemplate

        template = db.get(CertificateTemplate, int(template_id))
        if template is None or template.municipality_id != municipality_id:
            raise validation_error("Certificate template is invalid.", {"certificate_template_id": "Invalid template."})
    clean = dict(data)
    clean["form_schema"] = schema
    clean["ward_ids"] = ward_ids
    clean["fee_amount"] = data.get("fee_amount", 0)
    if not clean.get("requires_payment"):
        clean["fee_amount"] = 0
    elif float(clean["fee_amount"]) <= 0:
        raise validation_error("A paid service needs a fee greater than zero.", {"fee_amount": "Must be greater than zero."})
    return clean


def serialize_admin_service(db: Session, service: Service) -> dict[str, Any]:
    """Admin view of a service with its transition table and template name."""
    data = catalog.service_public(service)
    transitions = db.execute(
        select(WorkflowTransition).where(WorkflowTransition.service_id == service.id).order_by(WorkflowTransition.id)
    ).scalars().all()
    data["transitions"] = [
        {
            "from_status": t.from_status,
            "to_status": t.to_status,
            "allowed_role": t.allowed_role,
            "requires_remarks": t.requires_remarks,
            "label_en": t.label_en,
            "label_ne": t.label_ne,
        }
        for t in transitions
    ]
    template = db.get(CertificateTemplate, service.certificate_template_id) if service.certificate_template_id else None
    data["certificate_template_name"] = template.name if template else None
    data["versions"] = [
        {"id": s.id, "version": s.version, "is_active": s.is_active}
        for s in db.execute(select(Service).where(Service.municipality_id == service.municipality_id, Service.code == service.code).order_by(Service.version.desc())).scalars().all()
    ]
    return data


def _apply_service_fields(service: Service, data: dict[str, Any]) -> None:
    for field in (
        "name_en", "name_ne", "description_en", "description_ne", "category", "fee_amount", "requires_payment",
        "requires_officer_approval", "sla_days", "required_documents", "form_schema", "certificate_template_id", "is_verified",
    ):
        setattr(service, field, data.get(field))


def create_service(db: Session, actor: User, data: dict[str, Any]) -> Service:
    """Create version 1 of a service and its transition rows."""
    mid = int(actor.municipality_id or 0)
    payload = _validate_service_payload(db, mid, data)
    payload["code"] = payload["code"].strip().lower()
    exists = db.execute(select(Service.id).where(Service.municipality_id == mid, Service.code == payload["code"])).first()
    if exists:
        raise conflict("A service with this code already exists. Edit it to create a new version.", "SERVICE_CODE_EXISTS")
    service = Service(municipality_id=mid, code=payload["code"], version=1, is_active=True)
    _apply_service_fields(service, payload)
    db.add(service)
    db.flush()
    for ward_id in payload["ward_ids"]:
        db.add(ServiceWard(service_id=service.id, ward_id=ward_id))
    db.flush()
    workflow.configure_service_transitions(db, service)
    audit(db, "service.created", "service", service.id, user=actor, municipality_id=mid, details={"code": service.code, "version": 1})
    db.commit()
    db.refresh(service)
    invalidate_prefix("public:services")
    return service


def update_service(db: Session, actor: User, service_id: int, data: dict[str, Any]) -> Service:
    """Edit a service by creating a new version. Existing requests keep their version."""
    mid = int(actor.municipality_id or 0)
    current = db.execute(select(Service).where(Service.id == service_id, Service.municipality_id == mid)).scalar_one_or_none()
    if current is None:
        raise not_found("Service")
    payload = _validate_service_payload(db, mid, data)
    payload["code"] = current.code
    latest = db.execute(
        select(Service).where(Service.municipality_id == mid, Service.code == current.code).order_by(Service.version.desc()).limit(1)
    ).scalar_one()
    # Deactivate older versions so the catalog serves the latest one.
    db.execute(
        Service.__table__.update()  # type: ignore[attr-defined]
        .where(Service.municipality_id == mid, Service.code == current.code)
        .values(is_active=False)
    )
    new_version = Service(municipality_id=mid, code=current.code, version=latest.version + 1, is_active=True)
    _apply_service_fields(new_version, payload)
    db.add(new_version)
    db.flush()
    for ward_id in payload["ward_ids"]:
        db.add(ServiceWard(service_id=new_version.id, ward_id=ward_id))
    db.flush()
    workflow.configure_service_transitions(db, new_version)
    audit(db, "service.version_created", "service", new_version.id, user=actor, municipality_id=mid, details={"code": new_version.code, "version": new_version.version, "previous_id": current.id})
    db.commit()
    db.refresh(new_version)
    invalidate_prefix("public:services")
    return new_version


def set_service_active(db: Session, actor: User, service_id: int, active: bool) -> Service:
    """Activate the latest version or deactivate all versions of a service."""
    mid = int(actor.municipality_id or 0)
    service = db.execute(select(Service).where(Service.id == service_id, Service.municipality_id == mid)).scalar_one_or_none()
    if service is None:
        raise not_found("Service")
    if active:
        latest = db.execute(
            select(Service).where(Service.municipality_id == mid, Service.code == service.code).order_by(Service.version.desc()).limit(1)
        ).scalar_one()
        latest.is_active = True
        audit(db, "service.activated", "service", latest.id, user=actor, municipality_id=mid, details={"code": latest.code, "version": latest.version})
        db.commit()
        db.refresh(latest)
        invalidate_prefix("public:services")
        return latest
    service.is_active = False
    audit(db, "service.deactivated", "service", service.id, user=actor, municipality_id=mid, details={"code": service.code, "version": service.version})
    db.commit()
    db.refresh(service)
    invalidate_prefix("public:services")
    return service


def update_form_schema(db: Session, actor: User, service_id: int, schema: dict[str, Any]) -> Service:
    """Save a new service version with an updated form schema."""
    mid = int(actor.municipality_id or 0)
    current = db.execute(select(Service).where(Service.id == service_id, Service.municipality_id == mid)).scalar_one_or_none()
    if current is None:
        raise not_found("Service")
    clean_schema = forms.validate_form_schema(schema)
    latest = db.execute(
        select(Service).where(Service.municipality_id == mid, Service.code == current.code).order_by(Service.version.desc()).limit(1)
    ).scalar_one()
    data = {field: getattr(latest, field) for field in (
        "name_en", "name_ne", "description_en", "description_ne", "category", "fee_amount", "requires_payment",
        "requires_officer_approval", "sla_days", "required_documents", "certificate_template_id", "is_verified",
    )}
    data["form_schema"] = clean_schema
    data["ward_ids"] = [link.ward_id for link in latest.ward_links]
    payload = _validate_service_payload(db, mid, data)
    db.execute(Service.__table__.update().where(Service.municipality_id == mid, Service.code == latest.code).values(is_active=False))  # type: ignore[attr-defined]
    new_version = Service(municipality_id=mid, code=latest.code, version=latest.version + 1, is_active=True)
    _apply_service_fields(new_version, payload)
    db.add(new_version)
    db.flush()
    for ward_id in payload["ward_ids"]:
        db.add(ServiceWard(service_id=new_version.id, ward_id=ward_id))
    db.flush()
    workflow.configure_service_transitions(db, new_version)
    audit(db, "service.form_schema_updated", "service", new_version.id, user=actor, municipality_id=mid, details={"code": new_version.code, "version": new_version.version})
    db.commit()
    db.refresh(new_version)
    invalidate_prefix("public:services")
    return new_version


# ------------------------------------------------------------------ staff users
TEMP_PASSWORD_PREFIX = "Sewa#"


def _temporary_password() -> str:
    return TEMP_PASSWORD_PREFIX + secrets.token_urlsafe(9) + "aA1"


def invite_user(db: Session, actor: User, data: dict[str, Any]) -> tuple[User, str]:
    """Create a staff or admin account with a one-time temporary password."""
    mid = int(actor.municipality_id or 0)
    role = data["role"]
    if role not in ("ward_clerk", "ward_officer", "municipality_admin"):
        raise bad_request("This role cannot be created here.", "INVALID_ROLE")
    email = str(data["email"]).strip().lower()
    if db.execute(select(User.id).where(User.email == email)).first():
        raise conflict("An account with this email already exists.", "EMAIL_TAKEN")
    ward_id = data.get("ward_id")
    if role in ("ward_clerk", "ward_officer"):
        if not ward_id:
            raise validation_error("Ward staff need a ward.", {"ward_id": "Ward is required for ward staff."})
        ward = db.get(Ward, int(ward_id))
        if ward is None or ward.municipality_id != mid or not ward.is_active:
            raise validation_error("Ward is invalid.", {"ward_id": "Invalid ward."})
    else:
        ward_id = None
    phone = str(data.get("phone") or "").strip()
    if phone and not is_valid_phone(phone):
        raise validation_error("Enter a valid Nepali mobile number.", {"phone": "Invalid phone number."})
    password = _temporary_password()
    user = User(
        municipality_id=mid, full_name_en=str(data["full_name_en"]).strip()[:160], full_name_ne=str(data.get("full_name_ne") or "").strip()[:160],
        email=email, phone=encrypt_value(normalize_phone(phone) or "") if phone else None, password_hash=hash_password(password),
        role=role, ward_id=ward_id, is_active=True, preferred_language=data.get("preferred_language") or "ne",
    )
    db.add(user)
    db.flush()
    audit(db, "user.invited", "user", user.id, user=actor, municipality_id=mid, details={"role": role, "ward_id": ward_id})
    db.commit()
    db.refresh(user)
    send_email(email, "Your Sewa Tracker account / तपाईंको सेवा ट्रयाकर खाता", f"Sign in with {email} and change this temporary password immediately:\n{password}\n")
    return user, password


def update_staff_user(db: Session, actor: User, user_id: int, changes: dict[str, Any]) -> User:
    """Update names, phone, ward or active state of a staff member in the same municipality."""
    target = db.execute(select(User).where(User.id == user_id, User.municipality_id == actor.municipality_id)).scalar_one_or_none()
    if target is None or target.role == "super_admin":
        raise not_found("User")
    if target.id == actor.id and changes.get("is_active") is False:
        raise bad_request("You cannot deactivate your own account.", "SELF_DEACTIVATION")
    if "ward_id" in changes:
        ward_id = changes["ward_id"]
        if target.role in ("ward_clerk", "ward_officer"):
            if ward_id is None:
                raise validation_error("Ward staff need a ward.", {"ward_id": "Ward is required."})
            ward = db.get(Ward, int(ward_id))
            if ward is None or ward.municipality_id != target.municipality_id or not ward.is_active:
                raise validation_error("Ward is invalid.", {"ward_id": "Invalid ward."})
            target.ward_id = int(ward_id)
        elif ward_id is not None:
            raise validation_error("Admins are not assigned to a ward.", {"ward_id": "Must be empty for admins."})
    for field in ("full_name_en", "full_name_ne", "preferred_language"):
        if field in changes and changes[field] is not None:
            setattr(target, field, str(changes[field])[:160])
    if "phone" in changes:
        phone = str(changes["phone"] or "").strip()
        if phone and not is_valid_phone(phone):
            raise validation_error("Enter a valid Nepali mobile number.", {"phone": "Invalid phone number."})
        target.phone = encrypt_value(normalize_phone(phone) or "") if phone else None
    if "is_active" in changes and changes["is_active"] is not None:
        target.is_active = bool(changes["is_active"])
        if not target.is_active:
            revoke_all_for_user(db, target.id)
    audit(db, "user.updated", "user", target.id, user=actor, municipality_id=actor.municipality_id, details={"fields": sorted(changes.keys())})
    db.commit()
    db.refresh(target)
    return target


def reset_staff_2fa(db: Session, actor: User, user_id: int) -> User:
    """Reset a staff member's TOTP so they can set up a new authenticator."""
    target = db.execute(select(User).where(User.id == user_id, User.municipality_id == actor.municipality_id)).scalar_one_or_none()
    if target is None or target.role == "super_admin":
        raise not_found("User")
    target.totp_enabled = False
    target.totp_secret_encrypted = None
    audit(db, "user.2fa_reset", "user", target.id, user=actor, municipality_id=actor.municipality_id)
    db.commit()
    db.refresh(target)
    return target


def admin_reset_password(db: Session, actor: User, user_id: int, new_password: str) -> None:
    """Set a new password for a staff member and revoke their sessions."""
    target = db.execute(select(User).where(User.id == user_id, User.municipality_id == actor.municipality_id)).scalar_one_or_none()
    if target is None or target.role == "super_admin":
        raise not_found("User")
    try:
        validate_password_strength(new_password)
    except PasswordPolicyError as exc:
        raise validation_error(str(exc), {"new_password": str(exc)}) from None
    target.password_hash = hash_password(new_password)
    target.failed_logins = 0
    target.locked_until = None
    revoke_all_for_user(db, target.id)
    audit(db, "user.password_reset_by_admin", "user", target.id, user=actor, municipality_id=actor.municipality_id)
    db.commit()


def list_staff_users(db: Session, actor: User, *, role: str | None = None, ward_id: int | None = None, search: str | None = None, include_inactive: bool = True) -> list[dict[str, Any]]:
    """List staff and admin accounts in the caller's municipality."""
    conditions = [User.municipality_id == actor.municipality_id, User.role != "citizen"]
    if role:
        conditions.append(User.role == role)
    if ward_id is not None:
        conditions.append(User.ward_id == ward_id)
    if not include_inactive:
        conditions.append(User.is_active.is_(True))
    if search:
        term = f"%{search.lower()}%"
        conditions.append(func.lower(User.full_name_en).like(term) | func.lower(User.email).like(term))
    rows = db.execute(select(User).where(*conditions).order_by(User.role, User.full_name_en)).scalars().all()
    return [serialize_user(u) for u in rows]


# ------------------------------------------------------------------ reports
def resolve_report_range(
    date_from: date | None, date_to: date | None, fiscal_year: int | None
) -> tuple[date, date]:
    """Resolve report boundaries from AD dates or a BS fiscal year."""
    if fiscal_year:
        if not 2070 <= fiscal_year <= 2094:
            raise validation_error("Fiscal year is outside the supported range.", {"fiscal_year": "Use 2070-2094."})
        return fiscal_year_bounds_ad(fiscal_year)
    end = date_to or date.today()
    start = date_from or (end - timedelta(days=29))
    if start > end:
        raise validation_error("Start date must be before or on the end date.", {"date_from": "Invalid range."})
    return start, end


def _report_requests(db: Session, municipality_id: int, start: date, end: date) -> list[Request]:
    return list(
        db.execute(
            select(Request).where(
                Request.municipality_id == municipality_id,
                func.date(Request.created_at) >= start.isoformat(),
                func.date(Request.created_at) <= end.isoformat(),
            )
        ).scalars().all()
    )


def reports_summary(db: Session, actor: User, start: date, end: date) -> dict[str, Any]:
    """Aggregate service, ward, status, fee and feedback statistics for a date range."""
    mid = int(actor.municipality_id or 0)
    rows = _report_requests(db, mid, start, end)
    by_status: dict[str, int] = {}
    by_service: dict[int, dict[str, Any]] = {}
    by_ward: dict[int, int] = {}
    completed_durations: list[float] = []
    for req in rows:
        by_status[req.status] = by_status.get(req.status, 0) + 1
        by_ward[req.ward.ward_number] = by_ward.get(req.ward.ward_number, 0) + 1
        svc = by_service.setdefault(
            req.service_id,
            {
                "service_id": req.service_id, "code": req.service.code, "name_en": req.service.name_en, "name_ne": req.service.name_ne,
                "total": 0, "completed": 0, "rejected": 0, "cancelled": 0, "in_progress": 0, "overdue": 0,
                "fees_collected": 0.0, "avg_hours": 0.0, "_durations": [],
            },
        )
        svc["total"] += 1
        if req.status == "COMPLETED":
            svc["completed"] += 1
            s = req.submitted_at
            c = req.completed_at
            if s and c:
                diff = (as_utc(c) - as_utc(s)).total_seconds() / 3600.0  # type: ignore[operator]
                svc["_durations"].append(max(0.0, diff))
                completed_durations.append(max(0.0, diff))
        elif req.status == "REJECTED":
            svc["rejected"] += 1
        elif req.status == "CANCELLED":
            svc["cancelled"] += 1
        elif req.status in sla.ACTIVE_SLA_STATUSES:
            svc["in_progress"] += 1
            if sla.is_overdue(req):
                svc["overdue"] += 1
        if req.status == "DRAFT":
            svc["in_progress"] += 0
    payments_rows = db.execute(
        select(Payment.amount, Request.service_id)
        .join(Request, Request.id == Payment.request_id)
        .where(
            Request.municipality_id == mid,
            Payment.status == "COMPLETED",
            func.date(Payment.verified_at) >= start.isoformat(),
            func.date(Payment.verified_at) <= end.isoformat(),
        )
    ).all()
    for amount, service_id in payments_rows:
        if service_id in by_service:
            by_service[service_id]["fees_collected"] += float(amount)
    services_out: list[dict[str, Any]] = []
    for svc in by_service.values():
        durations = svc.pop("_durations")
        svc["avg_hours"] = round(sum(durations) / len(durations), 2) if durations else 0.0
        svc["fees_collected"] = round(svc["fees_collected"], 2)
        services_out.append(svc)
    services_out.sort(key=lambda s: (-s["total"], s["name_en"]))
    feedback_rows = db.execute(
        select(func.avg(Feedback.rating), func.count(Feedback.id))
        .join(Request, Request.id == Feedback.request_id)
        .where(
            Request.municipality_id == mid,
            func.date(Feedback.created_at) >= start.isoformat(),
            func.date(Feedback.created_at) <= end.isoformat(),
        )
    ).one()
    fees_total = sum(float(p) for p in db.execute(
        select(Payment.amount).join(Request, Request.id == Payment.request_id).where(
            Request.municipality_id == mid, Payment.status == "COMPLETED",
            func.date(Payment.verified_at) >= start.isoformat(), func.date(Payment.verified_at) <= end.isoformat(),
        )
    ).scalars().all())
    return {
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "total": len(rows),
        "by_status": [{"status": s, "count": by_status.get(s, 0)} for s in workflow.STATUSES if by_status.get(s, 0)],
        "by_service": services_out,
        "by_ward": [{"ward_number": w, "count": c} for w, c in sorted(by_ward.items())],
        "completed": by_status.get("COMPLETED", 0),
        "avg_processing_hours": round(sum(completed_durations) / len(completed_durations), 2) if completed_durations else 0.0,
        "fees_collected": round(fees_total, 2),
        "feedback_average": round(float(feedback_rows[0]), 2) if feedback_rows[0] is not None else None,
        "feedback_count": int(feedback_rows[1] or 0),
    }


def report_csv(summary: dict[str, Any]) -> str:
    """Build a CSV report from the summary."""
    import csv

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Sewa Tracker Report", summary["date_from"], "to", summary["date_to"]])
    writer.writerow([])
    writer.writerow(["Summary"])
    for key in ("total", "completed", "avg_processing_hours", "fees_collected", "feedback_average", "feedback_count"):
        writer.writerow([key, summary[key]])
    writer.writerow([])
    writer.writerow(["By status"])
    writer.writerow(["status", "count"])
    for row in summary["by_status"]:
        writer.writerow([row["status"], row["count"]])
    writer.writerow([])
    writer.writerow(["By service"])
    writer.writerow(["code", "name_en", "name_ne", "total", "completed", "rejected", "cancelled", "in_progress", "overdue", "fees_collected", "avg_hours"])
    for row in summary["by_service"]:
        writer.writerow([row["code"], row["name_en"], row["name_ne"], row["total"], row["completed"], row["rejected"], row["cancelled"], row["in_progress"], row["overdue"], row["fees_collected"], row["avg_hours"]])
    writer.writerow([])
    writer.writerow(["By ward"])
    writer.writerow(["ward_number", "count"])
    for row in summary["by_ward"]:
        writer.writerow([row["ward_number"], row["count"]])
    return "\ufeff" + buffer.getvalue()


def report_xlsx(summary: dict[str, Any]) -> bytes:
    """Build an XLSX workbook with a summary sheet and a services sheet."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1D4ED8")
    ws.append(["Sewa Tracker Report", f"{summary['date_from']} to {summary['date_to']}"])
    ws.append([])
    ws.append(["Metric", "Value"])
    for cell in ws[3]:
        cell.font = header_font
        cell.fill = header_fill
    for key in ("total", "completed", "avg_processing_hours", "fees_collected", "feedback_average", "feedback_count"):
        ws.append([key, summary[key]])
    ws.append([])
    ws.append(["Status", "Count"])
    for cell in ws[ws.max_row]:
        cell.font = header_font
        cell.fill = header_fill
    for row in summary["by_status"]:
        ws.append([row["status"], row["count"]])
    ws.append([])
    ws.append(["Ward", "Count"])
    for row in summary["by_ward"]:
        ws.append([row["ward_number"], row["count"]])
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 32
    ws2 = wb.create_sheet("Services")
    columns = ["code", "name_en", "name_ne", "total", "completed", "rejected", "cancelled", "in_progress", "overdue", "fees_collected", "avg_hours"]
    ws2.append(columns)
    for cell in ws2[1]:
        cell.font = header_font
        cell.fill = header_fill
    for row in summary["by_service"]:
        ws2.append([row[c] for c in columns])
    for idx, name in enumerate(columns, start=1):
        ws2.column_dimensions[chr(64 + idx) if idx <= 26 else "AA"].width = max(12, len(name) + 4)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ audit
def query_audit_logs(
    db: Session, actor: User, *, action: str | None = None, entity: str | None = None, user_id: int | None = None,
    date_from: date | None = None, date_to: date | None = None, page: int = 1, page_size: int = 50,
) -> dict[str, Any]:
    """Filtered, paginated audit log for the caller's municipality."""
    conditions = [AuditLog.municipality_id == actor.municipality_id]
    if action:
        conditions.append(AuditLog.action.like(f"%{action.strip()}%"))
    if entity:
        conditions.append(AuditLog.entity == entity)
    if user_id is not None:
        conditions.append(AuditLog.user_id == user_id)
    if date_from is not None or date_to is not None:
        start, end = nepal_day_range(date_from, date_to)
        if start is not None:
            conditions.append(AuditLog.created_at >= start)
        if end is not None:
            conditions.append(AuditLog.created_at < end)
    total = int(db.execute(select(func.count(AuditLog.id)).where(*conditions)).scalar_one())
    rows = db.execute(
        select(AuditLog).where(*conditions).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    items = []
    for row in rows:
        user = db.get(User, row.user_id) if row.user_id else None
        items.append(
            {
                "id": row.id, "user_id": row.user_id, "user_name": user.full_name_en if user else None,
                "action": row.action, "entity": row.entity, "entity_id": row.entity_id,
                "ip_address": row.ip_address, "user_agent": row.user_agent, "details": row.details,
                "created_at": row.created_at,
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def audit_export_rows(db: Session, actor: User, **filters: Any) -> list[AuditLog]:
    """Return up to 10,000 audit rows for CSV export."""
    result = query_audit_logs(db, actor, page=1, page_size=10000, **filters)
    ids = [item["id"] for item in result["items"]]
    if not ids:
        return []
    rows = db.execute(select(AuditLog).where(AuditLog.id.in_(ids))).scalars().all()
    order = {audit_id: i for i, audit_id in enumerate(ids)}
    return sorted(rows, key=lambda r: order.get(r.id, 0))
