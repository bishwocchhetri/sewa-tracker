"""Shared pytest fixtures and helpers for the Sewa Tracker backend tests."""
from __future__ import annotations

import io
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

import pytest

# Environment must be configured before importing the application.
_TEST_ROOT = Path(tempfile.gettempdir()) / f"sewa_tracker_test_{os.getpid()}"
_TEST_DB = _TEST_ROOT / "test.db"
_TEST_STORAGE = _TEST_ROOT / "storage"
_TEST_ROOT.mkdir(parents=True, exist_ok=True)
os.environ.update(
    {
        "APP_ENV": "test",
        "DEBUG": "true",
        "DATABASE_URL": f"sqlite:///{_TEST_DB}",
        "STORAGE_DIR": str(_TEST_STORAGE),
        "PUBLIC_URL": "http://testserver",
        "FRONTEND_URL": "http://testserver",
        "SECRET_KEY": "test-secret-key-0123456789abcdef0123456789abcdef",
        "JWT_SECRET": "test-jwt-secret-0123456789abcdef0123456789abcdef",
        "FERNET_KEYS": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        "TRACKING_SECRET": "test-tracking-secret-0123456789abcdef",
        "METRICS_TOKEN": "test-metrics-token",
        "COOKIE_SECURE": "false",
        "REQUIRE_2FA_FOR_STAFF": "false",
        "RATE_LIMIT_ENABLED": "true",
        "MAX_UPLOAD_BYTES": "5242880",
        "PHONE_VERIFICATION": "false",
        "SMTP_HOST": "",
        "CLAMAV_HOST": "",
        "REDIS_URL": "",
        "PAYMENT_GATEWAY": "fake",
        "FAKE_GATEWAY_SECRET": "test-fake-gateway-secret",
    }
)

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.cache import reset_cache  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.db import SessionLocal, engine  # noqa: E402
from app.core.metrics import reset_metrics  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Service, User  # noqa: E402
from app.seed import DEMO_PASSWORD, seed_database  # noqa: E402
from app.services import forms, storage  # noqa: E402

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


def pytest_sessionfinish(session: Any, exitstatus: int) -> None:
    """Remove temporary test files after the run."""
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)


@pytest.fixture(autouse=True)
def reset_database() -> Any:
    """Create a clean schema, storage directory and limiter for every test."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    from app.core.db import install_audit_guards

    install_audit_guards(engine)
    shutil.rmtree(_TEST_STORAGE, ignore_errors=True)
    _TEST_STORAGE.mkdir(parents=True, exist_ok=True)
    storage.set_storage(storage.LocalStorage(settings.storage_dir))
    limiter.reset()
    reset_cache()
    reset_metrics()
    yield


@pytest.fixture
def seeded() -> dict[str, Any]:
    """Seed the demo municipality and return its ids."""
    with SessionLocal() as db:
        return seed_database(db)


@pytest.fixture
def client() -> Any:
    """A TestClient with its own cookie jar."""
    with TestClient(app, base_url="http://testserver") as test_client:
        yield test_client


def new_client() -> TestClient:
    """Create another independent client (for multi-user tests)."""
    return TestClient(app, base_url="http://testserver")


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD, totp_code: str | None = None) -> dict[str, Any]:
    """Log in and attach the access token to the client's default headers."""
    payload: dict[str, Any] = {"email": email, "password": password}
    if totp_code:
        payload["totp_code"] = totp_code
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200, response.text
    data = response.json()
    if data.get("access_token"):
        client.headers.update({"Authorization": f"Bearer {data['access_token']}"})
    return data


def csrf_headers(client: TestClient) -> dict[str, str]:
    """Return the CSRF header matching the client's CSRF cookie."""
    token = client.cookies.get("sewa_csrf")
    return {"X-CSRF-Token": token or ""}


def register_citizen(
    client: TestClient,
    email: str | None = None,
    *,
    municipality_id: int = 1,
    ward_id: int | None = 1,
    full_name_en: str = "Test Citizen",
    full_name_ne: str = "परीक्षण नागरिक",
    phone: str = "9800000011",
    password: str = "StrongPass#2026",
) -> dict[str, Any]:
    """Register a citizen and attach the access token."""
    email = email or f"citizen-{uuid.uuid4().hex[:10]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name_en": full_name_en,
            "full_name_ne": full_name_ne,
            "phone": phone,
            "municipality_id": municipality_id,
            "ward_id": ward_id,
            "preferred_language": "ne",
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()
    client.headers.update({"Authorization": f"Bearer {data['access_token']}"})
    data["email"] = email
    data["password"] = password
    return data


def get_service(db: Any, code: str) -> Service:
    """Return the latest active version of a service by code."""
    service = db.execute(
        select(Service).where(Service.code == code, Service.is_active.is_(True)).order_by(Service.version.desc()).limit(1)
    ).scalar_one()
    return service


def build_form_data(schema: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fill required visible fields with valid fake values, then apply overrides."""
    overrides = overrides or {}
    data: dict[str, Any] = {}
    for field in schema.get("fields", []):
        key = field["key"]
        if key in overrides:
            data[key] = overrides[key]
            continue
        if not forms.is_field_visible(field, data):
            continue
        if not field.get("required"):
            continue
        ftype = field["type"]
        if ftype == "text":
            if key.endswith("_ne"):
                data[key] = "परीक्षण मान"
            elif key == "citizenship_issue_district":
                data[key] = "Kathmandu"
            else:
                data[key] = "Test Value"
        elif ftype == "textarea":
            data[key] = "परीक्षण प्रयोजनको विवरण"
        elif ftype == "number":
            data[key] = 1
        elif ftype == "date_bs":
            data[key] = "2083-09-03"
        elif ftype in ("select", "radio"):
            data[key] = field["options"][0]["value"]
        elif ftype == "checkbox":
            data[key] = [field["options"][0]["value"]] if field.get("options") else True
        elif ftype == "phone":
            data[key] = "9800000001"
        elif ftype == "citizenship_number":
            data[key] = "01-02-000001-00001"
        elif ftype == "address":
            data[key] = {"province": "Lumbini", "district": "Kapilvastu", "municipality": "Shivraj Municipality", "ward": "1", "tole": "Test Tole"}
        elif ftype == "file":
            continue
    # Apply overrides for hidden fields too, then fill any newly visible required fields.
    for field in schema.get("fields", []):
        key = field["key"]
        if key in overrides:
            data[key] = overrides[key]
        elif field.get("required") and key not in data and forms.is_field_visible(field, data) and field["type"] != "file":
            data[key] = build_form_data({"fields": [field]}, {}).get(key)
    return data


def upload_required_docs(client: TestClient, request_id: int, service: Service, *, skip: set[str] | None = None) -> list[dict[str, Any]]:
    """Upload a small valid PDF for each required document type."""
    skip = skip or set()
    uploaded: list[dict[str, Any]] = []
    for doc in service.required_documents or []:
        if not doc.get("required", True) or doc["key"] in skip:
            continue
        response = client.post(
            f"/api/v1/requests/{request_id}/documents",
            data={"doc_type": doc["key"]},
            files={"file": (f"{doc['key']}.pdf", PDF_BYTES, "application/pdf")},
        )
        assert response.status_code == 201, response.text
        uploaded.append(response.json())
    return uploaded


def create_request(
    client: TestClient,
    service_code: str,
    *,
    ward_id: int = 1,
    overrides: dict[str, Any] | None = None,
    submit: bool = True,
    upload_docs: bool = True,
) -> dict[str, Any]:
    """Create a request for a service, fill the form, upload docs and optionally submit."""
    with SessionLocal() as db:
        service = get_service(db, service_code)
        schema = service.form_schema
        service_id = service.id
        form_data = build_form_data(schema, overrides)
        service_obj = service
    response = client.post("/api/v1/requests", json={"service_id": service_id, "ward_id": ward_id})
    assert response.status_code == 201, response.text
    req = response.json()
    request_id = req["id"]
    response = client.put(f"/api/v1/requests/{request_id}", json={"form_data": form_data})
    assert response.status_code == 200, response.text
    if upload_docs:
        upload_required_docs(client, request_id, service_obj)
    if submit:
        response = client.post(f"/api/v1/requests/{request_id}/submit")
        assert response.status_code == 200, response.text
        return response.json()
    return response.json()


def make_pdf_with_eicar() -> bytes:
    """Return a valid-looking PDF that embeds the harmless EICAR test string."""
    return b"%PDF-1.4\n% X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


def make_jpeg_with_exif() -> bytes:
    """Create a small JPEG with an EXIF comment to test metadata stripping."""
    image = Image.new("RGB", (64, 64), (30, 80, 200))
    exif = Image.Exif()
    exif[0x010E] = "secret-location"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def make_png() -> bytes:
    """Create a small valid PNG."""
    image = Image.new("RGB", (32, 32), (200, 30, 60))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def db_user(email: str) -> User:
    """Fetch a user row directly from the database."""
    with SessionLocal() as db:
        return db.execute(select(User).where(User.email == email)).scalar_one()
