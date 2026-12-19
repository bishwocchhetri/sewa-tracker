"""Authorization and IDOR tests: citizen/citizen, ward/ward, municipality/municipality, roles."""
from __future__ import annotations

from app.core.config import settings
from app.seed import DEMO_PASSWORD
from tests.conftest import (
    PDF_BYTES,
    build_form_data,
    create_request,
    get_service,
    login,
    new_client,
    register_citizen,
)
from app.core.db import SessionLocal

CITIZEN = "citizen@example.com"
CLERK = "clerk@shivrajmun.gov.np"
OFFICER = "officer@shivrajmun.gov.np"
ADMIN = "admin@shivrajmun.gov.np"
SUPER = "superadmin@sewa.gov.np"


def _invite_staff(admin_client, email: str, role: str, ward_id: int | None) -> str:
    payload = {"email": email, "full_name_en": f"Test {role}", "role": role}
    if ward_id:
        payload["ward_id"] = ward_id
    response = admin_client.post("/api/v1/admin/users", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["temporary_password"]


def test_citizen_cannot_read_or_change_another_citizens_request(client, seeded) -> None:
    """Citizen B gets 404 for every operation on citizen A's request."""
    a = new_client()
    register_citizen(a, "alice@example.com")
    req = create_request(a, "recommendation_letter", submit=False)
    rid = req["id"]
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        form = build_form_data(service.form_schema)
    assert a.put(f"/api/v1/requests/{rid}", json={"form_data": form}).status_code == 200
    doc = a.post(
        f"/api/v1/requests/{rid}/documents", data={"doc_type": "citizenship_copy"},
        files={"file": ("cit.pdf", PDF_BYTES, "application/pdf")},
    ).json()
    b = new_client()
    register_citizen(b, "bob@example.com")
    assert b.get(f"/api/v1/requests/{rid}").status_code == 404
    assert b.get(f"/api/v1/requests/{rid}/history").status_code == 404
    assert b.put(f"/api/v1/requests/{rid}", json={"form_data": form}).status_code == 404
    assert b.post(f"/api/v1/requests/{rid}/submit").status_code == 404
    assert b.post(f"/api/v1/requests/{rid}/cancel").status_code == 404
    assert b.post(f"/api/v1/requests/{rid}/documents", data={"doc_type": "photo"}, files={"file": ("p.png", b"x", "image/png")}).status_code == 404
    assert b.delete(f"/api/v1/requests/{rid}/documents/{doc['id']}").status_code == 404
    assert b.get(f"/api/v1/requests/{rid}/documents/{doc['id']}/download").status_code == 404
    assert b.get(f"/api/v1/requests/{rid}/certificate").status_code == 404
    assert b.post(f"/api/v1/requests/{rid}/pay", json={"gateway": "fake"}).status_code == 404
    assert b.post(f"/api/v1/requests/{rid}/feedback", json={"rating": 5}).status_code == 404
    assert all(item["id"] != rid for item in b.get("/api/v1/requests/mine").json()["items"])
    # B also cannot copy A's rejected request.
    with SessionLocal() as db:
        from app.models import Request

        row = db.get(Request, rid)
        row.status = "REJECTED"
        db.commit()
    assert b.post("/api/v1/requests", json={"copy_from_id": rid}).status_code == 404


def test_ward_staff_cannot_see_or_act_on_another_wards_requests(client, seeded) -> None:
    """A clerk in Ward 2 cannot list, read, claim, transition or verify Ward 1 requests."""
    admin = new_client()
    login(admin, ADMIN, DEMO_PASSWORD)
    temp = _invite_staff(admin, "clerk.ward2@shivrajmun.gov.np", "ward_clerk", 2)
    ward2 = new_client()
    login(ward2, "clerk.ward2@shivrajmun.gov.np", temp)
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter")
    rid = req["id"]
    # Ward 2 queue is empty.
    queue = ward2.get("/api/v1/staff/requests").json()
    assert queue["total"] == 0
    # Even an explicit ward_id filter cannot widen a ward clerk's scope.
    widened = ward2.get("/api/v1/staff/requests?ward_id=1").json()
    assert widened["total"] == 0
    assert ward2.get(f"/api/v1/staff/requests/{rid}").status_code == 404
    assert ward2.post(f"/api/v1/staff/requests/{rid}/claim").status_code == 404
    assert ward2.post(f"/api/v1/staff/requests/{rid}/transition", json={"to_status": "UNDER_REVIEW"}).status_code == 404
    assert ward2.post(f"/api/v1/staff/requests/{rid}/notes", json={"body": "sneaky"}).status_code == 404
    assert ward2.get(f"/api/v1/staff/requests/{rid}/documents/1/download").status_code == 404
    assert ward2.get(f"/api/v1/staff/requests/{rid}/certificate").status_code == 404
    # Ward 1 clerk sees it.
    clerk = new_client()
    login(clerk, CLERK, DEMO_PASSWORD)
    assert clerk.get("/api/v1/staff/requests").json()["total"] == 1
    assert clerk.get(f"/api/v1/staff/requests/{rid}").status_code == 200


def test_municipality_isolation(client, seeded) -> None:
    """Another municipality's admin, staff and citizens cannot touch Shivraj data."""
    super_admin = new_client()
    login(super_admin, SUPER, DEMO_PASSWORD)
    created = super_admin.post("/api/v1/super/municipalities", json={
        "name_en": "Second Municipality", "name_ne": "दोस्रो नगरपालिका", "district": "Lalitpur", "province": "Bagmati",
    })
    assert created.status_code == 201, created.text
    mid2 = created.json()["id"]
    admin2_resp = super_admin.post("/api/v1/super/municipality-admins", json={
        "email": "admin2@second.gov.np", "full_name_en": "Second Admin", "municipality_id": mid2,
    })
    assert admin2_resp.status_code == 201, admin2_resp.text
    admin2 = new_client()
    login(admin2, "admin2@second.gov.np", admin2_resp.json()["temporary_password"])
    ward2 = admin2.post("/api/v1/admin/wards", json={"ward_number": 1, "name_en": "Ward 1", "name_ne": "वडा १"})
    assert ward2.status_code == 201
    temp = _invite_staff(admin2, "clerk2@second.gov.np", "ward_clerk", ward2.json()["id"])
    clerk2 = new_client()
    login(clerk2, "clerk2@second.gov.np", temp)
    # Shivraj citizen + ward 1 request
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter")
    rid = req["id"]
    # Second-municipality clerk cannot see Shivraj requests.
    assert clerk2.get("/api/v1/staff/requests").json()["total"] == 0
    assert clerk2.get(f"/api/v1/staff/requests/{rid}").status_code == 404
    assert clerk2.post(f"/api/v1/staff/requests/{rid}/transition", json={"to_status": "UNDER_REVIEW"}).status_code == 404
    # Second-municipality admin cannot read or edit Shivraj services, users, templates, branding.
    assert admin2.get("/api/v1/admin/services").json()["total"] == 0
    assert admin2.get("/api/v1/admin/services/2").status_code == 404
    patch_payload = {
        "code": "recommendation_letter", "name_en": "Hijacked", "name_ne": "ह्याक", "category": "general",
        "fee_amount": 0, "requires_payment": False, "requires_officer_approval": True, "sla_days": 2,
        "required_documents": [], "form_schema": {"fields": []}, "ward_ids": [1],
    }
    assert admin2.patch("/api/v1/admin/services/2", json=patch_payload).status_code == 404
    assert admin2.get("/api/v1/admin/users").json()["total"] == 2  # only their own admin + clerk
    assert admin2.get("/api/v1/admin/wards").json()["total"] == 1
    assert admin2.get("/api/v1/admin/certificate-templates").json()["total"] == 0
    assert admin2.get("/api/v1/admin/reports/summary").json()["total"] == 0
    # Second-municipality citizen cannot start a request on Shivraj's service.
    citizen2 = new_client()
    register_citizen(citizen2, "citizen2@second.gov.np", municipality_id=mid2, ward_id=ward2.json()["id"], phone="9800000099")
    bad = citizen2.post("/api/v1/requests", json={"service_id": 2, "ward_id": 1})
    assert bad.status_code == 404
    # Shivraj admin cannot manage the second municipality.
    namuna_admin = new_client()
    login(namuna_admin, ADMIN, DEMO_PASSWORD)
    assert namuna_admin.get("/api/v1/super/municipalities").status_code == 403
    assert namuna_admin.patch(f"/api/v1/super/municipalities/{mid2}", json={"name_en": "Hacked"}).status_code == 403


def test_role_boundaries_and_unauthenticated_access(client, seeded) -> None:
    """Every route family rejects the wrong role and missing/invalid tokens."""
    anon = new_client()
    assert anon.get("/api/v1/requests/mine").status_code == 401
    assert anon.get("/api/v1/staff/requests").status_code == 401
    assert anon.get("/api/v1/admin/services").status_code == 401
    assert anon.get("/api/v1/super/municipalities").status_code == 401
    assert anon.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    assert citizen.get("/api/v1/staff/requests").status_code == 403
    assert citizen.get("/api/v1/admin/services").status_code == 403
    assert citizen.get("/api/v1/super/municipalities").status_code == 403
    clerk = new_client()
    login(clerk, CLERK, DEMO_PASSWORD)
    assert clerk.get("/api/v1/admin/services").status_code == 403
    assert clerk.get("/api/v1/super/municipalities").status_code == 403
    assert clerk.get("/api/v1/admin/audit-logs").status_code == 403
    officer = new_client()
    login(officer, OFFICER, DEMO_PASSWORD)
    assert officer.get("/api/v1/admin/services").status_code == 403
    admin = new_client()
    login(admin, ADMIN, DEMO_PASSWORD)
    assert admin.get("/api/v1/super/municipalities").status_code == 403
    assert admin.post("/api/v1/requests", json={"service_id": 2, "ward_id": 1}).status_code == 403
    super_admin = new_client()
    login(super_admin, SUPER, DEMO_PASSWORD)
    assert super_admin.get("/api/v1/admin/services").status_code == 403
    assert super_admin.get("/api/v1/staff/requests").status_code == 403
    assert super_admin.get("/api/v1/requests/mine").status_code == 403


def test_mandatory_2fa_for_staff_when_enabled(client, seeded, monkeypatch) -> None:
    """When REQUIRE_2FA_FOR_STAFF is on, staff without TOTP get 403 TOTP_SETUP_REQUIRED."""
    monkeypatch.setattr(settings, "require_2fa_for_staff", True)
    clerk = new_client()
    login(clerk, CLERK, DEMO_PASSWORD)
    response = clerk.get("/api/v1/staff/requests")
    assert response.status_code == 403 and response.json()["code"] == "TOTP_SETUP_REQUIRED"
    assert clerk.get("/api/v1/auth/me").status_code == 200
    assert clerk.post("/api/v1/auth/2fa/setup").status_code == 200
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    assert citizen.get("/api/v1/requests/mine").status_code == 200


def test_staff_cannot_see_drafts_or_claim_twice(client, seeded) -> None:
    """Drafts are private; a request claimed by one clerk cannot be claimed by another."""
    admin = new_client()
    login(admin, ADMIN, DEMO_PASSWORD)
    temp = _invite_staff(admin, "clerk1b@shivrajmun.gov.np", "ward_clerk", 1)
    clerk2 = new_client()
    login(clerk2, "clerk1b@shivrajmun.gov.np", temp)
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    draft = create_request(citizen, "recommendation_letter", submit=False)
    clerk = new_client()
    login(clerk, CLERK, DEMO_PASSWORD)
    assert clerk.get(f"/api/v1/staff/requests/{draft['id']}").status_code == 404
    req = create_request(citizen, "recommendation_letter")
    assert clerk.post(f"/api/v1/staff/requests/{req['id']}/claim").status_code == 200
    second = clerk2.post(f"/api/v1/staff/requests/{req['id']}/claim")
    assert second.status_code == 409 and second.json()["code"] == "ALREADY_CLAIMED"
    # Admin can view the whole municipality queue.
    queue = admin.get("/api/v1/staff/requests").json()
    assert queue["total"] >= 1
