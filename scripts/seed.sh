#!/usr/bin/env bash
# Seed the demo municipality, services, certificate templates, staff and holiday data.
# Safe to re-run on a fresh database; never run against real production data unless
# you intend to add the demo tenant.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"

PYTHON="${PYTHON:-$ROOT/backend/.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3"
fi

echo "[seed] Running database migrations..."
if [ -x "$ROOT/backend/.venv/bin/alembic" ]; then
  "$ROOT/backend/.venv/bin/alembic" upgrade head
else
  alembic upgrade head
fi

echo "[seed] Seeding demo data..."
"$PYTHON" -m app.seed
echo "[seed] Done. Demo accounts use password: SewaDemo#2026 (change immediately outside local demos)."
