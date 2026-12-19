# Deployment Guide (Production)

Target: a single Linux VM (2 vCPU / 4 GB RAM minimum; 4 vCPU / 8 GB recommended
with ClamAV and WeasyPrint) running Docker Engine and the Compose plugin, with a
domain such as `sewa.example.gov.np` and valid TLS certificates.

> **Status note:** the build environment had no Docker daemon or PostgreSQL/
> Redis/ClamAV/nginx binaries, so this procedure is written for operators and CI
> but was not executed end-to-end during the build. Validate every step in staging
> and run `docker compose --env-file .env.prod -f docker-compose.prod.yml config`
> before bringing up production.

## 1. Server preparation

1. Ubuntu 24.04 LTS (or equivalent) with a non-root sudo user.
2. Install Docker Engine + Compose plugin (`docker --version`, `docker compose version`).
3. Firewall (ufw/cloud security group): allow 22 (restricted IPs), 80, 443 only.
   Do **not** publish 5432, 6379, 3310 or 8000 publicly; the production compose
   file only publishes nginx ports.
4. Timezone: containers set `TZ=Asia/Kathmandu`; host time should be UTC with NTP.
5. Disk: 20 GB+; uploads/certificates/backups grow over time. Monitor `df -h`.
6. Create a dedicated directory owned by the deploy user:
   ```bash
   sudo mkdir -p /opt/sewa-tracker && sudo chown "$USER":"$USER" /opt/sewa-tracker
   ```

## 2. Configure secrets

```bash
cd /opt/sewa-tracker
cp -r /path/to/sewa-tracker/. .          # or unzip the delivery archive here
cp .env.prod.example .env.prod
chmod 600 .env.prod
```

Edit `.env.prod` and replace **every** `CHANGEME`:

| Variable | How to generate / notes |
| --- | --- |
| `SECRET_KEY`, `JWT_SECRET`, `TRACKING_SECRET`, `METRICS_TOKEN`, `FAKE_GATEWAY_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` (unique value each) |
| `FERNET_KEYS` | `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` — store in a vault with a backup copy. Never change it without the rotation procedure. |
| `POSTGRES_PASSWORD` and the password inside `DATABASE_URL` | Must match. Use URL-safe characters or percent-encode special characters in `DATABASE_URL`. |
| `PUBLIC_URL`, `FRONTEND_URL`, `ALLOWED_ORIGINS` | `https://sewa.example.gov.np` |
| `SMTP_*`, `EMAIL_FROM` | Government/ISP SMTP relay. Configure SPF/DKIM for the domain. |
| `ESEWA_*`, `KHALTI_*`, `PAYMENT_GATEWAY` | Production merchant credentials; eSewa callback URLs typically `https://sewa.example.gov.np/api/v1/payments/{payment_id}/callback`. |
| `COOKIE_SECURE=true`, `REQUIRE_2FA_FOR_STAFF=true`, `DEBUG=false`, `APP_ENV=production` | Mandatory — the API refuses to start otherwise. |

`DATABASE_URL` inside Compose must use host `db`:
`postgresql+psycopg://sewa:<password>@db:5432/sewa`, and `REDIS_URL=redis://redis:6379/0`.

## 3. TLS certificates

Place the certificate and key at:

```
certs/fullchain.pem
certs/privkey.pem
```

Options: a government/CA-issued certificate, or Let's Encrypt via DNS challenge.
The nginx config expects these exact paths. A renewal hook must copy renewed files
here and run `docker compose --env-file .env.prod -f docker-compose.prod.yml exec nginx nginx -s reload`.

The nginx config includes an HTTP server on port 80 that answers
`/.well-known/acme-challenge/` from `/usr/share/nginx/html` and redirects
everything else to HTTPS, plus `/healthz` for container health checks.

## 4. Bring up the stack

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml config >/dev/null   # syntax validation
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
```

Services: `db` (postgres:16-alpine), `redis` (redis:7-alpine), `clamav`
(clamav/clamav:1.4), `api` (built image, runs `alembic upgrade head` via
entrypoint), `worker` (`arq app.workers.tasks.WorkerSettings`), `nginx`.

First start takes a few minutes: image build, pip install, ClamAV freshclam
signature download (up to ~2–5 min). `api` waits for healthy `db`, `redis` and
`clamav`.

### First-run bootstrap (demo or initial tenant)

The production compose defaults `RUN_SEED=0`, so no demo data is created. Choose one:

- **Initial real deployment (recommended):** run the seed once to create schema
  data and a bootstrap super-admin, then immediately change/disable demo accounts
  and create the real municipality and admin through the super-admin UI:
  ```bash
  docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -e RUN_SEED=1 api python -m app.seed
  ```
  Then sign in as `superadmin@sewa.gov.np` with `SewaDemo#2026`, change the
  password immediately (Profile → Security), create the municipality through
  **Super admin → Municipalities** (this also seeds default notification
  templates), create the municipality admin, and deactivate/change all demo
  accounts (`admin@shivrajmun.gov.np`, `clerk@…`, `officer@…`, `citizen@…`).
- **Demo/staging:** set `RUN_SEED=1` in `.env.prod` for the first start only,
  then return it to `0` before the next restart.

Without seeding there is no way to log in: the super-admin is created by the seed.
For a fully custom bootstrap, call the seed in a one-off container as above and
delete the demo tenant afterwards (deactivate via super-admin).

## 5. Verify the deployment

```bash
curl -fsS https://sewa.example.gov.np/healthz
curl -fsS https://sewa.example.gov.np/api/v1/health
curl -fsS https://sewa.example.gov.np/api/v1/ready
curl -fsS -H "X-Metrics-Token: $METRICS_TOKEN" https://sewa.example.gov.np/api/v1/metrics | head
curl -sI https://sewa.example.gov.np/ | grep -Ei "content-security|strict-transport|x-frame|referrer"
```

Expected: `/api/v1/health` → `{"status":"ok",...}`; `/api/v1/ready` → database `ok`,
redis `ok`; `/api/v1/metrics` without token → 403; headers present; HTTP redirects
to HTTPS; login as citizen/admin works; `/docs` returns 404 in production.

Smoke test: log in as super-admin, open municipality branding, preview a
certificate template, create a test citizen request (fake/manual payment), move it
through clerk → officer → certificate, download the PDF, verify via `/verify/{code}`
and revoke it. For non-production staging, run `make e2e` and the backend tests.

## 6. Reverse proxy and static files

`nginx/nginx.conf` mounts the repository `frontend/` read-only at
`/usr/share/nginx/html` and proxies `/api/` to `api:8000` over the internal
Compose network. It sets HSTS, CSP, X-Frame-Options, nosniff, Referrer-Policy,
Permissions-Policy, COOP/CORP, gzip, cache headers for `/assets` (30 days), and
edge rate limits (30 r/s general, 5 r/s auth endpoints per IP).

The API also sends security headers; nginx hides duplicates on proxied responses.
If you terminate TLS at a cloud load balancer instead, keep this nginx or port the
same rules to the LB and set `ALLOWED_ORIGINS`/`PUBLIC_URL` accordingly.

## 7. Updates and rollback

```bash
cd /opt/sewa-tracker
# take a backup first (see RUNBOOK)
scripts/backup.sh
# update code (git pull / unzip new release) keeping .env.prod, certs/ and storage/
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.prod -f docker-compose.prod.yml logs -f api worker
```

Migrations run in the API entrypoint before uvicorn starts. Keep the previous
image tag (`SEWA_IMAGE_TAG`) or extract the previous release directory to roll
back: `docker compose … down`, restore the previous code and backup if a migration
is not backward compatible, then `up -d`.

## 8. Scaling notes

- **API:** stateless (sessions are in Postgres; rate limits/cache in Redis). Scale
  horizontally behind nginx; keep one worker process per container (sync SQLAlchemy
  + uvicorn) and add replicas. `proxy-headers` is enabled in the Dockerfile CMD.
- **Worker:** run exactly one ARQ worker (or rely on ARQ's job locking; reminders
  are deduped in the database). It schedules SLA reminders every 30 min.
- **Database:** managed PostgreSQL 16 is preferable for production. Tune
  `DB_POOL_SIZE`/`DB_MAX_OVERFLOW` per replica.
- **Storage:** `/app/storage` is a named volume. Back it up or move to shared
  storage only if you run API replicas on multiple hosts (the current compose is
  single-host; for multi-host, mount a shared NFS/object gateway at `/app/storage`).
- **Backups:** schedule `scripts/backup.sh` from host cron/systemd and copy
  `storage/backups/` off-host (see RUNBOOK).

## 9. Environment-specific notes

- **eSewa/Khalti:** register production callback URLs with the provider and test
  a ₹1/रु. 1 live payment before enabling for citizens. If gateway credentials are
  missing, set `PAYMENT_GATEWAY=manual`-compatible experience by leaving `fake`
  out of production? The available methods come from configured gateways; only
  enable real gateways in production and keep `manual` for counter payments.
- **SMS:** not integrated; in-app + e-mail only. Do not promise SMS to citizens
  until an SMS gateway is added.
- **Uploads:** 10 MiB per file, max 10 files/request (`MAX_UPLOAD_BYTES`,
  `MAX_FILES_PER_REQUEST`), and nginx `client_max_body_size 12m`. Keep them aligned.
