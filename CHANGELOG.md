# Changelog

All notable changes to Sewa Tracker are documented here. The format follows
Keep a Changelog and versions follow Semantic Versioning.

## [Unreleased] - Shivraj Municipality deployment

### Changed

- Seeded tenant is now **Shivraj Municipality, Chandrawata, Kapilvastu, Lumbini**
  (शिवराज नगरपालिका) with its real contact details, 11 wards and the ward
  chairpersons published on shivrajmun.gov.np.
- Demo account e-mails and test fixtures now use the `shivrajmun.gov.np` domain.

### Added

- `SEED_DEMO_USERS` setting: when false (required in production), the seed creates
  the initial admin accounts from `ADMIN_EMAIL`/`ADMIN_PASSWORD` (and optionally
  `SUPERADMIN_EMAIL`/`SUPERADMIN_PASSWORD`) instead of the public demo accounts.
- Production start-up validation refuses `SEED_DEMO_USERS=true`.

## [1.0.0] — 2026-12-18

First complete delivery of the multi-municipality Sewa Tracker platform.

### Added

- **Backend (FastAPI, SQLAlchemy 2, Alembic, PostgreSQL/Redis-ready)**
  - Auth: argon2id passwords, JWT access tokens, rotating hashed refresh tokens
    in HttpOnly SameSite=Strict cookies, CSRF double-submit, lockout and rate
    limits, password reset, TOTP 2FA setup/verify/reset, role + municipality +
    ward authorization dependencies.
  - Multi-tenant catalogue: municipalities, wards, services with versioning,
    dynamic form schemas (10 field types, validation, `visible_if`, sensitive
    field encryption), certificate templates with live preview.
  - Requests: drafts with autosave, idempotent submission, document upload with
    magic-byte validation, image re-encoding, ClamAV/EICAR scanning, checksummed
    tracking codes, SLA due dates skipping Saturdays and holidays, history,
    internal notes, feedback, cancellation, anonymization.
  - Workflow state machine with row locking, transition rules populated per
    service version, claim/assign, bulk transitions, optimistic conflict errors.
  - Payments: fake gateway (signed), eSewa v2 form + status verification, Khalti
    initiate + lookup, manual counter payment confirmation, idempotency keys.
  - Certificates: WeasyPrint PDF with bundled Noto Sans Devanagari, QR code and
    public verification codes, download, revocation.
  - Notifications: per-status templates (ne/en), in-app + e-mail transport, ARQ
    worker with SLA reminders and dedupe; inline fallback without Redis.
  - Admin: services, form schema, templates/preview, wards + signatures, staff
    invitations/password/2FA reset, holidays, branding + logo, notification
    templates, append-only audit logs with DB triggers and CSV export, reports
    with CSV/XLSX export.
  - Super-admin: municipality tenants and municipality admin accounts.
  - System: `/health`, `/ready`, token-protected Prometheus `/metrics`,
    structured JSON request logs, security headers and strict CSP.
  - Seed data: demo municipality, 5 wards, 6 unverified example services, demo
    staff/citizen accounts, certificate and notification templates, holidays.
- **Frontend (vanilla JS ES modules, PWA)**
  - Design system tokens (light/dark), typography with bundled Noto Sans
    Devanagari/Inter, accessible components, toasts, modals, tables, charts.
  - Full Nepali/English i18n (844 keys each, parity-checked), BS date picker and
    formatting, Devanagari numerals toggle.
  - Public, auth, citizen, staff, admin and super-admin pages, including wizard,
    form builder, certificate template editor, reports, audit log and profile/2FA.
  - Service worker offline shell, manifest and icons.
- **Operations and quality**
  - Dockerfile (Python 3.12 + WeasyPrint native libs), dev and production
    Compose stacks, nginx TLS/static/proxy config, entrypoint migrations.
  - Backup/restore, seed, address CSV importer, encryption key rotation, Locust
    load test, E2E runner and ZIP builder scripts; Makefile; GitHub Actions CI.
  - Documentation: README with Assumptions and go-live checklist, RUNBOOK,
    DEPLOYMENT, SECURITY, THREAT_MODEL, user guides (ne + en), Grafana dashboard.
  - 77 backend tests passing with 87% coverage; ruff, mypy, bandit clean;
    Playwright E2E suite added (skipped on build host for missing browser libs).

### Fixed during development

- Login now commits the refresh-token row so sessions survive reload.
- User serializers decrypt phone instead of returning Fernet ciphertext.
- Admin wards/holidays initial-load ordering bug; report in-progress count NaN.
- Missing translations for recommendation category, super-admin labels and
  common address fields.
- Reminder dedupe now ignores normal status notifications; anonymization stores
  readable scrubbed values; fee total numeric coercion.

### Known limitations

- Docker/PostgreSQL/Redis/ClamAV/nginx were not runnable on the build host.
- `pip-audit` reports advisories for the pinned 2024/2025 dependency versions;
  upgrading FastAPI/Starlette/Pillow/pypdf/PyJWT/cryptography/python-multipart/
  WeasyPrint must be planned and regression-tested before go-live.
- Playwright E2E was skipped on the build host; runs in CI or with browser OS libs.
- No SMS gateway, CAPTCHA provider, offline upload queue or super-admin password
  reset for municipality admins.
