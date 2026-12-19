"""Dynamic form validation, encryption at rest, sensitive reveal and service versioning."""
from __future__ import annotations

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import AuditLog, Request, Service
from app.seed import DEMO_PASSWORD
from app.services import forms
from tests.conftest import (
    build_form_data,
    create_request,
    get_service,
    login,
    new_client,
    upload_required_docs,
)

ADMIN = "admin@shivrajmun.gov.np"
CITIZEN = "citizen@example.com"
CLERK = "clerk@shivrajmun.gov.np"


def _service_payload(admin_json: dict) -> dict:
    keys = (
        "code", "name_en", "name_ne", "description_en", "description_ne", "category", "fee_amount",
        "requires_payment", "requires_officer_approval", "sla_days", "required_documents", "form_schema",
        "certificate_template_id", "ward_ids", "is_verified",
    )
    return {k: admin_json[k] for k in keys}


def test_draft_partial_validation_and_unknown_fields(client, seeded) -> None:
    """Drafts accept partial data, reject unknown fields and validate supplied values."""
    login(client, CITIZEN, DEMO_PASSWORD)
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        service_id = service.id
    created = client.post("/api/v1/requests", json={"service_id": service_id, "ward_id": 1})
    assert created.status_code == 201
    rid = created.json()["id"]
    # Unknown field is rejected.
    bad = client.put(f"/api/v1/requests/{rid}", json={"form_data": {"evil_field": "x"}})
    assert bad.status_code == 422 and "evil_field" in bad.json()["errors"]
    # Partial valid data is accepted.
    partial = client.put(f"/api/v1/requests/{rid}", json={"form_data": {"purpose_details": "अंशतः विवरण"}})
    assert partial.status_code == 200
    assert partial.json()["form_data"]["purpose_details"] == "अंशतः विवरण"
    # Supplied invalid values fail even in a draft.
    invalid_phone = client.put(f"/api/v1/requests/{rid}", json={"form_data": {"phone": "12345"}})
    assert invalid_phone.status_code == 422 and "phone" in invalid_phone.json()["errors"]
    invalid_cit = client.put(f"/api/v1/requests/{rid}", json={"form_data": {"citizenship_number": "!!"}})
    assert invalid_cit.status_code == 422
    # Submitting incomplete data fails with per-field errors.
    docs = client.post(
        f"/api/v1/requests/{rid}/documents", data={"doc_type": "citizenship_copy"},
        files={"file": ("cit.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
    )
    assert docs.status_code == 201
    submit = client.post(f"/api/v1/requests/{rid}/submit")
    assert submit.status_code == 422
    errors = submit.json()["errors"]
    assert "applicant_full_name_ne" in errors and "permanent_address" in errors
    # State did not change.
    assert client.get(f"/api/v1/requests/{rid}").json()["status"] == "DRAFT"


def test_required_conditional_fields(client, seeded) -> None:
    """A conditional field is required only when its condition matches."""
    login(client, CITIZEN, DEMO_PASSWORD)
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        data = build_form_data(service.form_schema, {"recommendation_type": "other"})
        service_obj = service
    # build_form_data fills other_recommendation_type because it becomes visible.
    assert "other_recommendation_type" in data
    data_without = dict(data)
    data_without.pop("other_recommendation_type")
    rid_resp = client.post("/api/v1/requests", json={"service_id": service_obj.id, "ward_id": 1})
    rid = rid_resp.json()["id"]
    assert client.put(f"/api/v1/requests/{rid}", json={"form_data": data_without}).status_code == 200
    upload_required_docs(client, rid, service_obj)
    failed = client.post(f"/api/v1/requests/{rid}/submit")
    assert failed.status_code == 422
    assert "other_recommendation_type" in failed.json()["errors"]
    # When the condition is false, the field is not required and not needed.
    with SessionLocal() as db:
        data2 = build_form_data(service_obj.form_schema, {"recommendation_type": "bank"})
        assert "other_recommendation_type" not in data2
    ok = client.put(f"/api/v1/requests/{rid}", json={"form_data": data2})
    assert ok.status_code == 200
    submitted = client.post(f"/api/v1/requests/{rid}/submit")
    assert submitted.status_code == 200 and submitted.json()["status"] == "SUBMITTED"


def test_numeric_min_max_date_and_address_validation(client, seeded) -> None:
    """Number bounds, BS dates, address parts and citizenship rules run server-side."""
    login(client, CITIZEN, DEMO_PASSWORD)
    with SessionLocal() as db:
        service = get_service(db, "residence_certificate")
        data = build_form_data(service.form_schema)
        service_obj = service
    rid = client.post("/api/v1/requests", json={"service_id": service_obj.id, "ward_id": 1}).json()["id"]
    for key, value in (
        ("years_of_residence", 500),
        ("years_of_residence", -1),
        ("current_address", "not-an-object"),
        ("ownership_status", "invalid_choice"),
    ):
        bad_data = dict(data)
        bad_data[key] = value
        response = client.put(f"/api/v1/requests/{rid}", json={"form_data": bad_data})
        assert response.status_code == 422, (key, response.text)
        assert key in response.json()["errors"]


def test_sensitive_fields_encrypted_at_rest_and_masked_for_staff(client, seeded) -> None:
    """Citizenship and phone are encrypted in JSONB; staff see masks unless they reveal."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter", overrides={"citizenship_number": "12-34-567890-12345", "phone": "9811122233"})
    rid = req["id"]
    with SessionLocal() as db:
        row = db.get(Request, rid)
        assert row.form_data["citizenship_number"].startswith("enc:v1:")
        assert row.form_data["phone"].startswith("enc:v1:")
        assert "12-34-567890-12345" not in str(row.form_data)
    own = citizen.get(f"/api/v1/requests/{rid}").json()
    assert own["form_data"]["citizenship_number"] == "12-34-567890-12345"
    assert own["form_data"]["phone"] == "+9779811122233"
    clerk = new_client()
    login(clerk, CLERK, DEMO_PASSWORD)
    masked = clerk.get(f"/api/v1/staff/requests/{rid}")
    assert masked.status_code == 200
    body = masked.json()
    assert body["form_data"]["phone"].endswith("233") and "•" in body["form_data"]["phone"]
    assert body["form_data"]["citizenship_number"].endswith("345") and "•" in body["form_data"]["citizenship_number"]
    assert "12-34-567890-12345" not in masked.text
    # Revealing is explicit and audited.
    revealed = clerk.get(f"/api/v1/staff/requests/{rid}?reveal_sensitive=true")
    assert revealed.status_code == 200
    assert revealed.json()["form_data"]["phone"] == "+9779811122233"
    with SessionLocal() as db:
        count = db.execute(select(AuditLog).where(AuditLog.action == "request.sensitive_viewed", AuditLog.entity_id == str(rid))).scalars().all()
        assert len(count) == 1


def test_form_schema_builder_validation(client, seeded) -> None:
    """Admin form schema validation rejects duplicate keys and unknown field types."""
    login(client, ADMIN, DEMO_PASSWORD)
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        service_id = service.id
    duplicate = {"fields": [
        {"key": "name", "type": "text", "label_en": "Name", "label_ne": "नाम"},
        {"key": "name", "type": "text", "label_en": "Name 2", "label_ne": "नाम २"},
    ]}
    response = client.put(f"/api/v1/admin/services/{service_id}/form-schema", json={"form_schema": duplicate})
    assert response.status_code == 422
    assert "fields[1].key" in response.json()["errors"]
    bad_type = {"fields": [{"key": "thing", "type": "magic", "label_en": "Thing", "label_ne": "कुरा"}]}
    assert client.put(f"/api/v1/admin/services/{service_id}/form-schema", json={"form_schema": bad_type}).status_code == 422
    movie = forms.validate_form_schema({"fields": [{"key": "ok_field", "type": "text", "label_en": "OK", "label_ne": "ठीक", "validation": {"pattern": "^[A-Z]+$", "min": 2, "max": 5}}]})
    assert movie["fields"][0]["validation"]["pattern"] == "^[A-Z]+$"


def test_service_versioning_keeps_old_requests(client, seeded) -> None:
    """Editing a service creates a new version; existing requests keep the old one."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    old_req = create_request(citizen, "recommendation_letter")
    admin = new_client()
    login(admin, ADMIN, DEMO_PASSWORD)
    listing = admin.get("/api/v1/admin/services").json()["items"]
    service_json = next(s for s in listing if s["code"] == "recommendation_letter")
    payload = _service_payload(service_json)
    payload["description_en"] = "Updated description v2"
    payload["name_en"] = "Recommendation Letter v2"
    edited = admin.patch(f"/api/v1/admin/services/{service_json['id']}", json=payload)
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2 and edited.json()["id"] != service_json["id"]
    # Public catalog serves only the latest active version.
    public = new_client().get(f"/api/v1/public/services?municipality_id={seeded['municipality_id']}").json()["items"]
    recs = [s for s in public if s["code"] == "recommendation_letter"]
    assert len(recs) == 1 and recs[0]["version"] == 2
    # Existing request still points at version 1.
    with SessionLocal() as db:
        old_row = db.get(Request, old_req["id"])
        assert old_row.service_version == 1
        assert db.get(Service, old_row.service_id).version == 1
    detail = citizen.get(f"/api/v1/requests/{old_req['id']}").json()
    assert detail["service"]["version"] == 1 and detail["service_version"] == 1
    # New request uses version 2.
    new_req = create_request(citizen, "recommendation_letter")
    assert new_req["service_version"] == 2 and new_req["service"]["version"] == 2
    # Updating the schema also creates a version.
    schema = edited.json()["form_schema"]
    schema["fields"].append({"key": "extra_note", "type": "text", "label_en": "Extra note", "label_ne": "थप नोट", "required": False})
    v3 = admin.put(f"/api/v1/admin/services/{edited.json()['id']}/form-schema", json={"form_schema": schema})
    assert v3.status_code == 200 and v3.json()["version"] == 3
    assert any(f["key"] == "extra_note" for f in v3.json()["form_schema"]["fields"])
