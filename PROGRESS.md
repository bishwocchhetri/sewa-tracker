# Sewa Tracker — Build Progress

This file is the build checklist and running log. All phases are complete for
version 1.0.0 (2026-12-18). Known limitations are documented in README §7 and §11.

## Environment notes (recorded 2026-12-18)

- Host: Linux cloud workspace, Python 3.12.3, Node 24.22.1, Info-ZIP 3.0.
- **Docker is not installed** in this workspace. `docker compose config` and image
  builds cannot be run here. Fallback: the API, tests and frontend run directly on
  the host with SQLite + an in-process Redis-compatible fallback, while the
  Docker/PostgreSQL/Redis configuration remains the deployment target.
- **PostgreSQL, Redis, nginx, pg_dump/pg_restore and ClamAV binaries are not
  installed** on the host. Tests use SQLite and an in-memory cache. PostgreSQL-
  specific behaviour (JSONB, `SELECT ... FOR UPDATE`, triggers, EXPLAIN) is
  implemented in models/migrations and cannot be executed here. The SQLite fallback
  still enforces audit-log immutability with triggers. ClamAV scanning falls back to
  a signature scanner for the EICAR test pattern when `CLAMAV_HOST` is not set.
- **WeasyPrint native libraries** live in `/tmp/wplibs/lib` on this host; run
  Python/tests with `LD_LIBRARY_PATH=/tmp/wplibs/lib`. Docker installs the Debian
  packages instead.
- **Playwright Chromium** was downloaded, but the host lacks the required OS
  browser libraries (`libnss3`, `libatk*`, `libgbm`, …) and has no `sudo`.
  E2E tests therefore skip locally and run in CI.
- `samples/` was empty when the build started. All default services are therefore
  marked **unverified** (`is_verified=false`) and use the default definitions in the
  brief; `samples/addresses-sample.csv` and `samples/README.md` were added.

## Phase checklist

- [x] 1. Skeleton, docker-compose (dev), config, models, Alembic migrations, audit-log trigger, seed script
- [x] 2. Auth: JWT, rotating refresh tokens, lockout, 2FA, password reset, role/tenant/ward dependencies, encryption of sensitive fields
- [x] 3. Services, dynamic forms, service versioning, requests, state machine with locking, status history, tracking codes with checksum, workflow tests
- [x] 4. Uploads with ClamAV, staff review flow, claim and assignment, bulk actions
- [x] 5. Payments (eSewa, Khalti sandbox, manual, fake gateway), certificates with PDF and QR verification
- [x] 6. Notifications, background worker, templates, SLA reminders, holidays
- [x] 7. Design system and frontend: tokens, components, i18n, BS date picker, then citizen pages, public pages, staff pages, admin pages including form builder and template editor
- [x] 8. PWA, accessibility pass, performance pass, print styles, Playwright end-to-end tests
- [x] 9. Production hardening: prod compose, nginx, TLS docs, backups and restore test, metrics, CI, security scans, load test
- [x] 10. Documentation (README, RUNBOOK, DEPLOYMENT, SECURITY, THREAT_MODEL, user guides in ne + en), full test run, clean-up, ZIP delivery

Notes on partially unverifiable items:
- Phase 8 E2E tests were written (`backend/tests/e2e/test_happy_path.py`) but skipped
  on this host (4 skipped) for missing browser OS libraries; verified via browser
  smoke session instead.
- Phase 9 backup/restore scripts were written and syntax-checked, but PostgreSQL
  backup/restore could not be executed on this host; restore rehearsal is required
  in staging before go-live. `docker compose`/`nginx -t` could not be run here.

## Phase log

### Phase 1 — Skeleton, data model, migrations, seed
- Created FastAPI app factory, settings (`backend/app/core/config.py`), SQLAlchemy
  2.0 models, Alembic environment and initial migration `be77e0b1e1a6` with
  audit-log append-only triggers.
- `alembic upgrade head` → exit 0 (`Running upgrade -> be77e0b1e1a6, initial schema`).
- `python -m app.seed` → exit 0, created demo municipality “नमुना नगरपालिका / Namuna
  Municipality”, 5 wards, 6 unverified services, default certificate/notification
  templates, holidays and 5 demo users (`superadmin@sewa.gov.np`,
  `admin@namuna.gov.np`, `clerk@namuna.gov.np`, `officer@namuna.gov.np`,
  `citizen@example.com`; password `SewaDemo#2026`).
- Dockerfile, dev/prod compose files, entrypoint and nginx config authored in Phase 9
  (not runnable here — see environment notes).

### Phase 2 — Authentication and authorization
- Implemented argon2id passwords, JWT access tokens, rotating hashed refresh tokens
  in HttpOnly SameSite=Strict cookies, CSRF double-submit, lockout/rate limits,
  password reset, TOTP 2FA, role/municipality/ward dependencies, Fernet encryption
  for sensitive fields and audited reveals.
- `pytest tests/test_auth.py tests/test_authorization.py -q` → 16 passed (6
  authorization + 10 auth; after adding regression tests).
- Bugs found and fixed during later browser verification: login did not commit the
  refresh-token row (session lost on reload) and user serializers returned encrypted
  phone ciphertext. Added regression test
  `test_login_refresh_token_persists_and_profile_phone_is_decrypted`.

### Phases 3–6 — Services, forms, workflow, uploads, payments, certificates, notifications
- Implemented versioned services and dynamic forms, request lifecycle with state
  machine/locking/history, checksummed tracking codes, SLA with Saturdays/holidays,
  document uploads with magic-byte checks/image re-encode/ClamAV-EICAR scanning,
  staff claim/transition/bulk/notes/export, payments (fake, eSewa, Khalti, manual),
  WeasyPrint certificates with QR + public verification + revocation, notifications
  with templates, ARQ worker and SLA reminders with dedupe, admin and super-admin
  APIs.
- Test files added: `test_workflow.py`, `test_forms.py`, `test_uploads.py`,
  `test_payments_certificates.py`, `test_tracking_and_sla.py`,
  `test_notifications.py`, `test_admin.py`, `test_authorization.py`,
  `test_bs_date.py`.
- Fixed along the way: fee total numeric coercion; reminder dedupe now ignores
  normal status notifications; anonymization keeps readable scrubbed values; audit
  entity filter; certificate summary includes `verification_code`; added
  `GET /api/v1/public/payment-methods`.

### Phase 7 — Frontend
- Built tokens/base/components CSS (light/dark, status tokens, print styles),
  i18n (`en.json`/`ne.json`), BS conversion table 2070–2095, BS date picker,
  API/auth/router/app shell, header/sidebar/drawer/bottom nav, offline banner,
  service worker, manifest and icons; bundled Chart.js 4.4.7 and Noto Sans
  Devanagari/Inter fonts locally.
- Pages written: public (landing, services, service detail, track, verify, payment
  result, help, privacy, terms), auth (login, register, forgot/reset, profile/2FA),
  citizen (dashboard, requests, wizard with autosave/docs/review, detail, notifications),
  staff (dashboard with charts, queue/my-work with filters/tabs/bulk/saved views/
  export, request detail), admin (services list/editor with form builder and
  versioning, certificate templates list/editor with sandboxed live preview, wards,
  users, holidays, branding, notification templates, audit logs, reports), super
  (municipalities, admins).
- `node --check` on all frontend modules + `sw.js` → passed.
- `python scripts/check_i18n.py` → `i18n check passed: 844 keys in both languages,
  617 literal keys used in JS.`
- Browser smoke session against a seeded local server (through the chat preview
  browser) rendered: landing, login, admin services/editor/templates/wards/users/
  holidays/branding/notification-templates/audit/reports, super-admin pages,
  citizen dashboard/requests/request detail/wizard/notifications/profile, staff
  dashboard/queue/request detail — no application console errors (manifest fetch
  403 came from the preview proxy; `/manifest.json` returns 200 locally).
- Bugs found and fixed in this phase: admin wards/holidays temporal-dead-zone error;
  report in-progress `NaN`; raw category `recommendation` and missing super-admin
  labels; missing common address labels; frontend status `FORWARDED_TO_OFFICER`
  aligned to backend `PENDING_APPROVAL` (bulk forward + active filters + tabs);
  inline-style dependency for certificate preview handled by allowing
  `style-src 'self' 'unsafe-inline'` while keeping `script-src 'self'`.
- Verified session persistence across reload and refresh-token rotation after the
  login commit fix via curl (`login:200 refresh:200`) and browser reload.

### Phase 8 — PWA, accessibility, performance, print, E2E
- Service worker precache list validated against existing assets (no missing
  paths); offline page and manifest present; icons 192/512/maskable/favicon.
- Accessibility pass implemented: landmarks, skip link, labelled controls, focus
  styles, reduced-motion, aria-live toasts, keyboard-operable modal/menu, `/`
  queue search shortcut, print stylesheet (`no-print`, print slip).
- Performance: local bundled assets, no framework/runtime CDN, small ES modules;
  no Lighthouse run on this host.
- Playwright suite written: `backend/tests/e2e/test_happy_path.py` (4 tests).
  `playwright install chromium` downloaded Chromium 131 successfully, but launching
  failed with missing host libraries (libnss3/libatk/libgbm/…). Running
  `pytest tests/e2e -m e2e -v` → **4 skipped in 2.63s**; CI includes an `e2e` job
  with `playwright install chromium` after `apt-get` native libs.

### Phase 9 — Hardening, DevOps, docs config, scans
- Added: `docker/backend.Dockerfile`, `docker/entrypoint.sh`,
  `docker-compose.yml` (dev: PostgreSQL 16, Redis 7, ClamAV, API, worker),
  `docker-compose.prod.yml` (+ nginx, TLS, health checks, volumes, logging limits),
  `nginx/nginx.conf` (TLS, HSTS/CSP/security headers, gzip, SPA fallback, API proxy,
  rate limits), `.env.example`, `.env.prod.example`, `.gitignore`,
  `backend/requirements.txt` + `requirements-dev.txt`, `mypy.ini`, `pytest.ini`,
  `.github/workflows/ci.yml`, `Makefile`.
- Scripts: `seed.sh`, `backup.sh`, `restore.sh`, `import_addresses.py`,
  `rotate_keys.py`, `loadtest.py`, `run_e2e.sh`, `check_i18n.py`, `build_zip.sh`.
  `bash -n scripts/*.sh` → passed.
- **Lint:** `ruff check app tests` → `All checks passed!` (initial 20 findings
  fixed).
- **Types:** `mypy app` → `Success: no issues found in 51 source files` (mypy.ini
  added; annotations fixed).
- **Bandit:** `bandit -q -r app -ll -x tests` → exit 0, no issues reported.
- **pip-audit:** `pip-audit -r requirements.txt` → exit 1, **164 advisories across
  7 packages** (pillow 56, pypdf 67, pyjwt 17, cryptography 7, python-multipart 6,
  starlette 7, weasyprint 4) under the 2026 advisory database. Dependencies were
  not upgraded per project rule; documented as the top pre-go-live hardening task
  in README §11, SECURITY.md §5 and THREAT_MODEL.md §6.
- **Docker/nginx/PostgreSQL/Redis/ClamAV:** not executable on host (no binaries) —
  configuration only; must be verified in staging.
- **Backup/restore:** scripts written and syntax-checked; `pg_dump`/`pg_restore`
  absent, so restore was not executed here; rehearsal required before go-live.
- **Address importer:** `python scripts/import_addresses.py --file
  samples/addresses-sample.csv --dry-run` → validated 2 municipalities + 5 wards,
  no writes.
- **Load test:** `locust -f scripts/loadtest.py --host http://127.0.0.1:3000
  --headless -u 10 -r 2 -t 10s --only-summary` → 58 requests, 0 failures,
  aggregate p95 ≈ 94 ms, avg ≈ 21 ms (local SQLite, single API process).
- **Full test + coverage:** `pytest tests -q --cov=app
  --cov-report=term-missing:skip-covered` → **77 passed, 4 skipped (E2E),
  87% coverage**, 178.41 s, exit 0.

### Phase 10 — Documentation, cleanup, delivery
- Docs written: README (overview, architecture, quick starts, env vars, make
  commands, API, workflow diagram, role matrix, demo creds, tests, deployment,
  security, 18 Assumptions, go-live checklist, not built yet/next steps),
  RUNBOOK, DEPLOYMENT, SECURITY, THREAT_MODEL, USER_GUIDE_CITIZEN/STAFF/ADMIN
  (Nepali + English), Grafana dashboard JSON, CHANGELOG, LICENSE,
  samples/README.md + addresses-sample.csv.
- Cleaned caches/runtime artifacts and removed empty directories; built
  `../sewa-tracker-final.zip` with `scripts/build_zip.sh` excluding `.env`/`.env.*`
  (examples kept), `.venv`, caches, coverage, local databases, uploads,
  certificates, branding, backups, logs and archives.
- ZIP content verification performed after build (entry count and excluded-file
  checks recorded in the final report).
