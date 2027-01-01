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

function Read-GoalosEnv([string]$key, [string]$default) {
  $envFile = Join-Path $root ".env"
  if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile) {
      if ($line -match "^\s*$key=(.*)$") {
        $value = $Matches[1].Trim().Trim('"').Trim("'")
        if ($value) { return $value }
      }
    }
  }
  $fromProcess = [Environment]::GetEnvironmentVariable($key)
  if ($fromProcess) { return $fromProcess }
  return $default
}

$apiPort = Read-GoalosEnv "GOALOS_API_PORT" "8000"
$webPort = Read-GoalosEnv "GOALOS_WEB_PORT" "3000"
$env:GOALOS_API_PROXY = "http://127.0.0.1:$apiPort"

Write-Host ""
Write-Host "Frontend http://127.0.0.1:$webPort  (Ctrl+C stops all)"
Write-Host "API      http://127.0.0.1:$apiPort"
Write-Host ""

Push-Location $web
try {
  npx next dev --turbo -p $webPort
} finally {
  Pop-Location
  Write-Host ""
  Write-Host "==> Frontend stopped; stopping backend..."
  & (Join-Path $PSScriptRoot "stop-backend.ps1")
}
