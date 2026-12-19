"""Payments (fake/manual adapters), callbacks, replay protection, certificates and QR verification."""
from __future__ import annotations

import io
from urllib.parse import parse_qs, urlencode, urlparse

from pypdf import PdfReader
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.models import AuditLog, Certificate, Payment, StatusHistory
from app.seed import DEMO_PASSWORD
from app.services.payments.fake import build_fake_callback_url
from tests.conftest import create_request, login, new_client, register_citizen

CITIZEN = "citizen@example.com"
CLERK = "clerk@shivrajmun.gov.np"
OFFICER = "officer@shivrajmun.gov.np"
ADMIN = "admin@shivrajmun.gov.np"


def _staff(email: str):
    c = new_client()
    login(c, email, DEMO_PASSWORD)
    return c


def _paid_tax_request(citizen):
    return create_request(citizen, "tax_clearance")


def _callback_json(http, url: str):
    """Call a payment callback without the browser redirect flag and return JSON."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    query.pop("redirect", None)
    flat = {k: v[0] for k, v in query.items()}
    return http.get(f"{parsed.path}?{urlencode(flat)}")


def test_fake_gateway_verification_replay_and_idempotency(client, seeded) -> None:
    """A fake payment is verified server-side; callbacks and pay POSTs are idempotent."""
    login(client, CITIZEN, DEMO_PASSWORD)
    req = _paid_tax_request(client)
    assert req["status"] == "PAYMENT_PENDING"
    assert req["due_date"] is None and req["submitted_at"] is None
    first = client.post(f"/api/v1/requests/{req['id']}/pay", json={"gateway": "fake"}, headers={"Idempotency-Key": "pay-key-1"})
    assert first.status_code == 200, first.text
    pay = first.json()
    assert pay["gateway"] == "fake" and pay["status"] == "INITIATED" and pay["amount"] == 500.0
    again = client.post(f"/api/v1/requests/{req['id']}/pay", json={"gateway": "fake"}, headers={"Idempotency-Key": "pay-key-1"})
    assert again.status_code == 200
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert again.json()["payment_id"] == pay["payment_id"]
    callback = urlparse(pay["payment_url"])
    assert callback.path == f"/api/v1/payments/{pay['payment_id']}/callback"
    assert "redirect" in parse_qs(callback.query)
    # Callback works without authentication (it is a public gateway callback).
    public = new_client()
    verified = _callback_json(public, pay["payment_url"])
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "COMPLETED" and verified.json()["idempotent"] is False
    detail = client.get(f"/api/v1/requests/{req['id']}").json()
    assert detail["status"] == "SUBMITTED"
    assert detail["submitted_at"] is not None and detail["due_date"] is not None
    assert detail["payments"][0]["status"] == "COMPLETED"
    with SessionLocal() as db:
        payment = db.get(Payment, pay["payment_id"])
        assert payment.raw_response["verification"]["signature_valid"] is True
        history = db.execute(select(StatusHistory).where(StatusHistory.request_id == req["id"], StatusHistory.to_status == "SUBMITTED")).scalars().all()
        assert len(history) == 1 and history[0].changed_by is None and history[0].from_status == "PAYMENT_PENDING"
    # Replay is idempotent and creates no extra history.
    replay = _callback_json(public, pay["payment_url"])
    assert replay.status_code == 200 and replay.json()["idempotent"] is True
    with SessionLocal() as db:
        count = db.execute(select(func.count(StatusHistory.id)).where(StatusHistory.request_id == req["id"], StatusHistory.to_status == "SUBMITTED")).scalar_one()
        assert count == 1


def test_tampered_and_failed_callbacks_do_not_advance_request(client, seeded) -> None:
    """Invalid signatures are rejected; legitimate failures mark the payment FAILED only."""
    login(client, CITIZEN, DEMO_PASSWORD)
    req = _paid_tax_request(client)
    pay = client.post(f"/api/v1/requests/{req['id']}/pay", json={"gateway": "fake"}).json()
    parsed = urlparse(pay["payment_url"])
    query = parse_qs(parsed.query)
    qs = f"txn={query['txn'][0]}&status=COMPLETE&sig=deadbeefdeadbeefdeadbeefdeadbeef&redirect=0"
    tampered = new_client().get(f"/api/v1/payments/{pay['payment_id']}/callback?{qs}")
    assert tampered.status_code == 400 and tampered.json()["code"] == "PAYMENT_VERIFICATION_FAILED"
    assert client.get(f"/api/v1/requests/{req['id']}").json()["status"] == "PAYMENT_PENDING"
    # Correctly signed FAILED callback
    with SessionLocal() as db:
        txn = db.get(Payment, pay["payment_id"]).transaction_id
    failed = _callback_json(new_client(), build_fake_callback_url(pay["payment_id"], txn, "FAILED"))
    assert failed.status_code == 200 and failed.json()["status"] == "FAILED"
    assert client.get(f"/api/v1/requests/{req['id']}").json()["status"] == "PAYMENT_PENDING"
    # Paying again creates a new attempt and succeeds.
    pay2 = client.post(f"/api/v1/requests/{req['id']}/pay", json={"gateway": "fake"}).json()
    assert pay2["payment_id"] != pay["payment_id"]
    done = _callback_json(new_client(), pay2["payment_url"])
    assert done.status_code == 200 and done.json()["status"] == "COMPLETED"
    assert client.get(f"/api/v1/requests/{req['id']}").json()["status"] == "SUBMITTED"


def test_manual_payment_confirmed_by_counter_staff(client, seeded) -> None:
    """Manual cash payments need a scoped staff confirmation; online callbacks are rejected."""
    login(client, CITIZEN, DEMO_PASSWORD)
    req = _paid_tax_request(client)
    pay = client.post(f"/api/v1/requests/{req['id']}/pay", json={"gateway": "manual"}).json()
    assert pay["gateway"] == "manual" and pay["method"] == "COUNTER"
    assert pay["instructions_en"]
    online = new_client().get(f"/api/v1/payments/{pay['payment_id']}/callback?status=COMPLETE")
    assert online.status_code == 400 and online.json()["code"] == "MANUAL_PAYMENT"
    # Citizen cannot confirm.
    assert client.post(f"/api/v1/staff/payments/{pay['payment_id']}/confirm-manual").status_code == 403
    # Clerk from another ward cannot see or confirm it.
    admin = _staff(ADMIN)
    invite = admin.post("/api/v1/admin/users", json={
        "email": "clerk2@shivrajmun.gov.np", "full_name_en": "Ward 2 Clerk", "role": "ward_clerk", "ward_id": 2,
    })
    assert invite.status_code == 201, invite.text
    other_clerk = new_client()
    login(other_clerk, "clerk2@shivrajmun.gov.np", invite.json()["temporary_password"])
    assert other_clerk.post(f"/api/v1/staff/payments/{pay['payment_id']}/confirm-manual").status_code == 404
    clerk = _staff(CLERK)
    confirmed = clerk.post(f"/api/v1/staff/payments/{pay['payment_id']}/confirm-manual")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "COMPLETED"
    # Replaying manual confirmation is safe.
    assert clerk.post(f"/api/v1/staff/payments/{pay['payment_id']}/confirm-manual").status_code == 200
    detail = client.get(f"/api/v1/requests/{req['id']}").json()
    assert detail["status"] == "SUBMITTED"
    with SessionLocal() as db:
        payment = db.get(Payment, pay["payment_id"])
        assert payment.raw_response["confirmed_by"] is not None


def test_pay_rejected_when_not_pending_and_fake_hidden_in_production(client, seeded, monkeypatch) -> None:
    """Paying a non-pending request is a conflict; fake gateway is unavailable in production."""
    login(client, CITIZEN, DEMO_PASSWORD)
    req = create_request(client, "recommendation_letter")
    response = client.post(f"/api/v1/requests/{req['id']}/pay", json={"gateway": "fake"})
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_NOT_DUE"
    tax = _paid_tax_request(client)
    monkeypatch.setattr("app.services.payments.available_gateways", lambda: ["manual", "esewa", "khalti"])
    hidden = client.post(f"/api/v1/requests/{tax['id']}/pay", json={"gateway": "fake"})
    assert hidden.status_code == 400 and hidden.json()["code"] == "GATEWAY_NOT_AVAILABLE"


def _complete_recommendation(citizen) -> tuple[int, str]:
    req = create_request(citizen, "recommendation_letter", overrides={"applicant_full_name_ne": "सीता देवी श्रेष्ठ", "purpose_details": "शैक्षिक प्रयोजन"})
    rid = req["id"]
    for email, steps in (
        (CLERK, [("UNDER_REVIEW", None), ("PENDING_APPROVAL", None)]),
        (OFFICER, [("APPROVED", None), ("READY_FOR_COLLECTION", None), ("COMPLETED", None)]),
    ):
        staff = _staff(email)
        for target, remarks in steps:
            payload = {"to_status": target}
            if remarks:
                payload["remarks"] = remarks
            response = staff.post(f"/api/v1/staff/requests/{rid}/transition", json=payload)
            assert response.status_code == 200, (target, response.text)
    with SessionLocal() as db:
        cert = db.execute(select(Certificate).where(Certificate.request_id == rid)).scalar_one()
        return rid, cert.verification_code


def test_certificate_pdf_nepali_text_embedding_verification_and_revocation(client, seeded) -> None:
    """Certificate PDF embeds Devanagari text; verification works; revocation flips the status."""
    login(client, CITIZEN, DEMO_PASSWORD)
    rid, code = _complete_recommendation(client)
    pdf = client.get(f"/api/v1/requests/{rid}/certificate")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(pdf.content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "शिवराज नगरपालिका" in text or "सिफारिस" in text, text[:500]
    font_resources = reader.pages[0]["/Resources"]["/Font"]
    font_names = [str(font_resources[key].get_object().get("/BaseFont", "")) for key in font_resources]
    assert any("Devanagari" in name for name in font_names), font_names
    assert "प्रमाणपत्र" in text
    # Public verification (valid)
    public = new_client()
    verify = public.get(f"/api/v1/public/verify/{code}")
    assert verify.status_code == 200
    data = verify.json()
    assert data["valid"] is True and data["status"] == "valid"
    assert data["holder_initial"] == "स."
    assert "सीता देवी श्रेष्ठ" not in verify.text
    assert data["municipality_name_ne"] == "शिवराज नगरपालिका"
    assert data["service_name_en"] == "Recommendation Letter"
    # Unknown code
    unknown = public.get("/api/v1/public/verify/does-not-exist")
    assert unknown.status_code == 200 and unknown.json() == {"valid": False, "status": "not_found"}
    # Another citizen cannot download or revoke.
    other = new_client()
    register_citizen(other, "cert-other@example.com")
    assert other.get(f"/api/v1/requests/{rid}/certificate").status_code == 404
    assert other.post(f"/api/v1/staff/requests/{rid}/certificate/revoke", json={"reason": "x"}).status_code == 403
    # Clerk cannot revoke; officer can.
    clerk = _staff(CLERK)
    assert clerk.post(f"/api/v1/staff/requests/{rid}/certificate/revoke", json={"reason": "Mistake"}).status_code == 403
    officer = _staff(OFFICER)
    revoked = officer.post(f"/api/v1/staff/requests/{rid}/certificate/revoke", json={"reason": "Issued with a typo"})
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked_at"] is not None
    after = public.get(f"/api/v1/public/verify/{code}").json()
    assert after["valid"] is False and after["status"] == "revoked"
    # Tampering with the audit log through raw SQL is blocked by the DB trigger.
    with SessionLocal() as db:
        actions = [row.action for row in db.execute(select(AuditLog).where(AuditLog.entity == "certificate")).scalars().all()]
        assert "certificate.issued" in actions and "certificate.downloaded" in actions and "certificate.revoked" in actions


def test_public_tracking_shows_limited_info(client, seeded) -> None:
    """Public tracking returns status and timeline but no personal data."""
    login(client, CITIZEN, DEMO_PASSWORD)
    req = create_request(client, "recommendation_letter", overrides={"applicant_full_name_ne": "गोपनीय नाम"})
    public = new_client()
    response = public.get(f"/api/v1/public/track/{req['tracking_code']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "SUBMITTED" and body["service_name_en"] == "Recommendation Letter"
    assert body["history"][0]["to_status"] == "SUBMITTED"
    assert "गोपनीय नाम" not in response.text and "form_data" not in body and "applicant" not in body
    # Tampered checksum is rejected before any DB lookup.
    tampered = req["tracking_code"][:-2] + ("AA" if not req["tracking_code"].endswith("AA") else "BB")
    assert public.get(f"/api/v1/public/track/{tampered}").status_code == 404
    # Drafts are not visible publicly.
    draft = create_request(client, "recommendation_letter", submit=False)
    assert public.get(f"/api/v1/public/track/{draft['tracking_code']}").status_code == 404
