# Docker helpers for Windows (no `make` needed).
# Usage examples:
#   .\scripts\docker.ps1 dev-up      # development stack (Postgres, Redis, ClamAV, API, worker)
#   .\scripts\docker.ps1 prod-up     # production stack (nginx TLS + all services)
#   .\scripts\docker.ps1 logs
#   .\scripts\docker.ps1 down
# Requires Docker Desktop with the Linux engine running (on Windows 11 Home: WSL2).
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('dev-up', 'dev-down', 'prod-up', 'prod-down', 'logs', 'seed', 'status', 'psql')]
  [string]$Action
)

$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

switch ($Action) {
  'dev-up'    { docker compose up --build -d }
  'dev-down'  { docker compose down }
  'prod-up'   { docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build }
  'prod-down' { docker compose --env-file .env.prod -f docker-compose.prod.yml down }
  'logs'      { docker compose logs -f --tail=100 }
  'seed'      { docker compose exec api python -m app.seed }
  'status'    { docker compose ps }
  'psql'      { docker compose exec db psql -U sewa -d sewa }
}
