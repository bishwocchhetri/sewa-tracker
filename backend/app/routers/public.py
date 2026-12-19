"""Public, unauthenticated routes: catalog, tracking, verification and branding."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.core.config import settings
from app.core.deps import DbSession
from app.core.errors import not_found
from app.core.rate_limit import tracking_ip_limit, verify_ip_limit
from app.models import Municipality, Ward
from app.services import catalog, storage
from app.services.payments import available_gateways

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/config")
def public_config() -> dict[str, object]:
    """Public runtime flags for the SPA (demo helpers are never enabled in production)."""
    return {"demo_mode": settings.seed_demo_users and not settings.is_production, "app_name": settings.app_name, "phone_verification": settings.phone_verification}


@router.get("/municipalities")
def municipalities(db: DbSession) -> dict[str, object]:
    """List active municipalities and their wards."""
    items = catalog.list_municipalities(db)
    return {"items": items, "total": len(items)}


@router.get("/services")
def services(
    db: DbSession,
    municipality_id: Annotated[int | None, Query(gt=0)] = None,
    ward_id: Annotated[int | None, Query(gt=0)] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=40)] = None,
) -> dict[str, object]:
    """List the latest active version of available services."""
    items = catalog.list_public_services(db, municipality_id=municipality_id, ward_id=ward_id, search=search, category=category)
    return {"items": items, "total": len(items)}


@router.get("/payment-methods")
def payment_methods() -> dict[str, object]:
    """List payment gateways enabled in this environment (no secrets)."""
    return {"items": available_gateways()}


@router.get("/services/{service_id}")
def service_detail(service_id: int, db: DbSession) -> dict[str, object]:
    """Return one active service including its dynamic form schema."""
    data = catalog.get_public_service(db, service_id)
    if data is None:
        raise not_found("Service")
    return data


@router.get("/track/{tracking_code}", dependencies=[Depends(tracking_ip_limit)])
def track(tracking_code: str, db: DbSession) -> dict[str, object]:
    """Track a request with limited, non-personal information."""
    data = catalog.public_tracking(db, tracking_code)
    if data is None:
        raise not_found("Request")
    return data


@router.get("/verify/{verification_code}", dependencies=[Depends(verify_ip_limit)])
def verify(verification_code: str, db: DbSession) -> dict[str, object]:
    """Verify a certificate. Invalid codes return a clear not_found status."""
    return catalog.public_verification(db, verification_code)


@router.get("/municipalities/{municipality_id}/logo")
def municipality_logo(municipality_id: int, db: DbSession) -> Response:
    """Serve a municipality logo from private storage for public branding."""
    municipality = db.get(Municipality, municipality_id)
    if municipality is None or not municipality.logo_path:
        raise not_found("Logo")
    key = municipality.logo_path if municipality.logo_path.startswith("branding/") else f"branding/{municipality.logo_path}"
    try:
        data = storage.storage.read(key)
    except Exception:
        raise not_found("Logo") from None
    media = "image/png" if key.lower().endswith(".png") else "image/jpeg"
    return Response(content=data, media_type=media, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/wards/{ward_id}/signature")
def ward_signature(ward_id: int, db: DbSession) -> Response:
    """Serve a ward chairperson's signature image for certificate previews."""
    ward = db.get(Ward, ward_id)
    if ward is None or not ward.signature_path:
        raise not_found("Signature")
    key = ward.signature_path if ward.signature_path.startswith("branding/") else f"branding/{ward.signature_path}"
    try:
        data = storage.storage.read(key)
    except Exception:
        raise not_found("Signature") from None
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
