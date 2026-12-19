"""Workflow state machine, history, audit, notifications, concurrency and copy tests."""
from __future__ import annotations

import threading
from typing import Any

from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.rate_limit import limiter
from app.models import AuditLog, Notification, Request, StatusHistory, User
from app.seed import DEMO_PASSWORD
from app.services import workflow
from tests.conftest import create_request, login, new_client

CLERK = "clerk@shivrajmun.gov.np"
OFFICER = "officer@shivrajmun.gov.np"
CITIZEN = "citizen@example.com"

ALLOWED_RECOMMENDATION = {
    "DRAFT": {"SUBMITTED", "CANCELLED"},
    "SUBMITTED": {"UNDER_REVIEW", "CANCELLED"},
    "UNDER_REVIEW": {"NEEDS_CORRECTION", "PENDING_APPROVAL"},
    "NEEDS_CORRECTION": {"SUBMITTED"},
    "PENDING_APPROVAL": {"APPROVED", "REJECTED"},
    "APPROVED": {"READY_FOR_COLLECTION"},
    "READY_FOR_COLLECTION": {"COMPLETED"},
    "REJECTED": set(),
    "COMPLETED": set(),
    "CANCELLED": set(),
    "PAYMENT_PENDING": set(),
}


def _staff_client(email: str) -> Any:
    c = new_client()
    login(c, email, DEMO_PASSWORD)
    return c


def _transition(client: Any, request_id: int, to_status: str, remarks: str | None = None) -> Any:
    payload: dict[str, Any] = {"to_status": to_status}
    if remarks is not None:
        payload["remarks"] = remarks
    return client.post(f"/api/v1/staff/requests/{request_id}/transition", json=payload)


def _setup_status(target: str) -> tuple[int, Any, Any, Any]:
    """Create a recommendation request and advance it to ``target`` via the API."""
    limiter.reset()
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter", submit=target != "DRAFT")
    request_id = req["id"]
    clerk = _staff_client(CLERK)
    officer = _staff_client(OFFICER)
    if target == "DRAFT":
        return request_id, citizen, clerk, officer
    if target == "CANCELLED":
        assert citizen.post(f"/api/v1/requests/{request_id}/cancel").status_code == 200
        return request_id, citizen, clerk, officer
    if target == "SUBMITTED":
        return request_id, citizen, clerk, officer
    assert _transition(clerk, request_id, "UNDER_REVIEW").status_code == 200
    if target == "UNDER_REVIEW":
        return request_id, citizen, clerk, officer
    if target == "NEEDS_CORRECTION":
        assert _transition(clerk, request_id, "NEEDS_CORRECTION", "Please attach a clearer photo.").status_code == 200
        return request_id, citizen, clerk, officer
    assert _transition(clerk, request_id, "PENDING_APPROVAL").status_code == 200
    if target == "PENDING_APPROVAL":
        return request_id, citizen, clerk, officer
    if target == "REJECTED":
        assert _transition(officer, request_id, "REJECTED", "Not eligible for this recommendation.").status_code == 200
        return request_id, citizen, clerk, officer
    assert _transition(officer, request_id, "APPROVED").status_code == 200
    if target == "APPROVED":
        return request_id, citizen, clerk, officer
    assert _transition(officer, request_id, "READY_FOR_COLLECTION").status_code == 200
    if target == "READY_FOR_COLLECTION":
        return request_id, citizen, clerk, officer
    assert _transition(officer, request_id, "COMPLETED").status_code == 200
    return request_id, citizen, clerk, officer


def test_full_happy_path_and_side_effects(client, seeded) -> None:
    """Citizen submits, clerk reviews, officer approves, citizen downloads, public verifies."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter", overrides={"applicant_full_name_ne": "सीता देवी श्रेष्ठ"})
    request_id = req["id"]
    assert req["status"] == "SUBMITTED"
    assert req["tracking_code"].startswith("W1-2083-")
    clerk = _staff_client(CLERK)
    officer = _staff_client(OFFICER)
    # Claim
    claim = clerk.post(f"/api/v1/staff/requests/{request_id}/claim")
    assert claim.status_code == 200 and claim.json()["assigned_to"] is not None
    assert claim.json()["assigned_to_name"] == "Ward Clerk (Ward 1)"
    # Wrong role: officer cannot start review (no edge for officer) -> 409
    assert _transition(officer, request_id, "UNDER_REVIEW").status_code == 409
    assert _transition(clerk, request_id, "UNDER_REVIEW").status_code == 200
    assert _transition(clerk, request_id, "PENDING_APPROVAL").status_code == 200
    # Clerk cannot approve
    assert _transition(clerk, request_id, "APPROVED").status_code == 409
    approved = _transition(officer, request_id, "APPROVED")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["certificate"] is not None
    assert _transition(officer, request_id, "READY_FOR_COLLECTION").status_code == 200
    completed = _transition(officer, request_id, "COMPLETED")
    assert completed.status_code == 200 and completed.json()["status"] == "COMPLETED"
    # History, audit and notifications
    detail = citizen.get(f"/api/v1/requests/{request_id}").json()
    assert [h["to_status"] for h in detail["history"]] == [
        "SUBMITTED", "UNDER_REVIEW", "PENDING_APPROVAL", "APPROVED", "READY_FOR_COLLECTION", "COMPLETED",
    ]
    with SessionLocal() as db:
        audits = db.execute(select(func.count(AuditLog.id)).where(AuditLog.entity == "request", AuditLog.entity_id == str(request_id))).scalar_one()
        assert audits >= 6
        notes = db.execute(select(func.count(Notification.id)).where(Notification.request_id == request_id)).scalar_one()
        assert notes >= 6
    # Certificate download and public verification
    cert = citizen.get(f"/api/v1/requests/{request_id}/certificate")
    assert cert.status_code == 200
    assert cert.headers["content-type"] == "application/pdf"
    assert "attachment" in cert.headers["content-disposition"]
    assert cert.content.startswith(b"%PDF-")
    with SessionLocal() as db:
        from app.models import Certificate

        certificate = db.execute(select(Certificate).where(Certificate.request_id == request_id)).scalar_one()
        code = certificate.verification_code
        assert certificate.certificate_no.startswith("ST-2083-01-")
    verify = new_client().get(f"/api/v1/public/verify/{code}")
    assert verify.status_code == 200
    v = verify.json()
    assert v["valid"] is True and v["status"] == "valid"
    assert v["holder_initial"] == "स."
    assert "सीता देवी श्रेष्ठ" not in verify.text  # never full personal data
    # Feedback once
    fb = citizen.post(f"/api/v1/requests/{request_id}/feedback", json={"rating": 5, "comment": "छिटो सेवा"})
    assert fb.status_code == 201
    assert citizen.post(f"/api/v1/requests/{request_id}/feedback", json={"rating": 4}).status_code == 409


def test_needs_correction_requires_remarks_and_resubmission(client, seeded) -> None:
    """Correction requests need remarks; the citizen can edit and resubmit."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter")
    request_id = req["id"]
    clerk = _staff_client(CLERK)
    assert _transition(clerk, request_id, "UNDER_REVIEW").status_code == 200
    missing = _transition(clerk, request_id, "NEEDS_CORRECTION")
    assert missing.status_code == 422
    assert missing.json()["code"] == "VALIDATION_ERROR"
    ok = _transition(clerk, request_id, "NEEDS_CORRECTION", "Please correct the purpose.")
    assert ok.status_code == 200 and ok.json()["status"] == "NEEDS_CORRECTION"
    # Citizen sees remarks and can edit.
    detail = citizen.get(f"/api/v1/requests/{request_id}").json()
    assert detail["history"][-1]["remarks"] == "Please correct the purpose."
    assert detail["can_edit"] is True
    form = detail["form_data"]
    form["purpose_details"] = "सुधार गरिएको प्रयोजन"
    assert citizen.put(f"/api/v1/requests/{request_id}", json={"form_data": form}).status_code == 200
    resubmitted = citizen.post(f"/api/v1/requests/{request_id}/submit")
    assert resubmitted.status_code == 200 and resubmitted.json()["status"] == "SUBMITTED"
    # Clerk can continue the flow.
    assert _transition(clerk, request_id, "UNDER_REVIEW").status_code == 200


def test_rejection_requires_remarks_and_copy_creates_new_request(client, seeded) -> None:
    """A rejected request can be copied into a new draft with the same data."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter", overrides={"applicant_full_name_ne": "हरि बहादुर थापा"})
    request_id = req["id"]
    clerk = _staff_client(CLERK)
    officer = _staff_client(OFFICER)
    assert _transition(clerk, request_id, "UNDER_REVIEW").status_code == 200
    assert _transition(clerk, request_id, "PENDING_APPROVAL").status_code == 200
    assert _transition(officer, request_id, "REJECTED").status_code == 422
    rejected = _transition(officer, request_id, "REJECTED", "Incomplete purpose.")
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"
    # Terminal: no further transitions.
    assert _transition(officer, request_id, "APPROVED").status_code == 409
    copied = citizen.post("/api/v1/requests", json={"copy_from_id": request_id})
    assert copied.status_code == 201, copied.text
    new_req = copied.json()
    assert new_req["id"] != request_id
    assert new_req["status"] == "DRAFT"
    assert new_req["tracking_code"] != req["tracking_code"]
    assert new_req["form_data"]["applicant_full_name_ne"] == "हरि बहादुर थापा"
    assert new_req["service_version"] == req["service_version"]
    # Copying a non-rejected request is refused.
    other = citizen.post("/api/v1/requests", json={"copy_from_id": new_req["id"]})
    assert other.status_code == 409


def test_cancel_draft_and_submitted(client, seeded) -> None:
    """Citizens can cancel DRAFT and SUBMITTED requests, but not later stages."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    draft = create_request(citizen, "recommendation_letter", submit=False)
    cancelled = citizen.post(f"/api/v1/requests/{draft['id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert citizen.post(f"/api/v1/requests/{draft['id']}/cancel").status_code == 409
    submitted = create_request(citizen, "recommendation_letter")
    assert citizen.post(f"/api/v1/requests/{submitted['id']}/cancel").status_code == 200
    in_review = create_request(citizen, "recommendation_letter")
    clerk = _staff_client(CLERK)
    assert _transition(clerk, in_review["id"], "UNDER_REVIEW").status_code == 200
    late = citizen.post(f"/api/v1/requests/{in_review['id']}/cancel")
    assert late.status_code == 409 and late.json()["code"] == "INVALID_TRANSITION"


def test_every_disallowed_transition_returns_409(client, seeded) -> None:
    """For each status, every target without an edge returns 409 INVALID_TRANSITION."""
    actor_emails = {
        "citizen": CITIZEN,
        "ward_clerk": CLERK,
        "ward_officer": OFFICER,
    }

    def pick_role(target: str) -> str:
        if target in ("SUBMITTED", "CANCELLED", "PAYMENT_PENDING"):
            return "citizen"
        if target in ("APPROVED", "REJECTED", "READY_FOR_COLLECTION", "COMPLETED"):
            return "ward_officer"
        return "ward_clerk"

    for status in ALLOWED_RECOMMENDATION:
        if status == "PAYMENT_PENDING":
            continue
        request_id, _citizen, _clerk, _officer = _setup_status(status)
        for target in workflow.STATUSES:
            if target in ALLOWED_RECOMMENDATION[status] or target == status:
                continue
            role = pick_role(target)
            with SessionLocal() as db:
                actor = db.execute(select(User).where(User.email == actor_emails[role])).scalar_one()
                try:
                    workflow.transition(db, request_id, target, actor, remarks="test")
                    raise AssertionError(f"{status} -> {target} as {role} should have failed")
                except AppError as exc:
                    assert exc.status_code == 409, f"{status} -> {target}: {exc.status_code}"
                    assert exc.code == "INVALID_TRANSITION"
                    db.rollback()
        with SessionLocal() as db:
            assert db.get(Request, request_id).status == status


def test_payment_pending_only_allows_system_submit(client, seeded) -> None:
    """PAYMENT_PENDING has one system edge; user-driven targets return 409."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "tax_clearance")
    assert req["status"] == "PAYMENT_PENDING"
    with SessionLocal() as db:
        for target in ("UNDER_REVIEW", "APPROVED", "COMPLETED", "CANCELLED", "DRAFT", "NEEDS_CORRECTION"):
            for email in (CITIZEN, CLERK, OFFICER):
                actor = db.execute(select(User).where(User.email == email)).scalar_one()
                try:
                    workflow.transition(db, req["id"], target, actor)
                    raise AssertionError("should fail")
                except AppError as exc:
                    assert exc.status_code == 409
                    db.rollback()


def test_no_officer_approval_service_skips_pending_approval(client, seeded) -> None:
    """A service with requires_officer_approval=false lets the clerk issue directly."""
    admin = _staff_client("admin@shivrajmun.gov.np")
    payload = {
        "code": "quick_certificate", "name_en": "Quick Certificate", "name_ne": "द्रुत प्रमाणपत्र",
        "description_en": "Test service", "description_ne": "परीक्षण सेवा", "category": "general",
        "fee_amount": 0, "requires_payment": False, "requires_officer_approval": False, "sla_days": 2,
        "required_documents": [], "form_schema": {"version": 1, "fields": [{"key": "applicant_full_name_ne", "type": "text", "label_en": "Name", "label_ne": "नाम", "required": True}]},
        "certificate_template_id": 1, "ward_ids": [1], "is_verified": False,
    }
    created = admin.post("/api/v1/admin/services", json=payload)
    assert created.status_code == 201, created.text
    service_id = created.json()["id"]
    transitions = {(t["from_status"], t["to_status"]) for t in created.json()["transitions"]}
    assert ("UNDER_REVIEW", "READY_FOR_COLLECTION") in transitions
    assert ("UNDER_REVIEW", "PENDING_APPROVAL") not in transitions
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = citizen.post("/api/v1/requests", json={"service_id": service_id, "ward_id": 1}).json()
    assert citizen.put(f"/api/v1/requests/{req['id']}", json={"form_data": {"applicant_full_name_ne": "नमुना प्रमाणपत्र"}}).status_code == 200
    submitted = citizen.post(f"/api/v1/requests/{req['id']}/submit")
    assert submitted.status_code == 200 and submitted.json()["status"] == "SUBMITTED"
    clerk = _staff_client(CLERK)
    assert _transition(clerk, req["id"], "UNDER_REVIEW").status_code == 200
    issued = _transition(clerk, req["id"], "READY_FOR_COLLECTION")
    assert issued.status_code == 200, issued.text
    assert issued.json()["certificate"] is not None
    officer = _staff_client(OFFICER)
    assert _transition(officer, req["id"], "COMPLETED").status_code == 200


def test_concurrent_transitions_only_one_wins(client, seeded) -> None:
    """Two simultaneous SUBMITTED -> UNDER_REVIEW transitions: exactly one succeeds."""
    citizen = new_client()
    login(citizen, CITIZEN, DEMO_PASSWORD)
    req = create_request(citizen, "recommendation_letter")
    request_id = req["id"]
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        with SessionLocal() as db:
            actor = db.execute(select(User).where(User.email == CLERK)).scalar_one()
            barrier.wait()
            try:
                workflow.transition(db, request_id, "UNDER_REVIEW", actor)
                outcome = "ok"
            except AppError as exc:
                outcome = f"error:{exc.status_code}:{exc.code}"
            except Exception as exc:  # pragma: no cover - diagnostic
                outcome = f"exception:{type(exc).__name__}:{exc}"
            with lock:
                results.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert sorted(results) == ["error:409:INVALID_TRANSITION", "ok"], results
    with SessionLocal() as db:
        req_row = db.get(Request, request_id)
        assert req_row.status == "UNDER_REVIEW"
        history = db.execute(select(StatusHistory).where(StatusHistory.request_id == request_id, StatusHistory.to_status == "UNDER_REVIEW")).scalars().all()
        assert len(history) == 1
