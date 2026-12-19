# Security Guide

This document describes the controls implemented in Sewa Tracker, the residual
risks, and the actions required before handling real citizen data.

## 1. Authentication and sessions

- **Passwords:** hashed with **argon2id** (argon2-cffi). A strength policy applies
  to registration and password changes. Seeded demo accounts share
  `SewaDemo#2026` and must be changed/disabled outside evaluation.
- **Lockout:** 5 failed logins lock the account for 15 minutes (HTTP 423 with
  `Retry-After`); per-account login attempts are rate-limited (10/min default) and
  per-IP limits apply.
- **Access tokens:** JWT HS256, short-lived (15 min default), carrying user id,
  role, municipality and ward. Sent as `Authorization: Bearer`. In dev/prod the
  signing secret is validated at startup in production.
- **Refresh tokens:** opaque 64-char URL-safe tokens stored **hashed** (SHA-256)
  in `refresh_tokens`, rotated on every refresh, with reuse detection (reusing a
  rotated token revokes the entire token family and writes an audit event). The
  cookie is `HttpOnly`, `SameSite=Strict`, `Secure` in production, scoped to
  `/api/v1/auth`. Logout and password change/reset revoke the family.
- **CSRF:** double-submit cookie (`sewa_csrf`, readable by JS) + `X-CSRF-Token`
  header checked on refresh, logout and cookie-authenticated state changes. Login
  and register are JSON endpoints and do not require a CSRF cookie; other API calls
  use the Bearer token rather than cookies, which avoids ambient-authority CSRF.
- **2FA:** TOTP (pyotp) setup with QR, verify, recovery via admin reset. The TOTP
  secret is encrypted at rest. `REQUIRE_2FA_FOR_STAFF=true` is mandatory in
  production; the UI prompts staff to enrol.
- **Password reset:** single-use, short-lived hashed tokens; responses are
  identical for known/unknown emails (no account enumeration); session cookies are
  cleared on reset.
- **Roles:** `citizen`, `ward_clerk`, `ward_officer`, `municipality_admin`,
  `super_admin`. Public registration always creates a `citizen` (role escalation
  attempts are rejected and tested).

## 2. Authorization and tenant isolation

- FastAPI dependencies resolve the current user and role; services filter every
  query by `municipality_id` and, for ward staff, `ward_id` (or joined request
  rows in the assigned ward). Admin/super endpoints enforce role checks at the
  router level.
- Object-level access checks prevent IDOR: citizens can only read/modify their own
  requests; staff only requests in their ward/municipality; admins only their
  municipality; hidden fields are stripped from responses.
- Super-admin can manage tenants and municipality admins but cannot browse citizen
  requests through the API.
- Covered by `tests/test_authorization.py` (cross-ward, cross-municipality, role
  escalation, IDOR attempts, staff vs admin boundaries).

## 3. Data protection and cryptography

- **Sensitive fields** are encrypted with **Fernet** (AES-128-CBC + HMAC via
  `cryptography`) using `FERNET_KEYS`. Values are stored with an `enc:v1:` prefix.
  Covered fields: user phone numbers, TOTP secrets, and form fields whose schema
  type is `phone`, `citizenship_number` or flagged `sensitive`.
- **Masking:** staff views show masked phone/citizenship values by default; a
  "Reveal" action fetches plaintext only when the staff role is authorized and
  writes an `sensitive.revealed` audit event.
- **Key rotation:** comma-separated `FERNET_KEYS`, first key encrypts, others
  decrypt. `scripts/rotate_keys.py` re-encrypts existing rows; see RUNBOOK §5.
- **Anonymization:** authorized staff can anonymize a citizen; identity fields are
  scrubbed, sessions revoked, requests retained for audit/statistics with scrubbed
  values (no re-encryption of `[redacted]`). Audit logs preserve the action trail.
- **Transport:** TLS 1.2/1.3 at nginx, HSTS (2 years, preload) in production,
  `Secure` cookies, HTTP→HTTPS redirect.
- **Uploads:** allow-list (PDF, JPEG, PNG, WEBP), magic-byte validation, 10 MiB /
  10 files defaults, safe randomized stored names, images re-encoded with Pillow
  after EXIF transpose/bomb protection (25 MP limit), ClamAV scanning (EICAR
  fallback only when `CLAMAV_HOST` is unset for dev/tests). Files are stored
  outside the static web root and served only through authorized download
  endpoints; infected files are rejected and flagged.
- **Passwords/secrets in logs:** passwords, tokens, OTPs and decrypted sensitive
  values are not logged; request logging records method, path, status, duration
  and IP. Avoid enabling debug logging in production.
- **Backups:** contain the database (including encrypted values — the key is not
  in the dump unless stored alongside) and uploaded documents/certificates. Treat
  backups as sensitive; encrypt copies off-host and restrict access.

## 4. Application security controls

- **Headers:** `Content-Security-Policy`, `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Permissions-Policy` (camera/mic/geolocation disabled), `Cross-Origin-Opener-Policy:
  same-origin`, `Cross-Origin-Resource-Policy: same-origin`, HSTS in production.
  `/docs` and `/redoc` get a relaxed CSP and are disabled in production.
- **CSP trade-off:** production CSP is
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`.
  No inline scripts or third-party scripts; Chart.js/fonts are local. Inline
  styles are allowed so the sandboxed (`sandbox=""`, no scripts) certificate
  template preview renders author CSS; style attributes cannot execute script.
- **Output encoding:** the frontend escapes dynamic values with `esc()` before
  inserting HTML; user-supplied certificate templates are admin-controlled, previewed
  in a script-free sandbox, and rendered to PDF; the preview endpoint substitutes
  auto-escaped sample data. Public tracking exposes only service, ward, status and
  timeline — never personal details.
- **Rate limiting:** in-process/Redis limiter with per-IP and per-account rules
  for login, register, forgot-password, tracking, verification, uploads and
  payments; nginx adds coarse per-IP limits in production. Configure thresholds
  through env variables and tune after load testing.
- **Idempotency:** client-supplied `Idempotency-Key` on request creation,
  submission, payment initiation and other state-changing calls prevents duplicate
  side effects on retries; replayed responses carry `Idempotent-Replayed: true`.
- **Audit log:** security-relevant actions (logins/failures/lockouts, refreshes,
  password/2FA changes, admin mutations, request transitions, sensitive reveals,
  payment/ certificate events, exports, anonymization) are recorded with actor,
  action, entity, IP, user agent, details and timestamp. `audit_logs` is append-only:
  DB triggers block UPDATE and DELETE (SQLite and PostgreSQL), plus ORM guards and
  tests; admins can filter and export CSV.
- **Error handling:** generic error envelope with machine codes, no stack traces
  to clients; validation errors identify fields only.
- **Dependencies:** bandit static scan passes (`-ll`); `pip-audit` results are
  listed below.

## 5. Known dependency advisories

`pip-audit -r backend/requirements.txt` against the advisory database on
2026-12-18 reported **164 advisories across 7 packages** pinned in this build:

| Package | Pinned version | Advisories reported | Notes |
| --- | --- | --- | --- |
| pillow | 11.1.0 | 56 | Image decoding/processing; fixed in 12.x/13.x lines |
| pypdf | 5.1.0 | 67 | PDF parsing; only used in certificate post-processing/tests — upgrade planned |
| pyjwt | 2.10.1 | 17 | JWT parsing; upgrade to latest 2.x |
| cryptography | 44.0.0 | 7 | Older 2026 advisories; upgrade to current stable |
| python-multipart | 0.0.20 | 6 | Multipart upload parsing; upgrade to ≥0.0.31 |
| starlette | 0.41.3 | 7 | FastAPI 0.115 pins `<0.42`; upgrade FastAPI + Starlette together |
| weasyprint | 63.1 | 4 | HTML→PDF; upgrade and re-test Devanagari/QR rendering |

**Risk:** real citizen data and uploaded documents should not be processed on
these pinned versions until dependencies are upgraded and regression-tested.
Most of these paths are reachable (multipart uploads, PDF generation/receipts,
JWT validation, image processing), so this is the **first pre-go-live hardening
task** tracked in README §11. The project rule for this build was not to upgrade
the verified environment's installed packages; `make audit` and CI's `security`
job surface the findings. After upgrading, re-run `pytest --cov`, `mypy`, `ruff`,
`bandit`, `pip-audit`, and the Playwright E2E suite, then repeat the go-live
checklist.

## 6. Privacy and data lifecycle

- Data minimization: public tracking/verification never returns names beyond an
  initial, phone or address; staff views mask sensitive values until revealed.
- Purpose limitation: data is used for municipal service delivery; privacy notice
  and terms pages explain processing.
- Retention: default reference `DATA_RETENTION_DAYS=3650`; municipality should
  define and approve a retention schedule. Anonymization removes personal
  identifiers while preserving aggregate/audit integrity.
- Access: citizens see only their own data; staff see only their ward/municipality;
  admin actions and sensitive reveals are audited; exports (CSV/XLSX) should be
  handled as confidential records by the receiving office.
- Backups and exports must be stored/transferred encrypted and access-controlled.

## 7. Incident response (summary)

1. **Contain:** restrict firewall/security group; if compromise is suspected,
   rotate `JWT_SECRET` (invalidates access tokens), deactivate affected accounts,
   revoke sessions, rotate DB/Redis/SMTP/payment credentials and `FERNET_KEYS`
   (with re-encryption via RUNBOOK §5).
2. **Preserve evidence:** snapshot logs/audit log/DB before destructive actions;
   do not delete `audit_logs` (append-only).
3. **Assess:** use audit log filters by action/entity/date/user and request ids;
   determine data accessed/modified.
4. **Eradicate and recover:** patch the vulnerability, restore from a verified
   clean backup if integrity is affected, validate `/ready` and smoke tests.
5. **Notify:** follow municipality/government data-breach and CERT-Nepal
   obligations; document timeline and decisions.
6. **Post-incident:** add regression tests, update this document and the threat
   model, and review monitoring rules.

## 8. Secure development practices

- Changes reviewed and covered by tests; server-side authorization tests are
  required for new endpoints. CI runs ruff, mypy, pytest with ≥80% coverage,
  frontend syntax/i18n checks, bandit and pip-audit (non-blocking for advisories),
  plus Playwright E2E on pull requests/dispatch.
- Secrets only via environment/secret store; `.env*` files (except examples) and
  storage artifacts are git-ignored and excluded from delivery ZIPs.
- Before go-live, configure OS patching, Docker image updates, log retention and
  vulnerability scanning in the deployment pipeline.

## 9. Security contact

The municipality should name a security owner and published contact channel
(e.g. `security@<municipality>.gov.np`) before launch, with an escalation path to
the hosting agency and CERT-Nepal. Report vulnerabilities privately; do not test
against production citizen data.
