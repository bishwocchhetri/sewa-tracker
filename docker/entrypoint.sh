#!/bin/sh
# Container entrypoint: run migrations before the API process, optionally seed demo data.
set -eu

if [ "${1:-}" = "uvicorn" ] || [ "${1:-}" = "gunicorn" ]; then
  if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    echo "[entrypoint] Running database migrations..."
    alembic upgrade head
  fi
  if [ "${RUN_SEED:-0}" = "1" ]; then
    echo "[entrypoint] Seeding demo data (RUN_SEED=1)..."
    python -m app.seed
  fi
fi

exec "$@"
