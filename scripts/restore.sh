#!/usr/bin/env bash
# Sewa Tracker restore: restore a backup directory produced by scripts/backup.sh.
# DESTRUCTIVE: stops the API/worker, replaces the database contents and storage files.
#
# Usage:
#   scripts/restore.sh storage/backups/20261218T201500Z          # asks for confirmation
#   scripts/restore.sh storage/backups/20261218T201500Z --yes    # non-interactive
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.prod}"

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup-directory> [--yes]" >&2
  exit 2
fi
BACKUP_DIR="$1"
ASSUME_YES="${2:-}"
case "$BACKUP_DIR" in /*) BACKUP_ABS="$BACKUP_DIR" ;; *) BACKUP_ABS="$ROOT/$BACKUP_DIR" ;; esac
[ -d "$BACKUP_DIR" ] || { echo "[restore] ERROR: backup directory not found: $BACKUP_DIR" >&2; exit 1; }
[ -f "$BACKUP_DIR/database.dump" ] || { echo "[restore] ERROR: database.dump missing." >&2; exit 1; }

echo "[restore] verifying checksums..."
if [ -f "$BACKUP_DIR/SHA256SUMS" ]; then
  ( cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS )
else
  echo "[restore] WARNING: SHA256SUMS missing; skipping checksum verification."
fi

if [ "$ASSUME_YES" != "--yes" ]; then
  echo
  echo "This will REPLACE the current database and storage (uploads, certificates, branding)"
  echo "with the backup in $BACKUP_DIR."
  read -r -p "Type 'restore' to continue: " answer
  [ "$answer" = "restore" ] || { echo "[restore] aborted."; exit 1; }
fi

use_compose=0
if command -v docker >/dev/null 2>&1 && [ -f "$ENV_FILE" ] && docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps db >/dev/null 2>&1; then
  use_compose=1
fi

if [ "$use_compose" = "1" ]; then
  echo "[restore] stopping api, worker and nginx..."
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" stop nginx api worker || true
  echo "[restore] restoring PostgreSQL..."
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --single-transaction' < "$BACKUP_DIR/database.dump"
  echo "[restore] restoring storage files..."
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" run --rm --no-deps -T -v "$BACKUP_ABS:/restore:ro" api \
    sh -c 'mkdir -p /app/storage && tar -xzf /restore/storage.tar.gz -C /app/storage'
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" start api worker nginx
else
  if ! command -v pg_restore >/dev/null 2>&1; then
    echo "[restore] ERROR: pg_restore is not available and compose is not running." >&2
    exit 1
  fi
  if [ -z "${DATABASE_URL:-}" ] && [ -f "$ENV_FILE" ]; then
    DATABASE_URL="$(grep -E '^DATABASE_URL=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '"' || true)"
  fi
  [ -n "${DATABASE_URL:-}" ] || { echo "[restore] ERROR: DATABASE_URL is not set." >&2; exit 1; }
  echo "[restore] restoring PostgreSQL via pg_restore..."
  pg_restore --dbname="${DATABASE_URL/postgresql+psycopg/postgresql}" --clean --if-exists --no-owner --single-transaction "$BACKUP_DIR/database.dump"
  STORAGE_ROOT="${STORAGE_DIR:-$ROOT/storage}"
  case "$STORAGE_ROOT" in /*) ;; *) STORAGE_ROOT="$ROOT/$STORAGE_ROOT" ;; esac
  echo "[restore] restoring storage files into $STORAGE_ROOT..."
  mkdir -p "$STORAGE_ROOT"
  tar -xzf "$BACKUP_DIR/storage.tar.gz" -C "$STORAGE_ROOT"
fi

echo "[restore] done. Check /api/v1/ready and smoke-test the portal before reopening traffic."
