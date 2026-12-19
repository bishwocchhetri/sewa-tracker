"""Public catalog: municipalities, services, tracking and verification."""
from __future__ import annotations

from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.cache import get_json, set_json
from app.models import Municipality, Service, ServiceWard
from app.services import certificates, tracking
from app.services.sla import is_overdue


def municipality_public(m: Municipality, *, with_wards: bool = True) -> dict[str, Any]:
    """Serialize a municipality for public pages."""
    data: dict[str, Any] = {
        "id": m.id,
        "name_en": m.name_en,
        "name_ne": m.name_ne,
        "district": m.district,
        "province": m.province,
        "logo_path": m.logo_path,
        "logo_url": f"/api/v1/public/municipalities/{m.id}/logo" if m.logo_path else None,
        "primary_color": m.primary_color,
        "address": m.address,
        "contact_email": m.contact_email,
        "contact_phone": m.contact_phone,
        "office_hours": m.office_hours,
    }
    if with_wards:
        data["wards"] = [
            {
                "id": w.id,
                "ward_number": w.ward_number,
                "name_en": w.name_en,
                "name_ne": w.name_ne,
                "chairperson_name_ne": w.chairperson_name_ne,
            }
            for w in sorted(m.wards, key=lambda w: w.ward_number)
            if w.is_active
        ]
    return data


def list_municipalities(db: Session) -> list[dict[str, Any]]:
    """Return all active municipalities with their active wards."""
    rows = db.execute(select(Municipality).where(Municipality.is_active.is_(True)).order_by(Municipality.name_en)).scalars().all()
    return [municipality_public(m) for m in rows]


def service_public(service: Service, *, include_schema: bool = True) -> dict[str, Any]:
    """Serialize a service for the public catalog and admin lists."""
    data: dict[str, Any] = {
        "id": service.id,
        "municipality_id": service.municipality_id,
        "code": service.code,
        "version": service.version,
        "name_en": service.name_en,
        "name_ne": service.name_ne,
        "description_en": service.description_en,
        "description_ne": service.description_ne,
        "category": service.category,
        "fee_amount": float(service.fee_amount),
        "requires_payment": service.requires_payment,
        "requires_officer_approval": service.requires_officer_approval,
        "sla_days": service.sla_days,
        "required_documents": service.required_documents or [],
        "certificate_template_id": service.certificate_template_id,
        "ward_ids": [link.ward_id for link in service.ward_links],
        "is_active": service.is_active,
        "is_verified": service.is_verified,
        "created_at": service.created_at,
        "updated_at": service.updated_at,
    }
    if include_schema:
        data["form_schema"] = service.form_schema or {"version": 1, "fields": []}
    return data


def list_public_services(
    db: Session,
    *,
    municipality_id: int | None = None,
    ward_id: int | None = None,
    search: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    """Return the latest active version of every service, optionally filtered."""
    cache_key = f"public:services:{municipality_id}:{ward_id}:{(search or '').lower()}:{(category or '').lower()}"
    cached = get_json(cache_key)
    if isinstance(cached, list):
        return cached
    latest = (
        select(Service.municipality_id, Service.code, func.max(Service.version).label("max_version"))
        .where(Service.is_active.is_(True))
        .group_by(Service.municipality_id, Service.code)
        .subquery()
    )
    conditions: list[Any] = [Service.is_active.is_(True)]
    if municipality_id is not None:
        conditions.append(Service.municipality_id == municipality_id)
    if category:
        conditions.append(Service.category == category)
    if search:
        term = f"%{search.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Service.name_en).like(term),
                func.lower(Service.name_ne).like(term),
                func.lower(Service.description_en).like(term),
                func.lower(Service.description_ne).like(term),
                func.lower(Service.code).like(term),
            )
        )
    stmt = (
        select(Service)
        .join(
            latest,
            and_(
                Service.municipality_id == latest.c.municipality_id,
                Service.code == latest.c.code,
                Service.version == latest.c.max_version,
            ),
        )
        .where(*conditions)
    )
    if ward_id is not None:
        stmt = stmt.join(ServiceWard, ServiceWard.service_id == Service.id).where(ServiceWard.ward_id == ward_id)
    stmt = stmt.order_by(Service.category, Service.name_en)
    rows = db.execute(stmt).scalars().unique().all()
    payload = [service_public(service) for service in rows]
    set_json(cache_key, payload, ttl=300)
    return payload


def get_public_service(db: Session, service_id: int) -> dict[str, Any] | None:
    """Return an active service by id with municipality branding."""
    service = db.execute(select(Service).where(Service.id == service_id, Service.is_active.is_(True))).scalar_one_or_none()
    if service is None:
        return None
    data = service_public(service)
    municipality = db.get(Municipality, service.municipality_id)
    if municipality:
        data["municipality"] = municipality_public(municipality)
    data["allowed_transitions"] = []
    return data


def public_tracking(db: Session, code: str) -> dict[str, Any] | None:
    """Return limited, non-personal tracking information for a valid code."""
    req = tracking.lookup_request_by_tracking(db, code)
    if req is None or req.status == "DRAFT":
        return None
    history = []
    for h in req.history:
        item: dict[str, Any] = {"from_status": h.from_status, "to_status": h.to_status, "changed_at": h.changed_at}
        if h.to_status in ("NEEDS_CORRECTION", "REJECTED") and h.remarks:
            item["remarks"] = h.remarks
        history.append(item)
    return {
        "tracking_code": req.tracking_code,
        "status": req.status,
        "service_name_en": req.service.name_en,
        "service_name_ne": req.service.name_ne,
        "service_code": req.service.code,
        "ward_number": req.ward.ward_number,
        "municipality_name_en": req.municipality.name_en,
        "municipality_name_ne": req.municipality.name_ne,
        "submitted_at": req.submitted_at,
        "due_date": req.due_date,
        "completed_at": req.completed_at,
        "updated_at": req.updated_at,
        "is_overdue": is_overdue(req),
        "history": history,
    }


def public_verification(db: Session, code: str) -> dict[str, Any]:
    """Verify a certificate by its public code."""
    return certificates.verify_certificate(db, code)
