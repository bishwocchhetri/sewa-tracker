#!/bin/sh
# Container entrypoint: run migrations before the API process, optionally seed demo data.
set -eu

# Run migrations/seeding only when explicitly enabled (compose sets these; Render sets them too).
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  echo "[entrypoint] Running database migrations..."
  alembic upgrade head
fi
if [ "${RUN_SEED:-0}" = "1" ]; then
  echo "[entrypoint] Seeding initial data (RUN_SEED=1)..."
  python -m app.seed
fi

exec "$@"
