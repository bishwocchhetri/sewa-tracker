"""Admin, super-admin, reports, audit immutability, staff queue, system and security tests."""
from __future__ import annotations

import io
from datetime import date
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet
from openpyxl import load_workbook
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DEV_FERNET_KEY, DEV_JWT_SECRET, DEV_SECRET_KEY, Settings, settings
from app.core.db import SessionLocal
from app.core.rate_limit import limiter
from app.models import AuditLog, Municipality
from app.seed import DEMO_PASSWORD
from tests.conftest import (
    PDF_BYTES,
    create_request,
    login,
    make_png,
    new_client,
)

ADMIN = "admin@shivrajmun.gov.np"
SUPER = "superadmin@sewa.gov.np"
CLERK = "clerk@shivrajmun.gov.np"
OFFICER = "officer@shivrajmun.gov.np"
CITIZEN = "citizen@example.com"


def _client(email: str, password: str = DEMO_PASSWORD):
    c = new_client()
    login(c, email, password)
    return c


def _new_service_payload(code: str = "test_service") -> dict:
    return {
        "code": code, "name_en": "Test Service", "name_ne": "परीक्षण सेवा",
        "description_en": "Created by a test", "description_ne": "परीक्षणबाट सिर्जना गरिएको",
        "category": "general", "fee_amount": 0, "requires_payment": False, "requires_officer_approval": True,
        "sla_days": 2, "required_documents": [],
        "form_schema": {"version": 1, "fields": [
            {"key": "applicant_full_name_ne", "type": "text", "label_en": "Full name", "label_ne": "पूरा नाम", "required": True}
        ]},
        "certificate_template_id": 1, "ward_ids": [1, 2], "is_verified": False,
    }


def test_admin_service_crud_activation_and_validation(client, seeded) -> None:
    """Admins can create, version, deactivate and reactivate services; bad input is rejected."""
    admin = _client(ADMIN)
    assert admin.get("/api/v1/admin/services").json()["total"] == 6
    created = admin.post("/api/v1/admin/services", json=_new_service_payload())
    assert created.status_code == 201, created.text
    data = created.json()
    assert data["version"] == 1 and data["is_active"] is True and data["is_verified"] is False
    assert ("DRAFT", "SUBMITTED") in {(t["from_status"], t["to_status"]) for t in data["transitions"]}
    assert admin.post("/api/v1/admin/services", json=_new_service_payload()).status_code == 409
    # Validation: no wards, bad template, paid with zero fee, invalid ward.
    bad = _new_service_payload("bad_service")
    bad["ward_ids"] = []
    assert admin.post("/api/v1/admin/services", json=bad).status_code == 422
    bad = _new_service_payload("bad_fee")
    bad["requires_payment"] = True
    bad["fee_amount"] = 0
    assert admin.post("/api/v1/admin/services", json=bad).status_code == 422
    bad = _new_service_payload("bad_template")
    bad["certificate_template_id"] = 9999
    assert admin.post("/api/v1/admin/services", json=bad).status_code == 422
    # New service appears in the public catalog.
    public = new_client().get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}")
    assert any(s["code"] == "test_service" for s in public.json()["items"])
    # Deactivate -> hidden, activate -> visible again.
    sid = data["id"]
    off = admin.post(f"/api/v1/admin/services/{sid}/deactivate")
    assert off.status_code == 200 and off.json()["is_active"] is False
    public = new_client().get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}")
    assert all(s["code"] != "test_service" for s in public.json()["items"])
    listed = admin.get("/api/v1/admin/services").json()["items"]
    assert all(s["code"] != "test_service" for s in listed)
    assert admin.get("/api/v1/public/services/999999").status_code == 404
    on = admin.post(f"/api/v1/admin/services/{sid}/activate")
    assert on.status_code == 200 and on.json()["is_active"] is True
    assert admin.delete(f"/api/v1/admin/services/{sid}").json()["code"] == "OK"


def test_admin_certificate_templates_preview_crud(client, seeded) -> None:
    """Templates can be edited, previewed with sample data, and deleted only when unused."""
    admin = _client(ADMIN)
    listed = admin.get("/api/v1/admin/certificate-templates").json()
    assert listed["total"] == 6
    template = listed["items"][0]
    preview = admin.post("/api/v1/admin/certificate-templates/preview", json={
        "html_template": template["html_template"], "service_id": 2, "ward_id": 1,
    })
    assert preview.status_code == 200, preview.text
    html = preview.json()["html"]
    assert "शिवराज नगरपालिका" in html and "राम बहादुर श्रेष्ठ" in html
    assert "data:image/png;base64," in html  # QR code
    created = admin.post("/api/v1/admin/certificate-templates", json={
        "name": "Custom Template", "html_template": "<html><body><h1>{{ municipality.name_en }}</h1><p>{{ certificate_no }}</p></body></html>",
    })
    assert created.status_code == 201
    tid = created.json()["id"]
    updated = admin.put(f"/api/v1/admin/certificate-templates/{tid}", json={
        "name": "Custom Template 2", "html_template": "<html><body><h1>{{ municipality.name_ne }}</h1><p>{{ tracking_code }}</p></body></html>",
    })
    assert updated.status_code == 200 and "शिवराज" in admin.post(
        "/api/v1/admin/certificate-templates/preview", json={"html_template": updated.json()["html_template"]}
    ).json()["html"]
    # Template in use cannot be deleted; unused can.
    used = admin.delete(f"/api/v1/admin/certificate-templates/{template['id']}")
    assert used.status_code == 409 and used.json()["code"] == "TEMPLATE_IN_USE"
    assert admin.delete(f"/api/v1/admin/certificate-templates/{tid}").status_code == 200
    # Broken Jinja renders a validation error, not a 500.
    broken = admin.post("/api/v1/admin/certificate-templates/preview", json={"html_template": "<p>{{ unclosed </p>"})
    assert broken.status_code in (200, 422)


def test_admin_wards_users_and_security_controls(client, seeded) -> None:
    """Ward CRUD, signature upload, staff invitations, 2FA reset, password reset and deactivation."""
    admin = _client(ADMIN)
    assert admin.get("/api/v1/admin/wards").json()["total"] == 11
    ward = admin.post("/api/v1/admin/wards", json={"ward_number": 12, "name_en": "Ward 12", "name_ne": "वडा १२", "chairperson_name_ne": "श्री परीक्षण"})
    assert ward.status_code == 201
    wid = ward.json()["id"]
    assert admin.post("/api/v1/admin/wards", json={"ward_number": 12, "name_en": "Dup", "name_ne": "डुप"}).status_code == 409
    patched = admin.patch(f"/api/v1/admin/wards/{wid}", json={"chairperson_name_ne": "श्री नयाँ अध्यक्ष"})
    assert patched.status_code == 200 and patched.json()["chairperson_name_ne"] == "श्री नयाँ अध्यक्ष"
    sig = admin.post(f"/api/v1/admin/wards/{wid}/signature", files={"file": ("sig.png", make_png(), "image/png")})
    assert sig.status_code == 200 and sig.json()["has_signature"] is True
    assert new_client().get(sig.json()["signature_url"]).status_code == 200
    bad_sig = admin.post(f"/api/v1/admin/wards/{wid}/signature", files={"file": ("sig.pdf", PDF_BYTES, "application/pdf")})
    assert bad_sig.status_code == 400
    # Unused ward can be deleted; a ward with history is deactivated instead.
    assert admin.delete(f"/api/v1/admin/wards/{wid}").status_code == 200
    linked = admin.delete("/api/v1/admin/wards/1")
    assert linked.status_code == 200 and linked.json()["code"] == "WARD_DEACTIVATED"
    admin.patch("/api/v1/admin/wards/1", json={"is_active": True})
    # Invite staff
    invite = admin.post("/api/v1/admin/users", json={
        "email": "new.clerk@shivrajmun.gov.np", "full_name_en": "New Clerk", "full_name_ne": "नयाँ सहायक", "role": "ward_clerk", "ward_id": 3,
    })
    assert invite.status_code == 201, invite.text
    temp = invite.json()["temporary_password"]
    assert len(temp) >= 10 and invite.json()["user"]["role"] == "ward_clerk"
    staff = _client("new.clerk@shivrajmun.gov.np", temp)
    assert staff.get("/api/v1/staff/requests").status_code == 200
    uid = invite.json()["user"]["id"]
    # Invalid role for this endpoint
    assert admin.post("/api/v1/admin/users", json={"email": "x@shivrajmun.gov.np", "full_name_en": "X", "role": "super_admin"}).status_code == 422
    # Ward staff require a ward
    assert admin.post("/api/v1/admin/users", json={"email": "noward@shivrajmun.gov.np", "full_name_en": "No Ward", "role": "ward_clerk"}).status_code == 422
    # Update, reset 2FA, admin reset password
    updated = admin.patch(f"/api/v1/admin/users/{uid}", json={"full_name_en": "Renamed Clerk", "ward_id": 4})
    assert updated.status_code == 200 and updated.json()["ward_id"] == 4
    assert admin.patch(f"/api/v1/admin/users/{uid}", json={"ward_id": None}).status_code == 422
    assert admin.post(f"/api/v1/admin/users/{uid}/reset-2fa").status_code == 200
    reset = admin.post(f"/api/v1/admin/users/{uid}/reset-password", json={"new_password": "ResetPass#2026"})
    assert reset.status_code == 200
    _client("new.clerk@shivrajmun.gov.np", "ResetPass#2026")
    # Deactivate: token no longer works and login is refused.
    deactivated = admin.patch(f"/api/v1/admin/users/{uid}", json={"is_active": False})
    assert deactivated.status_code == 200 and deactivated.json()["is_active"] is False
    assert staff.get("/api/v1/staff/requests").status_code == 401
    assert new_client().post("/api/v1/auth/login", json={"email": "new.clerk@shivrajmun.gov.np", "password": "ResetPass#2026"}).status_code == 401
    # Admin cannot deactivate themselves.
    me = admin.get("/api/v1/auth/me").json()
    assert admin.patch(f"/api/v1/admin/users/{me['id']}", json={"is_active": False}).status_code == 400


def test_admin_holidays_notification_templates_and_branding(client, seeded) -> None:
    """Holidays, notification templates and branding are editable and validated."""
    admin = _client(ADMIN)
    holidays = admin.get("/api/v1/admin/holidays").json()
    assert holidays["total"] >= 6
    assert all(h["date_ad"] for h in holidays["items"])
    added = admin.post("/api/v1/admin/holidays", json={"date_bs": "2083-10-01", "name_ne": "परीक्षण बिदा", "name_en": "Test Holiday"})
    assert added.status_code == 201 and added.json()["date_ad"] == "2027-01-15"
    assert admin.post("/api/v1/admin/holidays", json={"date_bs": "2083-10-01", "name_ne": "डुप", "name_en": "Dup"}).status_code == 409
    assert admin.post("/api/v1/admin/holidays", json={"date_bs": "2083-13-40", "name_ne": "गलत", "name_en": "Bad"}).status_code == 422
    assert admin.delete(f"/api/v1/admin/holidays/{added.json()['id']}").status_code == 200
    # Notification templates
    templates = admin.get("/api/v1/admin/notification-templates").json()
    assert templates["total"] == 11
    tpl = next(t for t in templates["items"] if t["status"] == "UNDER_REVIEW")
    updated = admin.put(f"/api/v1/admin/notification-templates/{tpl['id']}", json={
        "status": "UNDER_REVIEW", "channel": "in_app", "body_en": "Custom: {tracking_code} is being reviewed.", "body_ne": "नयाँ: {tracking_code} समीक्षामा छ।",
    })
    assert updated.status_code == 200 and updated.json()["body_en"].startswith("Custom:")
    assert admin.put(f"/api/v1/admin/notification-templates/{tpl['id']}", json={
        "status": "APPROVED", "channel": "in_app", "body_en": "x", "body_ne": "y",
    }).status_code == 422
    # Branding
    branding = admin.get("/api/v1/admin/branding").json()
    assert branding["primary_color"] == "#1d4ed8"
    changed = admin.put("/api/v1/admin/branding", json={
        "name_en": "Shivraj Municipality", "name_ne": "शिवराज नगरपालिका", "district": "Kapilvastu", "province": "Lumbini",
        "primary_color": "#0F766E", "address": "नयाँ ठेगाना", "contact_email": "hello@shivrajmun.gov.np", "contact_phone": "01-5555555",
        "office_hours": "Sun-Fri 10:00-17:00",
    })
    assert changed.status_code == 200 and changed.json()["primary_color"] == "#0f766e"
    logo = admin.post("/api/v1/admin/branding/logo", files={"file": ("logo.png", make_png(), "image/png")})
    assert logo.status_code == 200
    public_logo = new_client().get(f"/api/v1/public/municipalities/{seeded['municipality_id']}/logo")
    assert public_logo.status_code == 200 and public_logo.headers["content-type"] == "image/png"
    assert admin.put("/api/v1/admin/branding", json={"name_en": "X", "name_ne": "Y", "district": "D", "province": "P", "primary_color": "red"}).status_code == 422
    # Public municipalities reflects branding and active wards.
    public = new_client().get("/api/v1/public/municipalities").json()["items"]
    assert public[0]["primary_color"] == "#0f766e" and len(public[0]["wards"]) == 11


def test_admin_reports_exports_and_audit_logs(client, seeded) -> None:
    """Reports include live data; CSV/XLSX exports work; audit logs filter and are append-only."""
    citizen = _client(CITIZEN)
    create_request(citizen, "recommendation_letter")
    tax = create_request(citizen, "tax_clearance")
    pay = citizen.post(f"/api/v1/requests/{tax['id']}/pay", json={"gateway": "fake"}).json()
    parsed = urlparse(pay["payment_url"])
    q = parse_qs(parsed.query)
    new_client().get(f"{parsed.path}?txn={q['txn'][0]}&status=COMPLETE&sig={q['sig'][0]}")
    admin = _client(ADMIN)
    summary = admin.get("/api/v1/admin/reports/summary")
    assert summary.status_code == 200
    data = summary.json()
    assert data["total"] == 2 and data["fees_collected"] == 500.0
    statuses = {row["status"]: row["count"] for row in data["by_status"]}
    assert statuses.get("SUBMITTED") == 2
    assert any(row["code"] == "recommendation_letter" and row["total"] == 1 for row in data["by_service"])
    assert data["by_ward"][0]["ward_number"] == 1
    assert data["avg_processing_hours"] == 0.0
    fy = admin.get("/api/v1/admin/reports/summary?fiscal_year=2083")
    assert fy.status_code == 200 and fy.json()["date_from"] == "2026-07-17"
    assert admin.get("/api/v1/admin/reports/summary?fiscal_year=2000").status_code == 422
    assert admin.get("/api/v1/admin/reports/summary?date_from=2026-12-10&date_to=2026-12-01").status_code == 422
    bs_filtered = admin.get("/api/v1/admin/reports/summary?date_from_bs=2083-09-01&date_to_bs=2083-09-30")
    assert bs_filtered.status_code == 200 and bs_filtered.json()["total"] == 2
    csv_export = admin.get("/api/v1/admin/reports/export?format=csv")
    assert csv_export.status_code == 200 and "Sewa Tracker Report" in csv_export.text and "recommendation_letter" in csv_export.text
    xlsx = admin.get("/api/v1/admin/reports/export?format=xlsx")
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert "Summary" in wb.sheetnames and "Services" in wb.sheetnames
    # Audit logs + CSV export + filters
    logs = admin.get("/api/v1/admin/audit-logs?action=request.transition").json()
    assert logs["total"] >= 1 and all("transition" in i["action"] for i in logs["items"])
    assert admin.get("/api/v1/admin/audit-logs?entity=request&page_size=2").json()["items"]
    export = admin.get("/api/v1/admin/audit-logs/export?entity=request")
    assert export.status_code == 200 and "request.transition" in export.text
    # Database trigger blocks raw UPDATE and DELETE on audit_logs.
    with SessionLocal() as db:
        row = db.execute(select(AuditLog).order_by(AuditLog.id).limit(1)).scalar_one()
        audit_id = row.id
        original = row.action
        try:
            db.execute(text("UPDATE audit_logs SET action = 'tampered' WHERE id = :id"), {"id": audit_id})
            db.commit()
            raise AssertionError("UPDATE on audit_logs should be blocked")
        except SQLAlchemyError:
            db.rollback()
        try:
            db.execute(text("DELETE FROM audit_logs WHERE id = :id"), {"id": audit_id})
            db.commit()
            raise AssertionError("DELETE on audit_logs should be blocked")
        except SQLAlchemyError:
            db.rollback()
        row = db.get(AuditLog, audit_id)
        assert row.action == original
        # ORM-level guard
        row.action = "changed"
        try:
            db.commit()
            raise AssertionError("ORM update should be blocked")
        except RuntimeError:
            db.rollback()


def test_staff_queue_filters_bulk_notes_export_dashboard(client, seeded) -> None:
    """Queue filters, search, bulk transitions, internal notes, CSV export and dashboard stats."""
    citizen = _client(CITIZEN)
    first = create_request(citizen, "recommendation_letter", overrides={"applicant_full_name_ne": "खोजी नागरिक"})
    second = create_request(citizen, "residence_certificate")
    clerk = _client(CLERK)
    # Search by tracking code and by applicant name
    by_code = clerk.get(f"/api/v1/staff/requests?search={first['tracking_code']}").json()
    assert by_code["total"] == 1 and by_code["items"][0]["id"] == first["id"]
    by_name = clerk.get("/api/v1/staff/requests?search=खोजी").json()
    assert by_name["total"] == 1 and by_name["items"][0]["id"] == first["id"]
    # Status + service filters, sorting, pagination
    filtered = clerk.get("/api/v1/staff/requests?status=SUBMITTED&service_id=2&sort_by=created_at&sort_dir=desc&page_size=1").json()
    assert filtered["total"] >= 1 and len(filtered["items"]) == 1
    assert clerk.get("/api/v1/staff/requests?status=NONSENSE").status_code == 400
    # Claim and assigned-to-me filter
    assert clerk.post(f"/api/v1/staff/requests/{first['id']}/claim").status_code == 200
    mine = clerk.get("/api/v1/staff/requests?assigned_to=me").json()
    assert mine["total"] == 1 and mine["items"][0]["id"] == first["id"]
    # Internal note: staff see it, citizen does not.
    note = clerk.post(f"/api/v1/staff/requests/{first['id']}/notes", json={"body": "Citizen called about this request."})
    assert note.status_code == 200
    staff_detail = clerk.get(f"/api/v1/staff/requests/{first['id']}").json()
    assert staff_detail["notes"][0]["body"] == "Citizen called about this request."
    assert citizen.get(f"/api/v1/requests/{first['id']}").json()["notes"] == []
    # Bulk transition: safe edge succeeds; unsafe is rejected per item.
    bulk = clerk.post("/api/v1/staff/requests/bulk-transition", json={"request_ids": [first["id"], second["id"]], "to_status": "UNDER_REVIEW"})
    assert bulk.status_code == 200 and bulk.json()["succeeded"] == 2
    unsafe = clerk.post("/api/v1/staff/requests/bulk-transition", json={"request_ids": [first["id"]], "to_status": "COMPLETED"})
    assert unsafe.status_code == 200 and unsafe.json()["failed"] == 1
    assert unsafe.json()["results"][0]["code"] == "INVALID_TRANSITION"
    # Repeating the safe bulk transition fails because status changed.
    again = clerk.post("/api/v1/staff/requests/bulk-transition", json={"request_ids": [first["id"]], "to_status": "UNDER_REVIEW"})
    assert again.json()["failed"] == 1
    # Overdue filter: move one due date into the past.
    with SessionLocal() as db:
        from app.models import Request

        row = db.get(Request, first["id"])
        row.due_date = row.created_at.replace(year=2020)
        db.commit()
    overdue = clerk.get("/api/v1/staff/requests?overdue=true").json()
    assert overdue["total"] == 1 and overdue["items"][0]["is_overdue"] is True
    # Dashboard stats
    stats = clerk.get("/api/v1/staff/dashboard/stats").json()
    assert stats["cards"]["overdue"] >= 1
    assert stats["cards"]["in_review"] >= 2
    assert stats["by_service"] and len(stats["trend"]) == 8 and stats["overdue_list"]
    # Export CSV
    export = clerk.get("/api/v1/staff/requests/export?status=UNDER_REVIEW")
    assert export.status_code == 200 and first["tracking_code"] in export.text
    assert "text/csv" in export.headers["content-type"]
    # Date filter
    today = date.today().isoformat()
    dated = clerk.get(f"/api/v1/staff/requests?date_from={today}&date_to={today}").json()
    assert dated["total"] >= 2


def test_super_admin_municipality_and_admin_crud(client, seeded) -> None:
    """Super admin creates municipalities and their admins; no other role can."""
    super_admin = _client(SUPER)
    assert super_admin.get("/api/v1/super/municipalities").json()["total"] == 1
    created = super_admin.post("/api/v1/super/municipalities", json={
        "name_en": "Pilot Rural Municipality", "name_ne": "पायलट गाउँपालिका", "district": "Kaski", "province": "Gandaki",
        "primary_color": "#123456", "contact_email": "info@pilot.gov.np",
    })
    assert created.status_code == 201
    mid = created.json()["id"]
    assert super_admin.get("/api/v1/admin/notification-templates").status_code == 403
    upd = super_admin.patch(f"/api/v1/super/municipalities/{mid}", json={"office_hours": "10:00-17:00", "is_active": False})
    assert upd.status_code == 200 and upd.json()["is_active"] is False
    super_admin.patch(f"/api/v1/super/municipalities/{mid}", json={"is_active": True})
    admin_resp = super_admin.post("/api/v1/super/municipality-admins", json={
        "email": "pilot.admin@pilot.gov.np", "full_name_en": "Pilot Admin", "municipality_id": mid, "phone": "9812345670",
    })
    assert admin_resp.status_code == 201, admin_resp.text
    temp = admin_resp.json()["temporary_password"]
    assert super_admin.post("/api/v1/super/municipality-admins", json={
        "email": "pilot.admin@pilot.gov.np", "full_name_en": "Dup", "municipality_id": mid,
    }).status_code == 409
    assert super_admin.post("/api/v1/super/municipality-admins", json={
        "email": "bad@pilot.gov.np", "full_name_en": "Bad", "municipality_id": 99999,
    }).status_code == 422
    pilot_admin = _client("pilot.admin@pilot.gov.np", temp)
    # New tenant has its own notification templates and no services.
    assert pilot_admin.get("/api/v1/admin/notification-templates").json()["total"] == 11
    assert pilot_admin.get("/api/v1/admin/services").json()["total"] == 0
    assert super_admin.get("/api/v1/super/municipality-admins").json()["total"] == 2
    uid = admin_resp.json()["user"]["id"]
    patched = super_admin.patch(f"/api/v1/super/municipality-admins/{uid}", json={"full_name_en": "Pilot Admin Updated"})
    assert patched.status_code == 200 and patched.json()["full_name_en"] == "Pilot Admin Updated"
    assert super_admin.delete(f"/api/v1/super/municipality-admins/{uid}").status_code == 200
    assert super_admin.post("/api/v1/super/municipality-admins", json={
        "email": "x@pilot.gov.np", "full_name_en": "X", "municipality_id": mid, "phone": "bad",
    }).status_code == 422
    assert super_admin.delete(f"/api/v1/super/municipalities/{mid}").status_code == 200
    with SessionLocal() as db:
        assert db.get(Municipality, mid).is_active is False


def test_public_catalog_filters_service_detail_and_headers(client, seeded) -> None:
    """Public catalog search/filter works and every response carries security headers."""
    public = new_client()
    munis = public.get("/api/v1/public/municipalities").json()
    assert munis["total"] == 1 and len(munis["items"][0]["wards"]) == 11
    methods = public.get("/api/v1/public/payment-methods").json()["items"]
    assert "fake" in methods and "manual" in methods and "esewa" in methods and "khalti" in methods
    services = public.get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}").json()
    assert services["total"] == 6 and all(s["is_verified"] is False for s in services["items"])
    search = public.get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}&search=tax").json()
    assert search["total"] == 1 and search["items"][0]["code"] == "tax_clearance"
    cat = public.get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}&category=civil").json()
    assert cat["total"] == 4
    ward = public.get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}&ward_id=1").json()
    assert ward["total"] == 6
    assert public.get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}&ward_id=999").json()["total"] == 0
    detail = public.get("/api/v1/public/services/2")
    assert detail.status_code == 200 and detail.json()["form_schema"]["fields"]
    response = public.get("/api/v1/public/municipalities")
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "geolocation=()" in response.headers["permissions-policy"]
    assert response.headers["x-request-id"]
    # Unknown API paths return JSON, not the SPA.
    missing = public.get("/api/v1/does-not-exist")
    assert missing.status_code == 404 and missing.json()["code"] == "NOT_FOUND"


def test_system_endpoints_metrics_and_production_guard(client, seeded) -> None:
    """Health/readiness work, metrics need a token, and production refuses default secrets."""
    public = new_client()
    assert public.get("/api/v1/health").status_code == 200
    ready = public.get("/api/v1/ready")
    assert ready.status_code == 200 and ready.json()["database"] == "ok" and ready.json()["redis"] == "not_configured"
    assert public.get("/health").status_code == 200
    no_token = public.get("/api/v1/metrics")
    assert no_token.status_code == 403 and no_token.json()["code"] == "FORBIDDEN"
    metrics = public.get("/api/v1/metrics", headers={"X-Metrics-Token": settings.metrics_token})
    assert metrics.status_code == 200
    assert "sewa_http_requests_total" in metrics.text and "sewa_app_info" in metrics.text
    assert public.get("/metrics", headers={"X-Metrics-Token": settings.metrics_token}).status_code == 200
    # Production validation
    insecure = Settings(
        app_env="production", debug=True, secret_key=DEV_SECRET_KEY, jwt_secret=DEV_JWT_SECRET,
        fernet_keys=DEV_FERNET_KEY, cookie_secure=False, require_2fa_for_staff=False,
        metrics_token="dev-metrics-token", _env_file=None,
    )
    try:
        insecure.validate_production()
        raise AssertionError("Expected production validation to fail")
    except RuntimeError as exc:
        message = str(exc)
        assert "DEBUG" in message and "FERNET_KEYS" in message and "COOKIE_SECURE" in message
    secure = Settings(
        app_env="production", debug=False, secret_key="x" * 48, jwt_secret="y" * 48,
        fernet_keys=Fernet.generate_key().decode(), cookie_secure=True,
        require_2fa_for_staff=True, metrics_token="a-real-metrics-token", seed_demo_users=False, _env_file=None,
    )
    secure.validate_production()  # does not raise


def test_rate_limiting_on_tracking_and_register(seeded) -> None:
    """Rate limits return 429 with Retry-After after the configured number of requests."""
    limiter.reset()
    public = new_client()
    for _ in range(settings.tracking_limit):
        response = public.get("/api/v1/public/track/W1-2083-000001-XX")
        assert response.status_code == 404
    blocked = public.get("/api/v1/public/track/W1-2083-000001-XX")
    assert blocked.status_code == 429 and blocked.json()["code"] == "RATE_LIMITED"
    assert blocked.headers.get("retry-after")
    limiter.reset()
    for index in range(settings.register_limit):
        response = new_client().post("/api/v1/auth/register", json={
            "email": f"rate{index}@example.com", "password": "StrongPass#2026", "full_name_en": "Rate User",
            "municipality_id": seeded["municipality_id"], "ward_id": 1,
        })
        assert response.status_code == 201, response.text
    limited = new_client().post("/api/v1/auth/register", json={
        "email": "rate-final@example.com", "password": "StrongPass#2026", "full_name_en": "Rate User",
        "municipality_id": seeded["municipality_id"], "ward_id": 1,
    })
    assert limited.status_code == 429 and limited.json()["code"] == "RATE_LIMITED"
    limiter.reset()
