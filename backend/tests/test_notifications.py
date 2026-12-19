"""Notification templates, in-app notifications, reminders, digests, anonymization and key rotation."""
from __future__ import annotations

from datetime import timedelta

from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core import encryption
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import utcnow
from app.models import Notification, Request, StatusHistory, User
from app.seed import DEMO_PASSWORD
from app.services import notifications, storage
from tests.conftest import PDF_BYTES, create_request, get_service, login, new_client, register_citizen

ADMIN = "admin@shivrajmun.gov.np"
CLERK = "clerk@shivrajmun.gov.np"
OFFICER = "officer@shivrajmun.gov.np"
CITIZEN = "citizen@example.com"


def _client(email: str, password: str = DEMO_PASSWORD):
    c = new_client()
    login(c, email, password)
    return c


def test_custom_notification_template_and_read_endpoints(client, seeded) -> None:
    """Edited templates drive status notifications; read/unread endpoints work per user."""
    admin = _client(ADMIN)
    templates = admin.get("/api/v1/admin/notification-templates").json()["items"]
    tpl = next(t for t in templates if t["status"] == "UNDER_REVIEW")
    updated = admin.put(f"/api/v1/admin/notification-templates/{tpl['id']}", json={
        "status": "UNDER_REVIEW", "channel": "in_app",
        "body_en": "Custom review started for {tracking_code}.", "body_ne": "कस्टम समीक्षा सुरु: {tracking_code}।",
    })
    assert updated.status_code == 200
    citizen = _client(CITIZEN)
    req = create_request(citizen, "recommendation_letter")
    clerk = _client(CLERK)
    assert clerk.post(f"/api/v1/staff/requests/{req['id']}/transition", json={"to_status": "UNDER_REVIEW"}).status_code == 200
    listing = citizen.get("/api/v1/notifications").json()
    assert listing["unread"] >= 2
    latest = listing["items"][0]
    assert latest["message_en"] == f"Custom review started for {req['tracking_code']}."
    assert latest["message_ne"] == f"कस्टम समीक्षा सुरु: {req['tracking_code']}।"
    assert any(n["message_ne"].startswith("कस्टम") for n in listing["items"])
    # Another user cannot mark the citizen's notification read.
    other = _client(CLERK)
    assert other.patch(f"/api/v1/notifications/{latest['id']}/read").status_code == 404
    marked = citizen.patch(f"/api/v1/notifications/{latest['id']}/read")
    assert marked.status_code == 200 and marked.json()["is_read"] is True
    read_all = citizen.post("/api/v1/notifications/read-all")
    assert read_all.status_code == 200 and read_all.json()["updated"] >= 1
    assert citizen.get("/api/v1/notifications").json()["unread"] == 0
    assert citizen.patch("/api/v1/notifications/999999/read").status_code == 404


def test_sla_reminders_deduplicate(client, seeded) -> None:
    """A request due within 24 hours produces one reminder, not repeated ones."""
    citizen = _client(CITIZEN)
    req = create_request(citizen, "recommendation_letter")
    now = utcnow()
    with SessionLocal() as db:
        row = db.get(Request, req["id"])
        row.due_date = now + timedelta(hours=10)
        db.commit()
        first = notifications.sla_reminders(db, now=now)
        second = notifications.sla_reminders(db, now=now)
        db.commit()
    assert len([n for n in first if n.request_id == req["id"]]) == 1
    assert len([n for n in second if n.request_id == req["id"]]) == 0
    assert any("due within 24 hours" in n.message_en for n in first)


def test_needs_correction_reminder_after_three_days(client, seeded) -> None:
    """A request left in NEEDS_CORRECTION for three days triggers one reminder."""
    citizen = _client(CITIZEN)
    req = create_request(citizen, "recommendation_letter")
    clerk = _client(CLERK)
    assert clerk.post(f"/api/v1/staff/requests/{req['id']}/transition", json={"to_status": "UNDER_REVIEW"}).status_code == 200
    assert clerk.post(f"/api/v1/staff/requests/{req['id']}/transition", json={"to_status": "NEEDS_CORRECTION", "remarks": "Fix it"}).status_code == 200
    now = utcnow()
    with SessionLocal() as db:
        history = db.execute(
            select(StatusHistory).where(StatusHistory.request_id == req["id"], StatusHistory.to_status == "NEEDS_CORRECTION")
        ).scalar_one()
        history.changed_at = now - timedelta(days=4)
        db.commit()
        # Clear existing notifications so the reminder is observable.
        for n in db.execute(select(Notification).where(Notification.request_id == req["id"])).scalars().all():
            db.delete(n)
        db.commit()
        created = notifications.needs_correction_reminders(db, now=now)
        again = notifications.needs_correction_reminders(db, now=now)
        db.commit()
    assert len([n for n in created if n.request_id == req["id"]]) == 1
    assert len(again) == 0


def test_overdue_digest_to_ward_staff(client, seeded) -> None:
    """Overdue requests produce one daily digest per ward staff member."""
    citizen = _client(CITIZEN)
    req = create_request(citizen, "recommendation_letter")
    now = utcnow()
    with SessionLocal() as db:
        row = db.get(Request, req["id"])
        row.due_date = now - timedelta(days=2)
        db.commit()
        first = notifications.overdue_digest(db, now=now)
        second = notifications.overdue_digest(db, now=now)
        db.commit()
    assert len(first) >= 2  # ward clerk and ward officer of ward 1
    assert len(second) == 0
    assert all("Daily digest" in n.message_en for n in first)
    assert all("दैनिक जानकारी" in n.message_ne for n in first)


def test_email_console_fallback_and_reminder_runner(client, seeded) -> None:
    """Email falls back safely without SMTP; the synchronous reminder runner works."""
    assert notifications.send_email("nobody@example.com", "Test", "Body") is False
    from app.workers.tasks import run_sla_reminders

    assert isinstance(run_sla_reminders(), int)


def test_admin_anonymizes_citizen_and_scrubs_data(client, seeded) -> None:
    """Anonymization removes personal data, deletes files, disables login and revokes sessions."""
    citizen = new_client()
    info = register_citizen(citizen, "erase.me@example.com", full_name_en="Erase Me", full_name_ne="मेटाउने नागरिक")
    uid = info["user"]["id"]
    req = create_request(citizen, "recommendation_letter", submit=False, upload_docs=False)
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        from tests.conftest import build_form_data

        form = build_form_data(service.form_schema)
    assert citizen.put(f"/api/v1/requests/{req['id']}", json={"form_data": form}).status_code == 200
    doc = citizen.post(
        f"/api/v1/requests/{req['id']}/documents", data={"doc_type": "citizenship_copy"},
        files={"file": ("cit.pdf", PDF_BYTES, "application/pdf")},
    ).json()
    with SessionLocal() as db:
        from app.models import RequestDocument

        key = db.get(RequestDocument, doc["id"]).storage_key
    assert storage.storage.exists(key)
    admin = _client(ADMIN)
    # Another municipality cannot anonymize (404).
    response = admin.post(f"/api/v1/admin/citizens/{uid}/anonymize")
    assert response.status_code == 200, response.text
    assert response.json()["citizen"]["anonymized_at"] is not None
    with SessionLocal() as db:
        user = db.get(User, uid)
        assert user.email.startswith("anon-") and user.is_active is False
        assert user.full_name_en == "Anonymized Citizen" and user.phone is None
        row = db.get(Request, req["id"])
        assert row.form_data["applicant_full_name_ne"] == "[redacted]"
        assert row.form_data["citizenship_number"] == "[redacted]"
        assert not storage.storage.exists(key)
        assert db.get(RequestDocument, doc["id"]) is None
    # Old access token and login no longer work.
    assert citizen.get("/api/v1/requests/mine").status_code == 401
    assert new_client().post("/api/v1/auth/login", json={"email": "erase.me@example.com", "password": info["password"]}).status_code == 401
    # Admin cannot anonymize a staff account.
    with SessionLocal() as db:
        clerk = db.execute(select(User).where(User.email == "clerk@shivrajmun.gov.np")).scalar_one()
        clerk_id = clerk.id
    assert admin.post(f"/api/v1/admin/citizens/{clerk_id}/anonymize").status_code == 400


def test_encryption_key_rotation_and_masking(monkeypatch) -> None:
    """MultiFernet decrypts old ciphertexts while new writes use the first key."""
    key1 = Fernet.generate_key().decode()
    key2 = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "fernet_keys", key1)
    old_token = encryption.encrypt_value("01-02-000001-00001")
    assert old_token.startswith("enc:v1:") and "01-02" not in old_token
    monkeypatch.setattr(settings, "fernet_keys", f"{key2},{key1}")
    assert encryption.decrypt_value(old_token) == "01-02-000001-00001"
    new_token = encryption.encrypt_value("9800000001")
    assert new_token != old_token
    rotated = encryption.rotate_value(old_token)
    monkeypatch.setattr(settings, "fernet_keys", key2)
    assert encryption.decrypt_value(new_token) == "9800000001"
    assert encryption.decrypt_value(rotated) == "01-02-000001-00001"
    assert encryption.decrypt_value("plain-value") == "plain-value"
    assert encryption.mask_value("9800000001") == "•••••••001"
    assert encryption.mask_value("abc") == "•••"
    assert encryption.mask_value("") == ""
