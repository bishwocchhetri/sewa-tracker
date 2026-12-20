# Public hosting guide (VPS / government cloud)

How to take the locally hosted Sewa Tracker and make it reachable by citizens at
`https://sewa.shivrajmun.gov.np`. Everything below is the same stack you already run
on this laptop with Docker.

## 0. What you need

- A Linux server (VPS or the NITC government cloud): Ubuntu 24.04 LTS,
  **4 vCPU / 8 GB RAM / 80 GB SSD** minimum, a public IPv4 address.
- Control of the `shivrajmun.gov.np` DNS zone (the municipality's `.gov.np` domain
  administrator must add the record).
- Real credentials: Sparrow SMS token, SMTP account, eSewa/Khalti merchant keys.

## 1. Prepare the server

```bash
# on the server, as a sudo user
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER   # log out and back in afterwards
sudo ufw allow 22 && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
```

## 2. Point the domain at the server

In the DNS zone for `shivrajmun.gov.np` add:

```
sewa.shivrajmun.gov.np.  A  <server public IP>
```

Wait until `ping sewa.shivrajmun.gov.np` resolves to the server.

## 3. Get the code and the TLS certificate

```bash
git clone https://github.com/bishwocchhetri/sewa-tracker.git /opt/sewa-tracker
cd /opt/sewa-tracker

# One-time Let's Encrypt certificate (nginx must not hold port 80 yet)
sudo apt install -y certbot
sudo certbot certonly --standalone -d sewa.shivrajmun.gov.np
sudo mkdir -p certs
sudo cp /etc/letsencrypt/live/sewa.shivrajmun.gov.np/fullchain.pem certs/
sudo cp /etc/letsencrypt/live/sewa.shivrajmun.gov.np/privkey.pem certs/
sudo chown -R $USER certs && chmod 600 certs/privkey.pem
```

Renewal: `certbot renew` (cron/systemd timer) then copy the files again and
`docker compose ... restart nginx`.

## 4. Configure production secrets

```bash
cp .env.prod.example .env.prod && chmod 600 .env.prod
```

Edit `.env.prod` and fill every `CHANGEME`:

- `PUBLIC_URL`, `FRONTEND_URL`, `ALLOWED_ORIGINS` → `https://sewa.shivrajmun.gov.np`
- `SECRET_KEY`, `JWT_SECRET`, `TRACKING_SECRET`, `METRICS_TOKEN` → `python -c "import secrets; print(secrets.token_urlsafe(48))"`
- `FERNET_KEYS` → `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `POSTGRES_PASSWORD` (and the same password inside `DATABASE_URL`)
- `SPARROW_SMS_TOKEN`, `SPARROW_SMS_IDENTITY`, SMTP and eSewa/Khalti values
- `ADMIN_PASSWORD` / `SUPERADMIN_PASSWORD` for the first seed only

## 5. First start (seed once)

```bash
RUN_SEED=1 docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

The entrypoint migrates the database and creates the initial admin accounts.
Then **turn seeding off** and remove the passwords from `.env.prod`:

```bash
sed -i 's/^RUN_SEED=.*/RUN_SEED=0/' .env.prod
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d
```

Log in at `https://sewa.shivrajmun.gov.np` with `ADMIN_EMAIL` and change the password.

## 6. Backups (do this on day one)

```bash
# daily at 02:15, keep 30 days
( crontab -l 2>/dev/null; echo "15 2 * * * cd /opt/sewa-tracker && BACKUP_DIR=/opt/sewa-tracker/storage/backups scripts/backup.sh >> /var/log/sewa-backup.log 2>&1" ) | crontab -
```

Restore (see `scripts/restore.sh`) should be rehearsed once on a scratch database.

## 7. Updates

```bash
cd /opt/sewa-tracker && git pull
# bump VERSION in frontend/sw.js when frontend files changed
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

## 8. Monitoring

- `https://sewa.shivrajmun.gov.np/api/v1/metrics` with header `X-Metrics-Token`
- Import `docs/grafana-dashboard.json` into Grafana
- `docker compose --env-file .env.prod -f docker-compose.prod.yml ps` for container health

## Notes for the .gov.np domain

`.gov.np` names are managed through the Government of Nepal (NITC). The
municipality submits a request with a letter from the CDO/office; hosting in the
NITC cloud is often required or preferred. If that process takes time, you can run
on a VPS first with a temporary domain and move later - only DNS and the TLS
certificate change.

## Alternative: Render (personal / demo deployments)

Render can host the whole app: `render.yaml` in the repository root defines a
Docker web service (API + frontend) and a PostgreSQL database. Push the repo,
then in Render: **New + → Blueprint → select the repository**. Fill the values
Render asks for (`FERNET_KEYS`, `ADMIN_PASSWORD`), deploy, and afterwards set
`RUN_SEED=0` and update the `*.onrender.com` URLs to your real address.

- Free instances sleep when idle (slow first visit afterwards) and the filesystem
  is ephemeral - uploads/certificates vanish on redeploy unless you attach a disk.
- Vercel is **not** suitable for the backend (serverless, no persistent disk, no
  worker/queue); it could only serve the static frontend, which would require
  pointing the SPA at a separate API URL and configuring CORS.

### Split deployment: frontend on Vercel + backend on Render (both free)

`frontend/vercel.json` contains the wiring: Vercel proxies `/api/*` to the Render
service, so the browser only ever talks to one origin and the `SameSite=Strict`
refresh cookie keeps working (direct cross-site API calls would break it).

1. **Backend on Render** first: deploy the blueprint as above and copy its URL
   (e.g. `https://sewa-tracker.onrender.com`).
2. Edit `frontend/vercel.json` and replace the `destination` host with your Render
   URL if the name differs. Commit and push.
3. **Frontend on Vercel**: `vercel login` (or the dashboard) -> *Add New Project* ->
   import the repository -> set **Root Directory** to `frontend` -> Framework
   preset *Other* -> Deploy.
4. In Render, update `FRONTEND_URL` and `ALLOWED_ORIGINS` to the Vercel domain.
5. Open the Vercel URL. The API proxy handles logins, uploads and downloads.

Caveats: the free Render instance sleeps, so the first request after idle can take
~1 minute; Vercel's proxy caps request bodies (large document uploads may need a
lower `MAX_UPLOAD_BYTES`); Render's disk is ephemeral unless you attach one.


