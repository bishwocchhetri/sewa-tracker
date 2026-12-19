"""File upload validation, EXIF stripping, malware flow, limits and download scope."""
from __future__ import annotations

import io

from PIL import Image
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Notification, RequestDocument
from app.seed import DEMO_PASSWORD
from app.services import storage
from tests.conftest import (
    PDF_BYTES,
    build_form_data,
    get_service,
    login,
    make_jpeg_with_exif,
    make_pdf_with_eicar,
    make_png,
    new_client,
    register_citizen,
)

CITIZEN = "citizen@example.com"
CLERK = "clerk@shivrajmun.gov.np"


def _draft(client) -> int:
    response = client.post("/api/v1/requests", json={"service_id": 2, "ward_id": 1})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload(client, rid: int, doc_type: str, name: str, data: bytes, mime: str):
    return client.post(
        f"/api/v1/requests/{rid}/documents",
        data={"doc_type": doc_type},
        files={"file": (name, data, mime)},
    )


def test_clean_upload_stored_privately_and_download_attachment(client, seeded) -> None:
    """A valid PDF is scanned, hashed, stored outside the frontend and downloaded as attachment."""
    login(client, CITIZEN, DEMO_PASSWORD)
    rid = _draft(client)
    response = _upload(client, rid, "citizenship_copy", "नागरिकता.pdf", PDF_BYTES, "application/pdf")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["scan_status"] == "clean" and body["verified"] is False
    with SessionLocal() as db:
        doc = db.get(RequestDocument, body["id"])
        assert doc is not None
        assert doc.sha256 and len(doc.sha256) == 64
        assert doc.stored_filename.endswith(".pdf") and doc.original_filename == "नागरिकता.pdf"
        assert doc.storage_key.startswith("uploads/requests/")
        assert storage.storage.exists(doc.storage_key)
        assert "frontend" not in str(getattr(storage.storage, "root", ""))
    download = client.get(f"/api/v1/requests/{rid}/documents/{body['id']}/download")
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    assert download.headers["content-type"].startswith("application/pdf")
    assert "attachment" in download.headers["content-disposition"]
    # Another citizen cannot download it (404, not 403).
    other = new_client()
    register_citizen(other, "other-upload@example.com")
    assert other.get(f"/api/v1/requests/{rid}/documents/{body['id']}/download").status_code == 404
    assert other.get(f"/api/v1/requests/{rid}").status_code == 404


def test_bad_type_fake_extension_and_too_large(client, seeded) -> None:
    """Bad extensions, content/extension mismatch and oversized files are rejected."""
    login(client, CITIZEN, DEMO_PASSWORD)
    rid = _draft(client)
    assert _upload(client, rid, "citizenship_copy", "virus.exe", b"MZ\x90\x00", "application/octet-stream").status_code == 400
    fake = _upload(client, rid, "citizenship_copy", "fake.pdf", b"this is not a pdf", "application/pdf")
    assert fake.status_code == 400 and fake.json()["code"] == "INVALID_FILE_TYPE"
    wrong_image = _upload(client, rid, "citizenship_copy", "photo.png", b"not an image", "image/png")
    assert wrong_image.status_code == 400
    big = PDF_BYTES + b"0" * (5 * 1024 * 1024)
    too_big = _upload(client, rid, "citizenship_copy", "big.pdf", big, "application/pdf")
    assert too_big.status_code == 413 and too_big.json()["code"] == "FILE_TOO_LARGE"
    assert _upload(client, rid, "unknown_doc", "doc.pdf", PDF_BYTES, "application/pdf").status_code == 422


def test_infected_file_is_deleted_and_citizen_notified(client, seeded) -> None:
    """EICAR test string in a PDF is detected, the file is deleted and a notification is created."""
    login(client, CITIZEN, DEMO_PASSWORD)
    rid = _draft(client)
    response = _upload(client, rid, "citizenship_copy", "infected.pdf", make_pdf_with_eicar(), "application/pdf")
    assert response.status_code == 201
    body = response.json()
    assert body["scan_status"] == "infected"
    assert body["code"] == "FILE_INFECTED"
    with SessionLocal() as db:
        doc = db.get(RequestDocument, body["id"])
        assert doc is not None and doc.scan_status == "infected"
        assert not storage.storage.exists(doc.storage_key)
        notes = db.execute(select(Notification).where(Notification.request_id == rid)).scalars().all()
        assert any("failed the virus scan" in n.message_en for n in notes)
    assert client.get(f"/api/v1/requests/{rid}/documents/{body['id']}/download").status_code == 404


def test_image_exif_is_stripped(client, seeded) -> None:
    """Uploaded JPEG metadata (EXIF) is removed by re-encoding."""
    login(client, CITIZEN, DEMO_PASSWORD)
    rid = _draft(client)
    response = _upload(client, rid, "photo", "photo.jpg", make_jpeg_with_exif(), "image/jpeg")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["scan_status"] == "clean" and body["mime_type"] == "image/jpeg"
    download = client.get(f"/api/v1/requests/{rid}/documents/{body['id']}/download")
    image = Image.open(io.BytesIO(download.content))
    assert len(image.getexif()) == 0
    # PNG is also accepted.
    png = _upload(client, rid, "photo", "photo.png", make_png(), "image/png")
    assert png.status_code == 201 and png.json()["mime_type"] == "image/png"


def test_max_ten_files_and_delete(client, seeded) -> None:
    """A request accepts at most 10 files; owners can delete while editable."""
    login(client, CITIZEN, DEMO_PASSWORD)
    rid = _draft(client)
    ids = []
    for index in range(10):
        response = _upload(client, rid, "citizenship_copy", f"doc{index}.pdf", PDF_BYTES, "application/pdf")
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    eleventh = _upload(client, rid, "citizenship_copy", "doc10.pdf", PDF_BYTES, "application/pdf")
    assert eleventh.status_code == 409 and eleventh.json()["code"] == "TOO_MANY_FILES"
    with SessionLocal() as db:
        key = db.get(RequestDocument, ids[0]).storage_key
    deleted = client.delete(f"/api/v1/requests/{rid}/documents/{ids[0]}")
    assert deleted.status_code == 200
    assert not storage.storage.exists(key)
    # Deleting someone else's document returns 404.
    other = new_client()
    register_citizen(other, "deleter@example.com")
    assert other.delete(f"/api/v1/requests/{rid}/documents/{ids[1]}").status_code == 404


def test_submit_requires_clean_documents(client, seeded) -> None:
    """Missing required documents and pending scans block submission."""
    login(client, CITIZEN, DEMO_PASSWORD)
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        form = build_form_data(service.form_schema)
        service_id = service.id
    rid = client.post("/api/v1/requests", json={"service_id": service_id, "ward_id": 1}).json()["id"]
    assert client.put(f"/api/v1/requests/{rid}", json={"form_data": form}).status_code == 200
    missing = client.post(f"/api/v1/requests/{rid}/submit")
    assert missing.status_code == 422
    assert "citizenship_copy" in missing.json()["errors"] and "photo" in missing.json()["errors"]
    doc = _upload(client, rid, "citizenship_copy", "cit.pdf", PDF_BYTES, "application/pdf").json()
    _upload(client, rid, "photo", "photo.png", make_png(), "image/png")
    with SessionLocal() as db:
        row = db.get(RequestDocument, doc["id"])
        row.scan_status = "pending"
        db.commit()
    pending = client.post(f"/api/v1/requests/{rid}/submit")
    assert pending.status_code == 409 and pending.json()["code"] == "DOCUMENTS_PENDING_SCAN"
    with SessionLocal() as db:
        row = db.get(RequestDocument, doc["id"])
        row.scan_status = "clean"
        db.commit()
    ok = client.post(f"/api/v1/requests/{rid}/submit")
    assert ok.status_code == 200 and ok.json()["status"] == "SUBMITTED"


def test_staff_verify_document_and_download(client, seeded) -> None:
    """Ward staff can view, download and verify clean documents; other wards cannot."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    rid = _draft(citizen)
    doc = _upload(citizen, rid, "citizenship_copy", "cit.pdf", PDF_BYTES, "application/pdf").json()
    clerk = new_client()
    login(clerk, CLERK, DEMO_PASSWORD)
    # Staff cannot see DRAFT requests at all.
    assert clerk.get(f"/api/v1/staff/requests/{rid}").status_code == 404
    # Submit after completing data and second doc.
    with SessionLocal() as db:
        service = get_service(db, "recommendation_letter")
        form = build_form_data(service.form_schema)
    assert citizen.put(f"/api/v1/requests/{rid}", json={"form_data": form}).status_code == 200
    _upload(citizen, rid, "photo", "photo.png", make_png(), "image/png")
    assert citizen.post(f"/api/v1/requests/{rid}/submit").status_code == 200
    verify = clerk.patch(f"/api/v1/staff/documents/{doc['id']}/verify", json={"verified": True})
    assert verify.status_code == 200 and verify.json()["verified"] is True
    assert verify.json()["verified_at"] is not None
    assert clerk.get(f"/api/v1/staff/requests/{rid}/documents/{doc['id']}/download").status_code == 200
    unverify = clerk.patch(f"/api/v1/staff/documents/{doc['id']}/verify", json={"verified": False})
    assert unverify.status_code == 200 and unverify.json()["verified"] is False
    # Submitted documents cannot be deleted by the citizen.
    assert citizen.delete(f"/api/v1/requests/{rid}/documents/{doc['id']}").status_code == 409
