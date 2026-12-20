# Start Sewa Tracker locally for personal use (SQLite, no Docker).
# Usage: right-click -> Run with PowerShell, or:  .\scripts\start-local.ps1
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'backend')

$python = Join-Path $root 'backend\.venv\Scripts\uvicorn.exe'
if (-not (Test-Path $python)) {
  Write-Host "Virtual environment not found. Create it first:" -ForegroundColor Red
  Write-Host "  py -3.12 -m venv backend\.venv"
  Write-Host "  backend\.venv\Scripts\pip install -r backend\requirements.txt"
  exit 1
}

# Make sure the database exists, then seed the first run.
if (-not (Test-Path (Join-Path $root 'storage\sewa.db'))) {
  & (Join-Path $root 'backend\.venv\Scripts\alembic.exe') upgrade head
  & (Join-Path $root 'backend\.venv\Scripts\python.exe') -m app.seed
}

Write-Host ""
Write-Host "Sewa Tracker is starting at http://127.0.0.1:8001" -ForegroundColor Green
Write-Host "Demo logins (password SewaDemo#2026):"
Write-Host "  admin@shivrajmun.gov.np    (municipality admin)"
Write-Host "  clerk@shivrajmun.gov.np    (ward clerk)"
Write-Host "  officer@shivrajmun.gov.np  (ward officer)"
Write-Host "  citizen@example.com        (citizen)"
Write-Host "Press Ctrl+C to stop."
Write-Host ""
Start-Process "http://127.0.0.1:8001"
& $python app.main:app --host 127.0.0.1 --port 8001
