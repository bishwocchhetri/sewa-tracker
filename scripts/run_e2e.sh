#!/usr/bin/env bash
# Run the Playwright end-to-end happy-path test against a running server.
#
# 1. Install browser once:   backend/.venv/bin/playwright install chromium
# 2. Start a seeded server:  make dev   (or docker compose up)
# 3. Run:                    E2E_BASE_URL=http://127.0.0.1:8000 scripts/run_e2e.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"

BASE_URL="${E2E_BASE_URL:-http://127.0.0.1:8000}"
if ! curl -fsS "$BASE_URL/api/v1/health" >/dev/null 2>&1; then
  echo "[e2e] ERROR: no Sewa Tracker API reachable at $BASE_URL (start the server and seed demo data first)." >&2
  exit 1
fi

if [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ] && [ ! -d "$HOME/.cache/ms-playwright" ]; then
  echo "[e2e] WARNING: Playwright browsers not found in ~/.cache/ms-playwright."
  echo "[e2e] Run: backend/.venv/bin/playwright install chromium"
fi

E2E_BASE_URL="$BASE_URL" "${ROOT}/backend/.venv/bin/pytest" tests/e2e -m e2e -v "$@"
