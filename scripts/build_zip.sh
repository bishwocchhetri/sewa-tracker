#!/usr/bin/env bash
# Build the delivery archive ../sewa-tracker-final.zip from this repository.
# Excludes secrets, virtual environments, caches, test artifacts, local databases and generated storage.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PARENT="$(cd "$ROOT/.." && pwd)"
OUT="${1:-$PARENT/sewa-tracker-final.zip}"
NAME="$(basename "$ROOT")"
cd "$PARENT"

rm -f "$OUT"
zip -r -q "$OUT" "$NAME" \
  -x "$NAME/.env" "$NAME/.env.prod" "$NAME/.env.local" "$NAME/backend/.env" "$NAME/frontend/.env" "$NAME/.git/*" \
  -x "*/node_modules/*" "*/__pycache__/*" "*.pyc" "*.pyo" \
  -x "*/.venv/*" "*/.pytest_cache/*" "*/.mypy_cache/*" "*/.ruff_cache/*" \
  -x "*/.coverage" "*/.coverage.*" "*/htmlcov/*" "*/coverage.xml" \
  -x "*/test-results/*" "*/playwright-report/*" \
  -x "*/storage/*.db" "*/storage/*.db-*" "*/storage/uploads/*" "*/storage/certificates/*" "*/storage/branding/*" "*/storage/backups/*" \
  -x "*.log" "*.zip" "*.dump" "*.tar.gz" \
  -x "*/edge-profile/*" "*/chromium-profile/*"

echo "Built: $OUT"
ls -lh "$OUT"
echo "Entry count: $(unzip -Z1 "$OUT" | wc -l)"
