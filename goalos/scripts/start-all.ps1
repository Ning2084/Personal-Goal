# GoalOS one-terminal start: Docker + API + workers (background) + Next.js (foreground)
# Usage:  cd goalos;  powershell -File scripts\start-all.ps1
# Ctrl+C stops frontend and then backend.

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "==> Start backend (Docker + API + workers)"
& (Join-Path $PSScriptRoot "start-backend.ps1")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$web = Join-Path $root "apps\web"
if (-not (Test-Path (Join-Path $web "package.json"))) {
  throw "apps\web not found"
}
if (-not (Test-Path (Join-Path $web "node_modules"))) {
  Write-Host "==> npm install (first time)"
  Push-Location $web
  npm install
  Pop-Location
}

Write-Host ""
Write-Host "Frontend http://127.0.0.1:3000  (Ctrl+C stops all)"
Write-Host "API      http://127.0.0.1:8000"
Write-Host ""

Push-Location $web
try {
  npm run dev
} finally {
  Pop-Location
  Write-Host ""
  Write-Host "==> Frontend stopped; stopping backend..."
  & (Join-Path $PSScriptRoot "stop-backend.ps1")
}
