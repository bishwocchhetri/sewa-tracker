# Operations Runbook

Day-2 procedures for Sewa Tracker. Commands assume the repository is at
`/opt/sewa-tracker` and production compose uses `.env.prod`:

```bash
alias dc='docker compose --env-file .env.prod -f docker-compose.prod.yml'
```

## 1. Service map and health

| Service | Role | Health / logs |
| --- | --- | --- |
| `nginx` | TLS, static SPA, `/api` proxy | `curl -fsS https://host/healthz`; `dc logs nginx` |
| `api` | FastAPI (also runs migrations on start) | `curl -fsS https://host/api/v1/health`, `/api/v1/ready`; `dc logs -f api` |
| `worker` | ARQ: SLA reminders, e-mail, scan, backup marker | `dc logs -f worker`; look for `sla_reminders` runs every 30 min |
| `db` | PostgreSQL 16 | `dc exec db pg_isready -U sewa -d sewa`; `dc logs db` |
| `redis` | Cache, rate limits, ARQ queue | `dc exec redis redis-cli ping` |
| `clamav` | Upload scanning | `dc exec clamav clamdcheck.sh` (or `nc -z` health check); `dc logs clamav` |

Readiness: `GET /api/v1/ready` returns `{"status":"ready","database":"ok","redis":"ok"}`
or HTTP 503. Metrics: `GET /api/v1/metrics` with header `X-Metrics-Token`.

## 2. Backup and restore

**Backup** (database custom-format dump + uploads/certificates/branding archive +
SHA256SUMS under `storage/backups/<UTC timestamp>/`, retention 30 days by default):

```bash
scripts/backup.sh            # or: make backup
```

Schedule daily at ~02:15 Nepal time from host cron:

```cron
15 2 * * * cd /opt/sewa-tracker && scripts/backup.sh >> /var/log/sewa-backup.log 2>&1
```

Copy backups off-host after each run (rsync/rclone to a separate server or object
storage with encryption). A backup on the same disk is not a backup.

**Restore** (DESTRUCTIVE — replaces the database and storage files):

```bash
scripts/restore.sh storage/backups/20261218T201500Z          # asks for confirmation
scripts/restore.sh storage/backups/20261218T201500Z --yes    # non-interactive
```

The script verifies checksums, stops `nginx`/`api`/`worker`, runs
`pg_restore --clean --if-exists --single-transaction`, extracts storage into the
volume, restarts services. Then check `/api/v1/ready`, log in, open a recent
request and certificate, and verify `/verify/{code}`.

**Rehearse restore monthly** on a staging copy: restore a backup, run the smoke
test, and record the result. Backup/restore scripts were not executed against
PostgreSQL on the build host (no `pg_dump`/`pg_restore`/Docker); the restore
procedure must be proven in staging before go-live.

## 3. Releases, migrations, rollback

1. `scripts/backup.sh` and confirm the backup directory exists with checksums.
2. Deploy new code/images: `dc up -d --build` (entrypoint runs `alembic upgrade head`).
3. Watch `dc logs -f api worker` until startup completes; check `/api/v1/ready`.
4. Run the smoke test (login, create draft, staff queue, reports).

**Rollback:** redeploy the previous release directory/image tag. If the failed
release applied a destructive migration, restore the pre-release backup with
`scripts/restore.sh` before starting the old code. Never edit an applied migration.

**Migration check manually:**
```bash
dc exec api alembic current
dc exec api alembic history | head
```

## 4. TLS certificate renewal

Certificates live in `./certs/fullchain.pem` and `./certs/privkey.pem`.
After renewing (certbot/systemd or CA process):

```bash
dc exec nginx nginx -t
dc exec nginx nginx -s reload
echo | openssl s_client -connect sewa.example.gov.np:443 -servername sewa.example.gov.np 2>/dev/null | openssl x509 -noout -dates
```

Alert on expiry < 21 days. HSTS is set for two years with preload; only use preload
after the domain is permanently HTTPS.

## 5. Encryption key rotation

Sensitive fields (`users.phone`, `users.totp_secret_encrypted`, sensitive values
inside `requests.form_data`) are encrypted with the first key in `FERNET_KEYS`.

1. Generate a new Fernet key; keep the old key.
2. Set `FERNET_KEYS="NEW,OLD"` in `.env.prod` and restart `api`/`worker`.
   New writes use NEW; old rows still decrypt with OLD.
3. Dry run then execute re-encryption inside the API container:
   ```bash
   dc exec api python /app/scripts/rotate_keys.py --dry-run
   dc exec api python /app/scripts/rotate_keys.py --yes
   ```
   (`/app/scripts` is copied into the image by the Dockerfile. Alternatively run
   `backend/.venv/bin/python scripts/rotate_keys.py --yes` from the repository with
   the same `FERNET_KEYS` and a reachable `DATABASE_URL`.)
4. Verify login (phone shown correctly in Profile), a staff sensitive-value
   reveal, and certificate generation.
5. Remove OLD from `FERNET_KEYS`, restart `api`/`worker`, and verify again.
6. Back up the new key in the vault. Optionally re-run step 3 to confirm zero rows
   change (idempotent).

If the primary key is lost, encrypted values cannot be recovered; restore from
backup or have citizens re-enter data. Never commit keys.

## 6. Payment operations

- **eSewa/Khalti callback not received:** ask the citizen to wait a few minutes,
  then check `dc logs api | grep callback`. Callbacks verify signatures/status
  server-side; failed verification leaves the payment failed/pending and the
  request in `PAYMENT_PENDING`. Staff can confirm a **manual** (counter) payment
  only; for a stuck online payment, verify the transaction in the gateway merchant
  dashboard before taking action. Do not edit payment rows directly without an
  incident note.
- **Gateway outage:** disable online methods only by changing configuration?
  Currently available gateways derive from `PAYMENT_GATEWAY` and seeded methods;
  citizens can choose counter payment (`manual`) when offered by the service/ward.
  Communicate the outage; staff confirm counter payments once received.
- **Refund/duplicate payment:** duplicate callbacks are idempotent (one completed
  payment per request). Suspected duplicate charges must be reconciled with the
  gateway merchant portal; refunds are handled by the municipality finance process
  (no automated refund endpoint).
- **Reconciliation:** reports → fees collected; compare with gateway settlement
  reports using `payments.transaction_id`/gateway reference.

## 7. Worker and reminders

- SLA reminders run every 30 minutes and create in-app/e-mail notifications for
  requests due within 24 hours and overdue, with dedupe per request/reminder type.
  Check `dc logs worker | grep reminder`. If the worker is down, reminders pause;
  requests and payments continue. Restart: `dc restart worker`.
- If Redis is unavailable, the API falls back to inline task execution/cache
  fallback and `/api/v1/ready` reports `redis: unavailable` (503). Restore Redis:
  `dc restart redis`, confirm `redis-cli ping` and readiness.
- E-mail: when SMTP is unreachable the send is logged/skipped; in-app notifications
  remain. Check worker logs for SMTP errors and verify relay credentials/SPF.

## 8. Upload scanning and storage

- Files are validated by extension + magic bytes, size and count, images re-encoded,
  then scanned by ClamAV. If ClamAV is down, scanning fails closed for the file
  flow (`scan_status` not `clean`); check `dc ps clamav` and `dc logs clamav`.
  Restarting ClamAV may take minutes to reload signatures; freshclam updates run
  inside the image.
- If the storage volume fills, uploads and certificate generation fail. Free space
  by pruning old backups on disk (after off-host copy) and check `df -h`; never
  delete `uploads` or `certificates` to free space without an approved retention
  decision and backup.

## 9. Database maintenance and incidents

- **Connections exhausted:** check `pg_stat_activity`; restart API only after
  confirming no long-running migration/transaction. Pool defaults 10+20 per API
  process; lower per-replica in multi-replica setups.
- **Slow reports:** reports aggregate over requests/payments; use the date or
  fiscal-year filter. During high load, schedule large exports off-peak.
- **Disk/latency alert:** check PostgreSQL logs, container stats
  (`docker stats --no-stream`), and recent deploys.
- **Suspected compromise:** see SECURITY.md §Incident response. In short: isolate
  the host/firewall, capture logs, rotate `SECRET_KEY`, `JWT_SECRET`, DB passwords
  and `FERNET_KEYS` (re-encrypt), revoke sessions by rotating JWT secret and
  deactivating affected users, restore from a verified backup if data is corrupted,
  and preserve audit logs for investigation.
- **Accidental data change:** restore into a staging database, extract the affected
  rows, and apply a reviewed transaction; avoid ad-hoc edits to `audit_logs`
  (append-only triggers block UPDATE/DELETE by design).

## 10. Monitoring and alerts (minimum)

Scrape `/api/v1/metrics` with `X-Metrics-Token` (Prometheus) and probe `/health`
and `/ready` externally. Suggested alerts:

- `/ready` non-200 for 2 minutes; any 5xx rate > 2% for 5 minutes.
- p95 latency > 1.5 s for 10 minutes.
- Disk > 80%; backup directory missing for > 26 hours; certificate expiry < 21 days.
- Worker logs show no reminder run for > 90 minutes.
- PostgreSQL connections > 80% of `max_connections`; Redis down.

A starter Grafana dashboard is included at `docs/grafana-dashboard.json`.

## 11. Log locations and retention

- Container logs: `docker compose … logs` (json-file driver, rotated at 10 MB × 5).
- API logs are JSON on stdout with request id, method, path, status, duration, IP;
  search by `request_id` that is also returned in the `X-Request-ID` response header.
- Backup logs: wherever cron redirects them (`/var/log/sewa-backup.log` suggested).
- Audit log is in PostgreSQL (`audit_logs`, append-only, admin UI + CSV export).
  Define a retention/archival policy with the municipality; legal hold may require
  keeping audit logs longer than request data.

## 12. Routine maintenance calendar

| Frequency | Task |
| --- | --- |
| Daily | Check backups + off-host copy; check `/ready`, disk, 5xx alerts |
| Weekly | Review failed logins/lockouts and unusual admin actions in audit log; check ClamAV updates; review disk growth |
| Monthly | Rehearse restore in staging; `pip-audit` and OS package updates; review stale `PAYMENT_PENDING`/overdue requests |
| Quarterly | Review staff accounts/roles/wards, rotate metrics token/DB passwords as policy requires, re-test incident contacts and rollback |
| Yearly | Review certificate templates and legal wording with the municipality; BS holiday calendar import for next year; access/retention review |
