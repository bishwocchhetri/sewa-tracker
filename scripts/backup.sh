#!/usr/bin/env bash
# Sewa Tracker backup: PostgreSQL custom-format dump + uploaded files/branding archive.
# Works against the production compose stack (default) or a local DATABASE_URL + STORAGE_DIR.
#
# Usage: scripts/backup.sh
# Cron example (daily 02:15 Nepal time):
#   15 2 * * * cd /opt/sewa-tracker && scripts/backup.sh >> /var/log/sewa-backup.log 2>&1
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.prod}"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/storage/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET="$BACKUP_DIR/$STAMP"
mkdir -p "$TARGET"

echo "[backup] target: $TARGET"

use_compose=0
if command -v docker >/dev/null 2>&1 && [ -f "$ENV_FILE" ] && docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps db >/dev/null 2>&1; then
  if docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps --status running --services 2>/dev/null | grep -qx db; then
    use_compose=1
  fi
fi

if [ "$use_compose" = "1" ]; then
  echo "[backup] dumping PostgreSQL via docker compose service 'db'..."
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner' > "$TARGET/database.dump"
else
  if ! command -v pg_dump >/dev/null 2>&1; then
    echo "[backup] ERROR: neither a running compose db service nor pg_dump is available." >&2
    exit 1
  fi
  if [ -z "${DATABASE_URL:-}" ] && [ -f "$ENV_FILE" ]; then
    # Read only the DATABASE_URL line without executing the whole env file.
    DATABASE_URL="$(grep -E '^DATABASE_URL=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '"' || true)"
  fi
  if [ -z "${DATABASE_URL:-}" ]; then
    echo "[backup] ERROR: DATABASE_URL is not set and $ENV_FILE was not found." >&2
    exit 1
  fi
  echo "[backup] dumping PostgreSQL via pg_dump..."
  pg_dump --dbname="${DATABASE_URL/postgresql+psycopg/postgresql}" --format=custom --no-owner -f "$TARGET/database.dump"
fi

echo "[backup] archiving storage files..."
STORAGE_ROOT="${STORAGE_DIR:-$ROOT/storage}"
case "$STORAGE_ROOT" in /*) ;; *) STORAGE_ROOT="$ROOT/$STORAGE_ROOT" ;; esac
items=()
for d in uploads certificates branding; do
  [ -d "$STORAGE_ROOT/$d" ] && items+=("$d")
done
if [ "${#items[@]}" -gt 0 ]; then
  tar -czf "$TARGET/storage.tar.gz" -C "$STORAGE_ROOT" "${items[@]}"
else
  tar -czf "$TARGET/storage.tar.gz" -T /dev/null
fi

( cd "$TARGET" && sha256sum database.dump storage.tar.gz > SHA256SUMS )
echo "[backup] checksums:"
cat "$TARGET/SHA256SUMS"

echo "[backup] pruning backups older than ${RETENTION_DAYS} days..."
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime "+$RETENTION_DAYS" -print -exec rm -rf {} + || true

echo "[backup] done: $TARGET"
