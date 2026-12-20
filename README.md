# Sewa Tracker — सेवा ट्रयाकर

A production-grade, multi-municipality service-delivery and application-tracking
platform for Nepali municipalities. Citizens apply for municipal services online,
upload documents, pay fees, track every step, and download verifiable certificates.
Ward staff, officers, municipality administrators and a super-admin manage the
workflow, content and tenants from dedicated workspaces.

The interface is **Nepali-first** with English and Awadhi (अवधी) options, real Bikram Sambat (BS)
dates, Devanagari numerals, bundled Noto Sans Devanagari, light/dark themes and a
strict no-framework frontend (vanilla JavaScript ES modules, PWA).

---

## 1. Overview

**Core capabilities**

- **Public portal** — municipality selector, service catalogue, service detail with
  fee/SLA/required documents, application tracking by tracking code (no personal
  data exposed), certificate verification by code/QR, payment result page, help/FAQ,
  privacy and terms pages. Help, privacy and terms text is included in Nepali and English.
- **Citizen workspace** — registration/login, dashboard, guided application wizard
  (service + ward → dynamic form → documents → review → submit) with draft autosave,
  request list and detail with timeline, correction/resubmission, cancel, payment
  (eSewa, Khalti, counter/manual, fake demo gateway), certificate download, feedback,
  notifications and profile/security (password change, TOTP 2FA, language/numerals).
- **Staff workspace** — role- and ward-scoped dashboard with charts, request queue
  with filters/tabs/saved views/bulk claim-start-review-forward/CSV export/keyboard
  shortcut `/`, request detail with sensitive-value reveal (audited), document
  verification, manual counter-payment confirmation, internal notes, status
  transitions with remarks, certificate revoke, printable application slip.
- **Administration** — services with dynamic form builder and versioning, certificate
  HTML template editor with sandboxed live preview, wards and chairperson signatures,
  staff invitations/role/ward assignment/password and 2FA resets, public holidays
  (BS dates, excluded from SLA), municipality branding/logo, notification templates,
  append-only audit log with filters/CSV export, and reports (status/service/ward,
  SLA, fees, feedback) with CSV/XLSX export.
- **Super administration** — municipality tenants and municipality admin accounts.
- **Platform** — JWT access tokens + rotating refresh cookies, argon2id passwords,
  TOTP, encrypted sensitive fields with key-rotation support, CSRF double-submit,
  rate limiting and lockout, ClamAV scanning (EICAR fallback in dev), idempotency
  keys, append-only audit log enforced by DB triggers, SLA with holidays, ARQ worker
  for reminders/e-mail/scanning, Prometheus metrics, structured JSON logs, Docker/
  nginx deployment, backups/restore, CI and Playwright E2E tests.

**Technology**

| Layer | Stack |
| --- | --- |
| API | Python 3.12, FastAPI 0.115, SQLAlchemy 2.0 (sync), Alembic, Pydantic v2 |
| Data | PostgreSQL 16 (production), SQLite (tests/local dev), Redis 7 (cache, rate limit, ARQ queue) |
| Security | argon2id, PyJWT, Fernet (`cryptography`), pyotp, CSRF double-submit, ClamAV |
| Documents | WeasyPrint 63 (HTML → PDF, bundled Noto Sans Devanagari), qrcode, pypdf, openpyxl |
| Jobs | ARQ worker (SLA reminders every 30 min, e-mail, scan, daily backup marker) |
| Frontend | Vanilla JS ES modules, CSS custom-property design tokens, Chart.js 4.4.7 bundled locally, PWA service worker |
| Edge | nginx 1.27 (TLS, static files, reverse proxy, rate limits) |
| Quality | pytest + httpx + pytest-cov, Playwright, ruff, mypy, bandit, pip-audit, Locust, GitHub Actions |

---

## 2. Architecture

```mermaid
flowchart LR
    subgraph Browser
      PWA["PWA / SPA<br/>vanilla JS ES modules + Chart.js<br/>ne/en, BS dates, offline shell"]
    end
    subgraph Edge["nginx (production)"]
      TLS["TLS 1.2/1.3<br/>static frontend + /api proxy<br/>CSP & security headers"]
    end
    subgraph App["Backend containers"]
      API["FastAPI API<br/>/api/v1/*"]
      WORKER["ARQ worker<br/>SLA reminders, email, scan"]
    end
    subgraph Data["Stateful services"]
      PG[("PostgreSQL 16<br/>audit triggers, JSONB")]
      REDIS[("Redis 7<br/>cache, limits, queue")]
      CLAM["ClamAV<br/>upload scanning"]
      FILES["File storage volume<br/>uploads, certificates, branding, backups"]
    end
    PAY["eSewa / Khalti<br/>payment gateways"]
    SMTP["SMTP relay"]
    PROM["Prometheus / Grafana"]

    PWA --> TLS --> API
    PWA -. "direct in local dev" .-> API
    API --> PG
    API --> REDIS
    API --> CLAM
    API --> FILES
    API --> PAY
    API --> SMTP
    WORKER --> PG
    WORKER --> REDIS
    WORKER --> SMTP
    PROM -->|"/api/v1/metrics (token)"| API
```

**Request workflow (state machine)**

```mermaid
stateDiagram-v2
    [*] --> DRAFT: create draft (service/ward)
    DRAFT --> SUBMITTED: submit (required docs clean)
    DRAFT --> CANCELLED: cancel draft
    SUBMITTED --> CANCELLED: citizen cancels
    DRAFT --> PAYMENT_PENDING: continue to payment when fee due
    PAYMENT_PENDING --> SUBMITTED: payment verified
    SUBMITTED --> UNDER_REVIEW: ward clerk starts review
    UNDER_REVIEW --> NEEDS_CORRECTION: clerk requests correction
    NEEDS_CORRECTION --> SUBMITTED: citizen edits & resubmits
    UNDER_REVIEW --> PENDING_APPROVAL: clerk forwards (services needing officer approval)
    UNDER_REVIEW --> READY_FOR_COLLECTION: clerk approves & issues certificate (services without officer approval)
    PENDING_APPROVAL --> APPROVED: ward officer approves (certificate generated)
    PENDING_APPROVAL --> REJECTED: ward officer rejects (remark required)
    APPROVED --> READY_FOR_COLLECTION: officer marks ready for collection
    READY_FOR_COLLECTION --> COMPLETED: collected / completed
    COMPLETED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
```

Each municipality has its own service versions, workflow transitions, wards,
staff, branding, certificate templates and notification templates. Every query
for staff, admin and super-admin routes is scoped by role + municipality + ward
(with explicit IDOR checks and tests).

**Repository layout**

```
sewa-tracker/
├── backend/
│   ├── app/
│   │   ├── core/        config, db, security, encryption, cache, rate limit, metrics, logging
│   │   ├── models/      SQLAlchemy 2.0 models (one module per domain group)
│   │   ├── schemas/     Pydantic v2 request/response models
│   │   ├── routers/     auth, public, requests, staff, admin, super_admin, system
│   │   ├── services/    auth, catalog, forms, storage, requests, workflow, sla,
│   │   │                certificates, notifications, admin, audit, payments/*
│   │   ├── workers/     ARQ tasks + inline fallback dispatcher
│   │   ├── utils/       BS date conversion, Nepali phone/citizenship helpers
│   │   ├── main.py      app factory, security headers, SPA static serving
│   │   └── seed.py      demo tenant, services, templates, staff, holidays
│   ├── alembic/         initial migration + audit triggers
│   ├── tests/           pytest suites + tests/e2e Playwright tests
│   ├── requirements.txt / requirements-dev.txt / mypy.ini / pytest.ini
├── frontend/
│   ├── index.html, offline.html, manifest.json, sw.js
│   ├── css/             tokens.css, base.css, components.css
│   ├── i18n/            en.json, ne.json (844 keys each, parity-checked)
│   ├── js/              app.js, router.js, api.js, auth.js, i18n.js, bs.js
│   │   ├── components/  ui, forms, dropzone, charts, bs-datepicker,
│   │   │                form-builder, template-editor, request-parts
│   │   └── pages/       public, auth, citizen, staff, admin, super
│   └── assets/          fonts (Noto Sans Devanagari), icons, chart.umd.min.js
├── docker/              backend.Dockerfile, entrypoint.sh
├── docker-compose.yml   dev stack (Postgres 16, Redis 7, ClamAV, API, worker)
├── docker-compose.prod.yml  production stack + nginx
├── nginx/nginx.conf     TLS, static, proxy, security headers, rate limits
├── scripts/             seed, backup, restore, import_addresses, rotate_keys,
│                        loadtest, run_e2e, check_i18n, build_zip
├── samples/             addresses-sample.csv + README
├── docs/                RUNBOOK, DEPLOYMENT, SECURITY, THREAT_MODEL, user guides, Grafana JSON
└── .github/workflows/ci.yml
```

**API** (all under `/api/v1`, OpenAPI disabled in production)

- `POST /auth/register|login|refresh|logout|forgot-password|reset-password|change-password`,
  `POST /auth/2fa/setup|verify`, `GET /auth/me|csrf`
- `GET /public/municipalities`, `/public/services`, `/public/services/{id}`,
  `/public/payment-methods`, `/public/track/{code}`, `/public/verify/{code}`,
  logo and ward-signature files
- `POST /requests`, `GET /requests/mine`, `GET|PUT /requests/{id}`,
  `POST /requests/{id}/documents`, `DELETE .../documents/{doc_id}`,
  `POST /requests/{id}/submit|cancel|pay|feedback`, certificate/history endpoints
- `GET /notifications`, `PATCH /notifications/{id}/read`, `POST /notifications/read-all`
- `GET /payments/{id}/callback` (gateway return)
- Staff: `GET /staff/dashboard/stats`, `GET /staff/requests` (+CSV export),
  `GET /staff/requests/{id}`, claim/transition/notes/bulk-transition, document
  verify/download, manual payment confirm, certificate download/revoke
- Admin: services + form-schema + activate/deactivate, certificate templates +
  preview, wards + signatures, users + reset password/2FA, citizen anonymization,
  holidays, branding + logo, notification templates, audit logs + CSV export,
  reports summary + CSV/XLSX export
- Super-admin: municipalities CRUD/deactivate, municipality admins CRUD/deactivate
- System: `GET /health`, `GET /ready`, `GET /metrics` (requires `X-Metrics-Token`)

JSON errors use `{"detail": "...", "code": "MACHINE_CODE", "errors": {...}}`.

---

## 3. Quick start

### 3.1 Local development on the host (no Docker, SQLite)

Prerequisites: Python 3.12, Node 24 (only for syntax checks), and on Linux the
native Pango/Cairo libraries for WeasyPrint (Debian/Ubuntu package names):
`libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libcairo2 libgdk-pixbuf-2.0-0 shared-mime-info fonts-noto-core`.
If those libraries are in a non-standard prefix, set `LD_LIBRARY_PATH` (the build
host used `/tmp/wplibs/lib`).

```bash
cd sewa-tracker
cp .env.example .env                 # optional; defaults work for local dev
make venv                            # python3 -m venv backend/.venv + pip install -r requirements-dev.txt
make migrate                         # alembic upgrade head (SQLite at storage/sewa.db by default)
make seed                            # demo tenant + demo accounts (password SewaDemo@2026)
make dev                             # uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open <http://localhost:8000>. Swagger UI is available only when `APP_ENV != production`
at `/docs`. The same FastAPI process serves the SPA with history fallback, and the
service worker precaches the app shell for offline use.

Without `make`, the equivalent commands are:

```bash
cd backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**Demo accounts** (password for all: `SewaDemo#2026`; municipality “शिवराज नगरपालिका /
Shivraj Municipality”, Chandrawata, Kapilvastu, 11 wards, 6 example services):

| Role | Email | Lands on |
| --- | --- | --- |
| Citizen | `citizen@example.com` | `/dashboard` |
| Ward clerk (Ward 1) | `clerk@shivrajmun.gov.np` | `/staff` |
| Ward officer (Ward 1) | `officer@shivrajmun.gov.np` | `/staff` |
| Municipality admin | `admin@shivrajmun.gov.np` | `/admin` |
| Super admin | `superadmin@sewa.gov.np` | `/super` |

### 3.2 Development stack with Docker Compose

```bash
cp .env.example .env
docker compose up --build
# API + SPA: http://localhost:8000   (Postgres 16, Redis 7, ClamAV included)
```

On Windows without `make`, use the helper: `.\scripts\docker.ps1 dev-up` (and
`prod-up`, `logs`, `down`, `seed`, `status`, `psql`).

The dev compose file runs migrations automatically and seeds demo data when
`RUN_SEED=1` (default). ClamAV needs a minute or two to load its signature
database on first start.

### 3.3 Production (summary — full steps in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md))

```bash
cp .env.prod.example .env.prod        # fill every CHANGEME secret, chmod 600
mkdir -p certs && cp /path/fullchain.pem /path/privkey.pem certs/   # real TLS certs
make prod-up                          # nginx :80/:443, api, worker, db, redis, clamav
docker compose --env-file .env.prod -f docker-compose.prod.yml exec api python -m app.seed   # ONLY on a fresh demo/seed run
```

In production the API refuses to start when debug mode, dev secrets, insecure
cookies, missing metrics token, disabled mandatory staff 2FA, demo seeding, or the
console SMS provider with phone verification enabled are detected
(`Settings.validate_production`). nginx serves the static frontend, terminates TLS,
proxies `/api/`, and enforces edge rate limits; the API also enforces its own limits.

> **Windows note:** Docker Desktop on Windows 11 Home needs WSL2 (an administrator
> install and a reboot). Without it, run the app natively (`backend\.venv\Scripts\uvicorn`
> as in §3.1) for development and deploy the Docker stack on a Linux server (or this
> PC after enabling WSL2). Native Windows also needs the GTK3 runtime for WeasyPrint
> certificate PDFs; without it, PDF generation returns 503 while everything else works.
>
> **Frontend releases:** bump `VERSION` in `frontend/sw.js` whenever frontend files
> change, otherwise installed PWAs keep serving their cached assets.

---

## 4. Configuration (environment variables)

Settings load from `sewa-tracker/.env` then `sewa-tracker/backend/.env`
(environment variables win). See `.env.example` and `.env.prod.example`.

| Variable | Default (dev) | Notes |
| --- | --- | --- |
| `APP_ENV` | `development` | `development`, `test`, `production`; production enables strict startup checks |
| `DEBUG` | `true` | Must be `false` in production |
| `PUBLIC_URL`, `FRONTEND_URL`, `ALLOWED_ORIGINS` | `http://localhost:8000` | Links in e-mails/certificates, CORS allow-list (comma separated) |
| `SECRET_KEY`, `JWT_SECRET` | dev placeholders | ≥32 random chars in production; JWT HS256 access tokens (15 min) |
| `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS` | `15`, `7` | Refresh tokens rotate and are stored hashed (SHA-256) |
| `TRACKING_SECRET` | derived from `SECRET_KEY` | HMAC secret for tracking-code check suffix |
| `FERNET_KEYS` | dev key | Comma-separated Fernet keys; **first key encrypts**, others decrypt (rotation) |
| `METRICS_TOKEN` | `dev-metrics-token` | Required header `X-Metrics-Token` for `/api/v1/metrics` |
| `DATABASE_URL` | `sqlite:///storage/sewa.db` | Production: `postgresql+psycopg://…` (compose sets host `db`) |
| `REDIS_URL` | empty | Empty = in-process cache/limiter fallback (dev/tests). Production compose: `redis://redis:6379/0` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `10`, `20` | SQLAlchemy pool |
| `STORAGE_DIR`, `UPLOAD_DIR`, `CERTIFICATE_DIR`, `BRANDING_DIR`, `FRONTEND_DIR` | under `storage/`, `frontend/` | Paths inside the container are `/app/...` |
| `MAX_UPLOAD_BYTES`, `MAX_FILES_PER_REQUEST` | 10 MiB, 10 | JPG/PNG/WEBP/PDF only, magic-byte checked, re-encoded images |
| `COOKIE_SECURE`, `COOKIE_DOMAIN` | `false`, unset | Must be `true` in production (HTTPS) |
| `REQUIRE_2FA_FOR_STAFF` | `false` | Must be `true` in production; staff can still enrol 2FA voluntarily in dev |
| `RATE_LIMIT_ENABLED` | `true` | Per-IP and per-account rules; Redis-backed when configured |
| `CAPTCHA_ENABLED`, `CAPTCHA_SECRET` | `false`, empty | Optional captcha hook on registration/password reset |
| `DATA_RETENTION_DAYS` | `3650` | Policy reference for anonymization/retention |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_STARTTLS`, `EMAIL_FROM` | empty | Empty SMTP logs e-mails instead of sending |
| `PHONE_VERIFICATION`, `OTP_VALID_MINUTES` | `true`, `10` | 6-digit SMS OTP at registration when a mobile number is given |
| `SMS_PROVIDER`, `SPARROW_SMS_URL`, `SPARROW_SMS_TOKEN`, `SPARROW_SMS_IDENTITY` | `console`, Sparrow API URL, empty | `console` logs the SMS in dev; production requires a real provider (Sparrow SMS for Nepal) |
| `SEED_DEMO_USERS`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `SUPERADMIN_EMAIL`, `SUPERADMIN_PASSWORD` | `true`, `admin@shivrajmun.gov.np`, empty | Production must set `SEED_DEMO_USERS=false`; the seed then creates only the initial admin accounts with the given passwords |
| `CLAMAV_HOST`, `CLAMAV_PORT` | empty, 3310 | Empty = EICAR-signature fallback scanner for dev/tests |
| `PAYMENT_GATEWAY` | `fake` | `fake`, `esewa`, `khalti`; available gateways returned by `/public/payment-methods` |
| `ESEWA_*`, `KHALTI_*`, `FAKE_GATEWAY_SECRET` | sandbox defaults | Replace with production credentials; `FAKE_GATEWAY_SECRET` signs fake callbacks |
| `SENTRY_DSN`, `LOG_LEVEL` | empty, `INFO` | JSON structured logs to stdout |
| `LOGIN_LIMIT`, `REGISTER_LIMIT`, `FORGOT_LIMIT`, `TRACKING_LIMIT`, `VERIFY_LIMIT`, `UPLOAD_LIMIT`, `PAYMENT_LIMIT` | 20/5/5/60/60/30/20 | Requests per window used by the rate limiter |
| `RUN_MIGRATIONS`, `RUN_SEED` | `1`, `0` (prod) / `1` (dev) | Used by the container entrypoint |

Compose-only variables: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`.

---

## 5. Make commands

Run `make help` for the list. Highlights:

| Command | Purpose |
| --- | --- |
| `make venv` / `make install` | Create the virtualenv / install dev dependencies |
| `make migrate` / `make seed` | Alembic upgrade / migrate + demo seed |
| `make dev` | Run API + SPA locally on `:8000` |
| `make test` / `make cov` | pytest / pytest with coverage and `--cov-fail-under=80` |
| `make lint` / `make typecheck` | `ruff check app tests` / `mypy app` |
| `make security` / `make audit` | bandit + pip-audit / pip-audit alone |
| `make check-js` | `node --check` all frontend modules + i18n parity/key check |
| `make e2e` | Playwright E2E against a running seeded server |
| `make up` / `make down` / `make logs` | Dev Docker Compose stack |
| `make prod-up` / `make prod-down` / `make prod-logs` | Production compose stack |
| `make backup` / `make restore` | Database + storage backup / restore |
| `make import-addresses FILE=…` | Import municipalities/wards CSV |
| `make rotate-keys` | Re-encrypt sensitive columns with the first `FERNET_KEYS` entry |
| `make loadtest HOST=…` | Locust public-endpoint load test |
| `make zip` | Build `../sewa-tracker-final.zip` excluding secrets/artifacts |

---

## 6. Role matrix

| Capability | Citizen | Ward clerk | Ward officer | Municipality admin | Super admin |
| --- | --- | --- | --- | --- | --- |
| Register/login, own profile & 2FA | ✅ | ✅ | ✅ | ✅ | ✅ |
| Browse public services / track / verify | ✅ (public) | ✅ | ✅ | ✅ | ✅ |
| Create/edit/submit/cancel **own** requests, upload own documents, pay, download own certificate, feedback | ✅ | — | — | — | — |
| View requests in assigned **ward** | — | ✅ ward | ✅ ward | ✅ municipality | — |
| Claim request / start review / request correction / forward to officer / bulk actions | — | ✅ (transition rules) | ✅ (forwarded queue) | ✅ view + monitor | — |
| Approve / reject / ready-for-collection / complete / verify documents / internal notes | — | per workflow | ✅ | ✅ view | — |
| Reveal masked sensitive values (phone, citizenship, etc.) — audited | — | ✅ (audited) | ✅ (audited) | ✅ (audited) | — |
| Confirm counter/cash payment (manual) | — | ✅ | ✅ | ✅ | — |
| Revoke certificate | — | — | ✅ | ✅ | — |
| Manage services, form schemas, certificate templates, wards/signatures, holidays, branding, notification templates | — | — | — | ✅ municipality | — |
| Invite/edit/deactivate staff in own municipality, reset password/2FA, anonymize citizen | — | — | — | ✅ | — |
| Reports and exports, audit log + CSV export | — | own queue CSV | own queue CSV | ✅ municipality | — |
| Create/edit/deactivate municipalities, create/deactivate municipality admins | — | — | — | — | ✅ |
| Cross-municipality data | — | never | never | never | tenants/admins only (no citizen request browsing) |

Authorization is enforced server-side in dependencies and services (role +
municipality + ward), not only in the UI. Tests in `tests/test_authorization.py`
cover cross-ward/cross-municipality/IDOR attempts.

---

## 7. Tests and verification

Commands used on the build host (Linux, Python 3.12.3, Node 24.22.1):

| Check | Command | Result |
| --- | --- | --- |
| Backend tests + coverage | `cd backend && LD_LIBRARY_PATH=/tmp/wplibs/lib .venv/bin/pytest tests -q --cov=app --cov-report=term-missing:skip-covered` | **77 passed, 4 skipped (E2E), 87% coverage** in 178 s |
| Lint | `.venv/bin/ruff check app tests` | All checks passed |
| Types | `.venv/bin/mypy app` | Success: no issues in 51 source files |
| Security static analysis | `.venv/bin/bandit -q -r app -ll -x tests` | No issues (exit 0) |
| Dependency audit | `.venv/bin/pip-audit -r requirements.txt` | **164 advisories in 7 packages** under the 2026 advisory DB — see [docs/SECURITY.md](docs/SECURITY.md#known-dependency-advisories) and “Not built yet” below |
| Frontend syntax | `node --check` on all `frontend/js/**/*.js` + `sw.js` | Passed |
| i18n parity & keys | `python scripts/check_i18n.py` | 844 keys in both languages, 617 literal keys used, no missing keys |
| Shell syntax | `bash -n scripts/*.sh` | Passed |
| Playwright E2E | `pytest tests/e2e -m e2e -v` | **4 skipped on this host** — Chromium downloaded, but required OS libraries (libnss3, libatk, libgbm, …) are not installed and `sudo` is unavailable. The suite runs in CI (`e2e` job) or any machine with `playwright install --with-deps chromium` |
| Browser smoke check | Browser session against the running dev server | Landing, login, admin services/editor/templates/wards/users/holidays/branding/notification templates/audit/reports, super-admin pages, citizen dashboard/requests/wizard/notifications/profile, staff dashboard/queue/detail all rendered without console errors (manifest fetch 403 came from the preview proxy, not the app; `/manifest.json` returns 200 locally) |
| Load test | `locust -f scripts/loadtest.py --host http://127.0.0.1:3000 --headless -u 10 -r 2 -t 10s --only-summary` | 58 requests, 0 failures, aggregate p95 ≈ 94 ms (local SQLite, single process) |
| Address CSV importer | `python scripts/import_addresses.py --file samples/addresses-sample.csv --dry-run` | Validated 2 municipalities + 5 wards |

Bugs found and fixed during browser verification:

- `POST /api/v1/auth/login` issued a refresh token without committing it, so the
  first page reload lost the session; fixed with `db.commit()` and a regression test.
- `/auth/me` and user serializers returned the Fernet ciphertext for `phone`; now
  decrypted for the serialized profile and covered by a test.
- Admin wards/holidays pages hit a temporal-dead-zone error before initial load;
  fixed.
- Reports summary showed `NaN` for in-progress counts; now derived from status totals.
- Service category `recommendation` and several super-admin labels rendered raw
  keys; translations added and checked by `scripts/check_i18n.py`.
- Certificate template live preview required inline styles inside the sandboxed
  (`sandbox=""`, script-free) iframe; the production CSP keeps `script-src 'self'`
  and allows `style-src 'self' 'unsafe-inline'` for that preview. All application
  scripts remain external files.

**Not executed on this build host** (documented honestly):

- `docker compose config/build/up` — Docker is not installed in the workspace.
  Compose files, Dockerfile, entrypoint and nginx config were written and
  syntax-reviewed but not executed here. Run `docker compose config` and a staging
  deploy before go-live.
- PostgreSQL/Redis/ClamAV runtime behaviour (triggers, `FOR UPDATE` locking,
  Redis limiter/cache, ClamAV daemon) — tests use SQLite + in-process cache and
  the EICAR fallback scanner. The migration and SQLite audit triggers were run;
  PostgreSQL-specific paths must be exercised in staging.
- Real eSewa/Khalti callbacks and SMTP delivery — tested with fake gateway/signed
  callback fixtures and logged e-mail transport only.
- `scripts/backup.sh` / `scripts/restore.sh` against PostgreSQL — `pg_dump`/
  `pg_restore` and a running compose db were not available on the host; restore
  must be rehearsed in staging before launch.

---

## 8. Deployment and operations

- **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** — server preparation, TLS, secrets,
  compose bring-up, seeding/bootstrap, upgrades, scaling notes, health checks.
- **[docs/PUBLIC_HOSTING.md](docs/PUBLIC_HOSTING.md)** — publishing to a VPS or the
  NITC government cloud at `https://sewa.shivrajmun.gov.np` (DNS, Let's Encrypt, backups, updates).
- **[docs/RUNBOOK.md](docs/RUNBOOK.md)** — day-2 operations: backup/restore,
  certificate renewal, key rotation, incident procedures, monitoring, common
  failures, release rollback.
- **[docs/SECURITY.md](docs/SECURITY.md)** — security controls, cryptography, data
  protection, logging/audit, vulnerability management and known advisories.
- **[docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)** — assets, actors, trust
  boundaries, STRIDE analysis and residual risks.
- **User guides** — [citizen](docs/USER_GUIDE_CITIZEN.md),
  [staff](docs/USER_GUIDE_STAFF.md), [admin](docs/USER_GUIDE_ADMIN.md), each in
  Nepali and English.
- **Monitoring** — `GET /api/v1/metrics` (Prometheus text format, token-protected)
  exports `sewa_http_requests_total`, `sewa_http_request_duration_seconds_sum/count`,
  `sewa_http_requests_in_progress`, `sewa_app_info`. A starter dashboard is in
  [docs/grafana-dashboard.json](docs/grafana-dashboard.json).

### Capacity and scaling (for ~10,000 simultaneous signed-in users)

"10,000 logged in at once" is mostly 10,000 idle sessions: access tokens are
stateless JWTs, so a signed-in user costs the server almost nothing until they make
a request. Refresh tokens touch the database only on rotation (every 15 minutes per
active user). The real capacity question is requests per second.

Measured baseline on the dev machine (one API process, SQLite, load generator on
the same machine) with `scripts/loadtest.py`:

| Concurrent users | Throughput | Median | p95 | Errors |
| --- | --- | --- | --- | --- |
| 30 | ~16 req/s | 8 ms | 57 ms | 0 |
| 200 | ~100 req/s | 12 ms | 190 ms | 0 |
| 500 | collapse | 30 s timeouts | 30 s+ | 29 × HTTP 500 |

At 10k concurrent sessions a typical municipal activity level is roughly
100–1,000 req/s. The production stack is configured for that:

- **nginx**: edge TLS, static files, `worker_connections 16384` for 10k+ open connections.
- **API**: 4 uvicorn workers per container (`WEB_CONCURRENCY`, default 4) and horizontally
  scalable by adding `api` replicas behind the nginx upstream.
- **PostgreSQL 16**: `max_connections=200`, `shared_buffers=256MB`. Keep the API connection
  budget (`WEB_CONCURRENCY × (DB_POOL_SIZE + DB_MAX_OVERFLOW)`) plus the ARQ worker below
  `max_connections`, or add PgBouncer when multiplying workers.
- **Redis 7 is mandatory in production**: shared rate limits, catalog cache (5 min TTL)
  and the ARQ queue across workers.
- **Background worker**: ARQ process handles reminders, e-mail, scanning and backups.
- **Storage**: uploads and certificates on a local volume (SSD), scanned by ClamAV.

Suggested hardware for 10k concurrent sessions at municipal traffic (≤ 500 req/s):

| Role | Minimum | Comfortable |
| --- | --- | --- |
| API (per 4 workers) | 4 vCPU / 8 GB | 8 vCPU / 16 GB |
| Database + Redis | 4 vCPU / 8 GB SSD | 8 vCPU / 16 GB SSD |
| Single-host compose | 8 vCPU / 16 GB SSD | 16 vCPU / 32 GB SSD |

Before go-live, re-run the load test from a **separate** machine against staging with a
realistic read/write mix and confirm p95 < 300 ms, error rate < 0.1%, database CPU below
70% and stable connection counts. For context, 10k simultaneous users would be ~15% of
Shivraj Municipality's entire population online at the same moment; normal peaks will be
far lower, so this sizing leaves large headroom.

---

## 9. Assumptions

Recorded decisions made where the brief was silent or the environment constrained us:

1. **No real municipal service definitions, certificate templates, logos or
   `samples/` data were provided.** Six example services (birth registration,
   recommendation, residence, relationship, tax clearance, migration) and a default
   certificate template are seeded for the demo municipality and explicitly marked
   **unverified** (`is_verified=false`). They must be reviewed, replaced or verified
   by each municipality before go-live. Unverified services are visible to citizens
   with an “unverified” badge in this implementation; the administrator can tick
   “Verified” after approval.
2. **Build host lacked Docker, PostgreSQL, Redis, nginx, ClamAV and `sudo`.** Docker
   Compose/nginx/PostgreSQL/Redis/ClamAV are the production target and are fully
   configured, but were not executed here. Host tests and the browser smoke check
   used SQLite, the in-process cache/limiter and the EICAR fallback scanner.
   Production-only behaviour must be verified in staging.
3. **SQLite with a temporary test database for tests; SQLite in `storage/sewa.db`
   for local dev.** SQLAlchemy models and Alembic migrations target PostgreSQL 16
   in production (JSONB, `SELECT … FOR UPDATE`, audit triggers). SQLite audit
   triggers are also installed so append-only behaviour is tested locally.
4. **WeasyPrint is the sole PDF engine** (the brief allowed “WeasyPrint/ReportLab”).
   ReportLab is not required. The certificate HTML is rendered by WeasyPrint with
   bundled Noto Sans Devanagari in the frontend assets and in the container image.
5. **Separate frontend origin in dev vs production.** By default the FastAPI app
   serves the SPA from the same origin (`http://localhost:8000`), which keeps
   cookies simple. Production nginx serves static files and proxies `/api/` on the
   same origin. `ALLOWED_ORIGINS`/CORS remains configurable for split deployments.
6. **Refresh token cookie** is `HttpOnly`, `SameSite=Strict`, `Secure` in production,
   scoped to `/api/v1/auth`, and paired with a readable double-submit `sewa_csrf`
   cookie. Login/register do not require a pre-existing CSRF cookie; refresh/logout
   and other cookie-authenticated endpoints do.
7. **CSP trade-off:** `script-src 'self'` everywhere (no inline scripts, no external
   scripts; Chart.js is bundled locally). `style-src 'self' 'unsafe-inline'` in
   production so the admin certificate-template preview can render author CSS inside
   a sandboxed (`sandbox=""`) script-free iframe. The SPA itself uses external CSS;
   inline style attributes remain in some templates but cannot execute script.
8. **Payments:** the fake gateway is enabled by default for local demos. Production
   must set `PAYMENT_GATEWAY=esewa` or `khalti` and real credentials. Counter/cash
   payment (`manual`) is always available and must be confirmed by staff. Payment
   confirmation is idempotent; callback verification signatures are implemented
   for eSewa (HMAC-SHA256) and Khalti (server-side lookup), but live sandbox/live
   gateway calls were not executed here.
9. **Certificates:** a certificate is generated automatically when a request enters
   `APPROVED`/`READY_FOR_COLLECTION` according to the service workflow; PDFs are
   stored and served with an unguessable verification code and QR link. Certificate
   revocation is available to ward officers and municipality admins and immediately
   changes public verification to `revoked`.
10. **Notifications:** in-app notifications are always created; e-mail is sent via
    SMTP when configured and otherwise logged; SMS is not integrated (no SMS
    gateway was specified) — the notification template schema is channel-ready
    (`in_app` only in seeded data).
11. **SLA calculation** skips Saturdays and municipality public holidays entered in
    BS dates; Fridays are working days in Nepal. Due dates are stored and reminders
    run through ARQ every 30 minutes with dedupe per request/reminder type; when
    Redis/ARQ is not configured, tasks execute inline.
12. **Demo credentials and demo seed data** (`SewaDemo#2026`) are for evaluation
    only. Production seeding requires `RUN_SEED=1` as a deliberate action; the
    super-admin must immediately change the seeded passwords or create new
    accounts. `SEED` is not run automatically in production (`RUN_SEED=0`).
13. **Data retention/anonymization:** staff with the right role can anonymize a
    citizen account; personal identifiers are scrubbed, requests remain for audit/
    statistics with scrubbed values, and sessions are revoked. Default retention
    policy is 10 years (`DATA_RETENTION_DAYS=3650`); see privacy page/guide.
14. **Rate limiting** is applied in-process with Redis when available; nginx adds a
    coarse edge limit in production. Login lockout triggers after 5 failures / 15 min
    and per-account login attempts are limited to 10 per minute.
15. **Captcha** is an optional integration hook (`CAPTCHA_ENABLED`, `CAPTCHA_SECRET`)
    and is disabled by default because no provider was specified.
16. **Accessibility:** semantic landmarks, skip link, labelled inputs, focus-visible
    styles, reduced-motion support, live regions for toasts and keyboard-operable
    dialogs/menus were implemented; a formal WCAG 2.1 AA audit with assistive
    technologies was not run.
17. **Test coverage** includes backend unit/integration tests and frontend syntax/
    i18n checks; Playwright E2E tests exist but were skipped on the build host for
    missing OS browser libraries (see §7). Frontend pages were exercised manually in
    a cloud browser without console errors.
18. **No real SMS/IVR or physical queue integration**, no offline document upload
    queue (drafts autosave; offline shell shows an offline page), and no multi-tenant
    custom domain routing — each municipality is selected in the UI and scoped by JWT.

---

## 10. Go-live checklist

**Configuration and secrets**

- [ ] `.env.prod` created from `.env.prod.example`, `chmod 600`, all `CHANGEME`
      values replaced with unique random secrets (≥32 chars where required).
- [ ] `FERNET_KEYS` generated for production and stored in a password manager/
      secrets vault with an offline backup; key-rotation procedure rehearsed.
- [ ] `APP_ENV=production`, `DEBUG=false`, `COOKIE_SECURE=true`,
      `REQUIRE_2FA_FOR_STAFF=true`, strong `METRICS_TOKEN`, real `ALLOWED_ORIGINS`.
- [ ] Real TLS certificate installed under `certs/`; auto-renewal (certbot/systemd
      timer or load balancer) configured and tested; HSTS enabled.
- [ ] DNS points to the server; port 443 reachable; port 8000/5432/6379/3310 not
      exposed publicly.
- [ ] SMTP credentials configured; test e-mail delivered; SPF/DKIM set for the
      sending domain.
- [ ] Payment gateway credentials switched from sandbox/test to production; callback
      URLs registered with eSewa/Khalti; a small live test payment reconciled.
- [ ] ClamAV signature updates and health check verified; `CLAMAV_HOST=clamav`.

**Data and content**

- [ ] Database migrated (`alembic upgrade head`) and readiness check green
      (`/api/v1/ready` shows database `ok`, redis `ok`).
- [ ] Super-admin password changed or a new super-admin created; demo accounts
      disabled/removed or passwords rotated; no `SewaDemo#2026` login works.
- [ ] Every municipality registered with correct branding, logo, colours, ward
      list, chairperson names and signatures.
- [ ] Every service reviewed by the municipality: names (ne/en), descriptions,
      fees, payment flag, SLA days, required documents, form schema fields/options/
      visibility rules, workflow transitions/roles, certificate template preview.
- [ ] Services marked **Verified** only after written municipal approval; unverified
      demo services replaced or removed.
- [ ] Certificate templates previewed with real ward data; signature and QR render
      correctly; PDFs checked in Devanagari on a sample request end to end.
- [ ] Notification templates (ne + en) reviewed with correct placeholders; holidays
      for the current and next BS year imported; SLA due dates spot-checked.

**Security and resilience**

- [ ] Dependency audit reviewed and vulnerable packages upgraded/patched (`pip-audit`
      currently reports advisories for pillow, pypdf, pyjwt, cryptography,
      python-multipart, starlette and weasyprint versions pinned in this build; plan
      and test upgrades before exposing real citizen data — see SECURITY.md).
- [ ] HTTPS-only access verified; security headers (CSP, HSTS, X-Frame-Options,
      nosniff, Referrer-Policy, Permissions-Policy) checked on `/` and `/api`.
- [ ] Rate limits and login lockout verified; backup script scheduled (cron),
      backup files copied off-host, **restore rehearsed** on a staging database.
- [ ] Monitoring/alerting configured for `/health`, `/ready`, 5xx rate, p95 latency,
      disk usage (uploads/backups), certificate expiry, worker/reminder execution.
- [ ] Log aggregation enabled with no sensitive values in logs; audit log export
      tested; retention/anonymization policy approved by the municipality.
- [ ] `docker compose --env-file .env.prod -f docker-compose.prod.yml config` and a
      full staging deployment executed, including a Playwright/regression run
      (`make e2e`, backend test-suite) against staging.

**Operations and people**

- [ ] Staff trained with the Nepali/English guides; 2FA enrolment completed for all
      staff; role and ward assignments verified (segregation of clerk vs officer).
- [ ] Support escalation contacts and incident runbook reviewed; data-protection /
      privacy notice approved; accessibility and language review by the municipality.
- [ ] Maintenance window, rollback steps and post-launch monitoring owner agreed.

---

## 11. Not built yet / next steps

- **Dependency upgrades to clear `pip-audit` findings.** The pinned versions in
  `requirements.txt` come from the verified build environment (2024/2025 releases)
  and the 2026 advisory database lists 164 advisories across `pillow 11.1.0`,
  `pypdf 5.1.0`, `pyjwt 2.10.1`, `cryptography 44.0.0`, `python-multipart 0.0.20`,
  `starlette 0.41.3` and `weasyprint 63.1`. FastAPI 0.115 requires Starlette
  <0.42, so upgrading Starlette requires upgrading FastAPI/Pydantic together and
  re-running the full test-suite and E2E. Track this as the first hardening task
  before real citizen data is processed. See [docs/SECURITY.md](docs/SECURITY.md).
- **Staging verification of Docker/PostgreSQL/Redis/ClamAV/nginx**, including
  `EXPLAIN` on hot queries, row-locking contention, audit triggers under PostgreSQL,
  real ClamAV scans, Redis rate limiting and nginx config validation (`nginx -t`).
- **Playwright E2E execution on a host with Chromium OS libraries**, and expansion
  of the suite to cover the full citizen → clerk → officer → certificate → verify
  journey, payment redirect, 2FA, admin form-builder and template-editor flows.
- **Live payment gateway certification** (eSewa/Khalti sandbox → production) and
  automated reconciliation (status API polling / webhook verification at volume).
- **SMS/IVR notifications** — the notification model has a channel field, but no
  SMS gateway was specified or integrated; add a Nepali SMS provider if required.
- **CAPTCHA provider integration** (hook exists; disabled by default).
- **Formal accessibility audit** (WCAG 2.1 AA) with screen readers and users with
  disabilities; localization review by a Nepali-language editor.
- **Scheduled database maintenance** (autovacuum tuning, index review from real
  query plans) and object storage offload for documents/certificates as volume grows.
- **Super-admin break-glass tooling** for password resets/2FA resets of municipality
  admins (currently the municipality admin can reset own password; super-admin can
  deactivate/reactivate admins, not reset their password/2FA).
- **Front-end performance budget** and Lighthouse CI; current assets are small and
  Chart.js/fonts are local, but no Lighthouse run was performed on this host.
- **Real SMS/e-mail delivery tests** with production SMTP and government templates;
  e-mail currently uses plain-text messages.

---

## 12. License

Released for municipal use under the MIT License — see [LICENSE](LICENSE).
