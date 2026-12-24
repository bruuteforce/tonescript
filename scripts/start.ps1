$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

Write-Host "Starting ToneScript Studio..."

if (-not (Test-Path ".venv")) {
  python -m venv .venv
  .\.venv\Scripts\pip.exe install -r backend\requirements.txt
}

if (-not (Test-Path "frontend\dist")) {
  Push-Location frontend
  npm install
  npm run build
  Pop-Location
}

$env:PYTHONPATH = "$Root\backend"
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --app-dir "$Root\backend"
