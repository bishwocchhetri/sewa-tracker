"""Super-admin routes: manage municipalities and municipality admins."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.deps import DbSession, SuperAdminUser
from app.core.encryption import encrypt_value
from app.core.errors import conflict, not_found, validation_error
from app.core.security import hash_password
from app.models import Municipality, NotificationTemplate, Request, User, Ward
from app.schemas import MunicipalityAdminIn, MunicipalityAdminUpdateIn, MunicipalityIn, MunicipalityUpdateIn
from app.services import admin as admin_service
from app.services import auth as auth_service
from app.services import notifications as notification_service
from app.services.audit import audit
from app.utils.nepali import is_valid_phone, normalize_phone

router = APIRouter(prefix="/super", tags=["super-admin"])


def _municipality_row(db: DbSession, m: Municipality) -> dict[str, Any]:
    wards = int(db.execute(select(func.count(Ward.id)).where(Ward.municipality_id == m.id)).scalar_one())
    admins = int(db.execute(select(func.count(User.id)).where(User.municipality_id == m.id, User.role == "municipality_admin", User.is_active.is_(True))).scalar_one())
    requests = int(db.execute(select(func.count(Request.id)).where(Request.municipality_id == m.id)).scalar_one())
    return {
        "id": m.id, "name_en": m.name_en, "name_ne": m.name_ne, "district": m.district, "province": m.province,
        "primary_color": m.primary_color, "address": m.address, "contact_email": m.contact_email, "contact_phone": m.contact_phone,
        "office_hours": m.office_hours, "is_active": m.is_active, "created_at": m.created_at,
        "counts": {"wards": wards, "admins": admins, "requests": requests},
    }


def _seed_notification_templates(db: DbSession, municipality_id: int) -> None:
    for status in notification_service.ALL_STATUSES:
        body_en, body_ne = notification_service.DEFAULT_TEMPLATES.get(status, ("", ""))
        db.add(NotificationTemplate(municipality_id=municipality_id, status=status, channel="in_app", body_en=body_en, body_ne=body_ne))


@router.get("/municipalities")
def list_municipalities(db: DbSession, admin: SuperAdminUser) -> dict[str, object]:
    """List every municipality with basic counts."""
    rows = db.execute(select(Municipality).order_by(Municipality.name_en)).scalars().all()
    items = [_municipality_row(db, m) for m in rows]
    return {"items": items, "total": len(items)}


@router.post("/municipalities", status_code=201)
def create_municipality(payload: MunicipalityIn, db: DbSession, admin: SuperAdminUser) -> dict[str, object]:
    """Create a municipality tenant and its default notification templates."""
    m = Municipality(
        name_en=payload.name_en, name_ne=payload.name_ne, district=payload.district, province=payload.province,
        primary_color=payload.primary_color.lower(), address=payload.address,
        contact_email=str(payload.contact_email) if payload.contact_email else "", contact_phone=payload.contact_phone,
        office_hours=payload.office_hours, is_active=True,
    )
    db.add(m)
    db.flush()
    _seed_notification_templates(db, m.id)
    audit(db, "municipality.created", "municipality", m.id, user=admin, municipality_id=m.id, details={"name_en": m.name_en})
    db.commit()
    db.refresh(m)
    return _municipality_row(db, m)


@router.patch("/municipalities/{municipality_id}")
def update_municipality(municipality_id: int, payload: MunicipalityUpdateIn, db: DbSession, admin: SuperAdminUser) -> dict[str, object]:
    """Update a municipality or activate/deactivate it."""
    m = db.get(Municipality, municipality_id)
    if m is None:
        raise not_found("Municipality")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field == "contact_email":
            m.contact_email = str(value) if value else ""
        elif field == "primary_color" and value:
            m.primary_color = str(value).lower()
        elif value is not None:
            setattr(m, field, value)
    audit(db, "municipality.updated", "municipality", m.id, user=admin, municipality_id=m.id, details={"fields": sorted(changes.keys())})
    db.commit()
    db.refresh(m)
    from app.core.cache import invalidate_prefix

    invalidate_prefix("public:services")
    return _municipality_row(db, m)


@router.delete("/municipalities/{municipality_id}")
def deactivate_municipality(municipality_id: int, db: DbSession, admin: SuperAdminUser) -> dict[str, str]:
    """Soft-delete (deactivate) a municipality."""
    m = db.get(Municipality, municipality_id)
    if m is None:
        raise not_found("Municipality")
    m.is_active = False
    audit(db, "municipality.deactivated", "municipality", m.id, user=admin, municipality_id=m.id)
    db.commit()
    return {"detail": "Municipality deactivated.", "code": "OK"}


def _admin_row(db: DbSession, user: User) -> dict[str, Any]:
    data = auth_service.serialize_user(user)
    data["municipality_name_en"] = user.municipality.name_en if user.municipality else ""
    return data


@router.get("/municipality-admins")
def list_municipality_admins(db: DbSession, admin: SuperAdminUser) -> dict[str, object]:
    """List all municipality admin accounts."""
    rows = db.execute(select(User).where(User.role == "municipality_admin").order_by(User.municipality_id, User.full_name_en)).scalars().all()
    items = [_admin_row(db, u) for u in rows]
    return {"items": items, "total": len(items)}


@router.post("/municipality-admins", status_code=201)
def create_municipality_admin(payload: MunicipalityAdminIn, db: DbSession, admin: SuperAdminUser) -> dict[str, object]:
    """Create a municipality admin account and return a one-time temporary password."""
    m = db.get(Municipality, payload.municipality_id)
    if m is None:
        raise validation_error("Municipality is invalid.", {"municipality_id": "Not found."})
    email = str(payload.email).strip().lower()
    if db.execute(select(User.id).where(User.email == email)).first():
        raise conflict("An account with this email already exists.", "EMAIL_TAKEN")
    phone = str(payload.phone or "").strip()
    if phone and not is_valid_phone(phone):
        raise validation_error("Enter a valid Nepali mobile number.", {"phone": "Invalid phone number."})
    password = admin_service._temporary_password()  # noqa: SLF001 - shared generator
    user = User(
        municipality_id=m.id, full_name_en=payload.full_name_en, full_name_ne=payload.full_name_ne, email=email,
        phone=encrypt_value(normalize_phone(phone) or "") if phone else None, password_hash=hash_password(password),
        role="municipality_admin", ward_id=None, is_active=True, preferred_language=payload.preferred_language,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("An account with this email already exists.", "EMAIL_TAKEN") from None
    audit(db, "municipality_admin.created", "user", user.id, user=admin, municipality_id=m.id, details={"email": email})
    db.commit()
    db.refresh(user)
    notification_service.send_email(email, "Your Sewa Tracker admin account", f"Sign in with {email} and change this temporary password immediately:\n{password}\n")
    return {"user": _admin_row(db, user), "temporary_password": password}


@router.patch("/municipality-admins/{user_id}")
def update_municipality_admin(user_id: int, payload: MunicipalityAdminUpdateIn, db: DbSession, admin: SuperAdminUser) -> dict[str, object]:
    """Update a municipality admin's profile, municipality or active state."""
    target = db.execute(select(User).where(User.id == user_id, User.role == "municipality_admin")).scalar_one_or_none()
    if target is None:
        raise not_found("Municipality admin")
    changes = payload.model_dump(exclude_unset=True)
    if "municipality_id" in changes and changes["municipality_id"] is not None:
        if db.get(Municipality, int(changes["municipality_id"])) is None:
            raise validation_error("Municipality is invalid.", {"municipality_id": "Not found."})
        target.municipality_id = int(changes["municipality_id"])
    for field in ("full_name_en", "full_name_ne"):
        if field in changes and changes[field] is not None:
            setattr(target, field, str(changes[field])[:160])
    if "is_active" in changes and changes["is_active"] is not None:
        target.is_active = bool(changes["is_active"])
        if not target.is_active:
            auth_service.revoke_all_for_user(db, target.id)
    audit(db, "municipality_admin.updated", "user", target.id, user=admin, municipality_id=target.municipality_id, details={"fields": sorted(changes.keys())})
    db.commit()
    db.refresh(target)
    return _admin_row(db, target)


@router.delete("/municipality-admins/{user_id}")
def deactivate_municipality_admin(user_id: int, db: DbSession, admin: SuperAdminUser) -> dict[str, str]:
    """Deactivate a municipality admin account."""
    target = db.execute(select(User).where(User.id == user_id, User.role == "municipality_admin")).scalar_one_or_none()
    if target is None:
        raise not_found("Municipality admin")
    target.is_active = False
    auth_service.revoke_all_for_user(db, target.id)
    audit(db, "municipality_admin.deactivated", "user", target.id, user=admin, municipality_id=target.municipality_id)
    db.commit()
    return {"detail": "Municipality admin deactivated.", "code": "OK"}
