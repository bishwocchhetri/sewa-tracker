"""Authentication, lockout, refresh rotation, password reset and 2FA tests."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pyotp
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.encryption import decrypt_value
from app.core.security import utcnow
from app.models import RefreshToken, User
from app.seed import DEMO_PASSWORD
from tests.conftest import csrf_headers, db_user, login, new_client, register_citizen


def test_register_login_and_cookie_flags(client, seeded) -> None:
    """Registration returns an access token and sets secure cookie attributes."""
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.citizen@example.com", "password": "StrongPass#2026", "full_name_en": "New Citizen",
            "full_name_ne": "नयाँ नागरिक", "phone": "9812345678", "municipality_id": 1, "ward_id": 1,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["access_token"] and body["user"]["role"] == "citizen"
    client.headers.update({"Authorization": f"Bearer {body['access_token']}"})
    set_cookie = response.headers.get("set-cookie", "")
    assert "sewa_refresh=" in set_cookie and "httponly" in set_cookie.lower() and "samesite=strict" in set_cookie.lower()
    user = db_user("new.citizen@example.com")
    assert user.phone and user.phone.startswith("enc:v1:")
    assert decrypt_value(user.phone) == "+9779812345678"
    assert user.password_hash.startswith("$argon2id$")
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "new.citizen@example.com"


def test_register_validation_and_role_escalation(client, seeded) -> None:
    """Weak, common passwords and unknown fields (role) are rejected."""
    base = {"email": "weak@example.com", "password": "short", "full_name_en": "Weak User", "municipality_id": 1}
    assert client.post("/api/v1/auth/register", json=base).status_code == 422
    base["password"] = "password123"
    assert client.post("/api/v1/auth/register", json=base).status_code == 422
    base["password"] = "StrongPass#2026"
    base["role"] = "municipality_admin"
    response = client.post("/api/v1/auth/register", json=base)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    # Duplicate email
    register_citizen(client, "dupe@example.com")
    c2 = new_client()
    response = c2.post(
        "/api/v1/auth/register",
        json={"email": "dupe@example.com", "password": "StrongPass#2026", "full_name_en": "Dupe", "municipality_id": 1},
    )
    assert response.status_code == 409


def test_register_with_mobile_verification(client, seeded, monkeypatch) -> None:
    """When phone verification is on, registration requires a valid SMS code."""
    from app.core.config import settings
    from app.services.phone_otp import _code, _window
    from app.utils.nepali import normalize_phone

    monkeypatch.setattr(settings, "phone_verification", True)
    phone = "9801234567"
    sent = client.post("/api/v1/auth/phone-otp", json={"phone": phone})
    assert sent.status_code == 200 and sent.json()["sent"] is True
    assert client.post("/api/v1/auth/phone-otp", json={"phone": "123"}).status_code == 422
    payload = {"email": "otp@example.com", "password": "StrongPass#2026", "full_name_en": "OTP User", "municipality_id": 1, "phone": phone}
    required = client.post("/api/v1/auth/register", json=payload)
    assert required.status_code == 400 and required.json()["code"] == "PHONE_OTP_REQUIRED"
    expected = _code(normalize_phone(phone) or phone, _window())
    payload["phone_otp"] = "000000" if expected != "000000" else "111111"
    wrong = client.post("/api/v1/auth/register", json=payload)
    assert wrong.status_code == 400 and wrong.json()["code"] == "INVALID_OTP"
    payload["phone_otp"] = expected
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201


def test_account_lockout_after_five_failures(client, seeded) -> None:
    """Five wrong passwords lock the account for 15 minutes."""
    register_citizen(client, "lockme@example.com")
    c2 = new_client()
    for attempt in range(4):
        response = c2.post("/api/v1/auth/login", json={"email": "lockme@example.com", "password": "WrongPass#2026"})
        assert response.status_code == 401
    fifth = c2.post("/api/v1/auth/login", json={"email": "lockme@example.com", "password": "WrongPass#2026"})
    assert fifth.status_code == 423
    assert fifth.json()["code"] == "ACCOUNT_LOCKED"
    # Correct password is still refused while locked.
    blocked = c2.post("/api/v1/auth/login", json={"email": "lockme@example.com", "password": "StrongPass#2026"})
    assert blocked.status_code == 423
    # Simulate lock expiry.
    with SessionLocal() as db:
        user = db.execute(select(User).where(User.email == "lockme@example.com")).scalar_one()
        user.locked_until = utcnow() - timedelta(minutes=1)
        db.commit()
    ok = c2.post("/api/v1/auth/login", json={"email": "lockme@example.com", "password": "StrongPass#2026"})
    assert ok.status_code == 200
    with SessionLocal() as db:
        user = db.execute(select(User).where(User.email == "lockme@example.com")).scalar_one()
        assert user.failed_logins == 0


def test_refresh_rotation_and_reuse_detection(client, seeded) -> None:
    """Refresh rotates tokens; reusing an old token revokes the whole family."""
    register_citizen(client, "rotate@example.com")
    old_refresh = client.cookies.get("sewa_refresh")
    assert old_refresh
    # Missing CSRF header is rejected.
    no_csrf = client.post("/api/v1/auth/refresh")
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "CSRF_FAILED"
    rotated = client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    assert rotated.status_code == 200, rotated.text
    new_refresh = client.cookies.get("sewa_refresh")
    assert new_refresh and new_refresh != old_refresh
    # Replay the old token from a fresh client.
    attacker = new_client()
    attacker.cookies.set("sewa_refresh", old_refresh, path="/api/v1/auth")
    attacker.cookies.set("sewa_csrf", "attacker-csrf", path="/")
    replay = attacker.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "attacker-csrf"})
    assert replay.status_code == 401
    assert replay.json()["code"] == "REFRESH_REUSED"
    # The legitimate rotated token is now revoked too.
    after = client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    assert after.status_code == 401
    with SessionLocal() as db:
        rows = db.execute(select(RefreshToken).where(RefreshToken.user_id == db_user("rotate@example.com").id)).scalars().all()
        assert rows and all(r.revoked_at is not None for r in rows)


def test_logout_revokes_refresh_token(client, seeded) -> None:
    """Logout revokes the refresh family and clears cookies."""
    register_citizen(client, "logout@example.com")
    token = client.cookies.get("sewa_refresh")
    response = client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    assert response.status_code == 200
    assert client.cookies.get("sewa_refresh") in (None, "")
    c2 = new_client()
    c2.cookies.set("sewa_refresh", token, path="/api/v1/auth")
    c2.cookies.set("sewa_csrf", "x", path="/")
    replay = c2.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "x"})
    assert replay.status_code == 401


def test_password_reset_is_single_use_and_generic(client, seeded, monkeypatch) -> None:
    """Forgot-password never reveals account existence; reset tokens are single-use."""
    register_citizen(client, "reset@example.com")
    captured: list[str] = []

    def fake_send(to_email: str, reset_url: str) -> bool:
        captured.append(reset_url)
        return True

    monkeypatch.setattr("app.routers.auth.notifications.send_password_reset_email", fake_send)
    known = client.post("/api/v1/auth/forgot-password", json={"email": "reset@example.com"})
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert known.status_code == 202 and unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(captured) == 1
    token = parse_qs(urlparse(captured[0]).query)["token"][0]
    # Token is stored hashed, never plaintext.
    with SessionLocal() as db:
        from app.models import PasswordResetToken

        row = db.execute(select(PasswordResetToken)).scalars().first()
        assert row is not None and row.token_hash != token and len(row.token_hash) == 64
    reset = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "NewStrong#2026"})
    assert reset.status_code == 200, reset.text
    reuse = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "Another#2026x"})
    assert reuse.status_code == 400
    assert reuse.json()["code"] == "INVALID_RESET_TOKEN"
    c2 = new_client()
    assert c2.post("/api/v1/auth/login", json={"email": "reset@example.com", "password": "StrongPass#2026"}).status_code == 401
    assert c2.post("/api/v1/auth/login", json={"email": "reset@example.com", "password": "NewStrong#2026"}).status_code == 200


def test_change_password_revokes_sessions(client, seeded) -> None:
    """Changing the password requires the current one and revokes refresh tokens."""
    register_citizen(client, "change@example.com")
    old_refresh = client.cookies.get("sewa_refresh")
    wrong = client.post("/api/v1/auth/change-password", json={"current_password": "BadPass#2026x", "new_password": "Changed#2026x"})
    assert wrong.status_code == 400
    ok = client.post("/api/v1/auth/change-password", json={"current_password": "StrongPass#2026", "new_password": "Changed#2026x"})
    assert ok.status_code == 200
    c2 = new_client()
    c2.cookies.set("sewa_refresh", old_refresh, path="/api/v1/auth")
    c2.cookies.set("sewa_csrf", "x", path="/")
    assert c2.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "x"}).status_code == 401
    assert new_client().post("/api/v1/auth/login", json={"email": "change@example.com", "password": "Changed#2026x"}).status_code == 200


def test_totp_setup_verify_and_login(client, seeded) -> None:
    """TOTP can be enabled and is then required at login."""
    register_citizen(client, "totp@example.com")
    setup = client.post("/api/v1/auth/2fa/setup")
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")
    bad = client.post("/api/v1/auth/2fa/verify", json={"code": "000000"})
    assert bad.status_code == 400
    code = pyotp.TOTP(secret).now()
    verify = client.post("/api/v1/auth/2fa/verify", json={"code": code})
    assert verify.status_code == 200 and verify.json()["totp_enabled"] is True
    assert client.post("/api/v1/auth/2fa/setup").status_code == 409
    c2 = new_client()
    first = c2.post("/api/v1/auth/login", json={"email": "totp@example.com", "password": "StrongPass#2026"})
    assert first.status_code == 200 and first.json()["requires_2fa"] is True
    wrong = c2.post("/api/v1/auth/login", json={"email": "totp@example.com", "password": "StrongPass#2026", "totp_code": "000000"})
    assert wrong.status_code == 401 and wrong.json()["code"] == "INVALID_TOTP"
    good = c2.post("/api/v1/auth/login", json={"email": "totp@example.com", "password": "StrongPass#2026", "totp_code": pyotp.TOTP(secret).now()})
    assert good.status_code == 200 and good.json()["access_token"]
    with SessionLocal() as db:
        user = db.execute(select(User).where(User.email == "totp@example.com")).scalar_one()
        assert user.totp_secret_encrypted and user.totp_secret_encrypted.startswith("enc:v1:")


def test_demo_users_can_login(client, seeded) -> None:
    """Every seeded role can sign in with the documented demo password."""
    for email in ("superadmin@sewa.gov.np", "admin@shivrajmun.gov.np", "clerk@shivrajmun.gov.np", "officer@shivrajmun.gov.np", "citizen@example.com"):
        c = new_client()
        data = login(c, email, DEMO_PASSWORD)
        assert data["user"]["email"] == email


def test_login_refresh_token_persists_and_profile_phone_is_decrypted(client, seeded) -> None:
    """A refresh token created by email/password login must survive the request, and /auth/me returns the phone in plain text."""
    login(client, "citizen@example.com")
    old_refresh = client.cookies.get("sewa_refresh")
    assert old_refresh
    rotated = client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["access_token"]
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    phone = me.json().get("phone")
    assert phone and not str(phone).startswith("enc:v1:")
