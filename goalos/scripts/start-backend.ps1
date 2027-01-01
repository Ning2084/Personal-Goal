# GoalOS backend: Docker + API + Temporal worker + worker
# Usage (from goalos): powershell -File scripts\start-backend.ps1
# Logs: logs\api.log temporal.log worker.log (+ .err.log)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$logDir = Join-Path $root "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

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
$temporalUi = Read-GoalosEnv "GOALOS_TEMPORAL_UI_PORT" "8088"

function Test-DockerReady {
  docker info 1>$null 2>$null
  return ($LASTEXITCODE -eq 0)
}

Write-Host "==> Check Docker Desktop"
if (-not (Test-DockerReady)) {
  $dd = @(
    "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe",
    "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
  ) | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($dd) {
    Write-Host "Starting Docker Desktop: $dd"
    Start-Process $dd | Out-Null
    $deadline = (Get-Date).AddMinutes(3)
    do {
      Start-Sleep -Seconds 5
      if (Test-DockerReady) { break }
      Write-Host "  waiting for Docker..."
    } while ((Get-Date) -lt $deadline)
  }
  if (-not (Test-DockerReady)) {
    throw "Docker is not ready. Open Docker Desktop and retry."
  }
}
Write-Host "Docker OK"

Write-Host "==> docker compose up"
docker compose up -d postgres redis temporal temporal-ui
Start-Sleep -Seconds 10
docker compose ps

$listeners = Get-NetTCPConnection -LocalPort $apiPort -State Listen -ErrorAction SilentlyContinue
foreach ($c in $listeners) {
  Write-Host "Kill PID $($c.OwningProcess) on port $apiPort"
  Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
}

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { throw "uv not found. Install: https://docs.astral.sh/uv/" }

function Start-UvModule([string]$name, [string]$module) {
  $log = Join-Path $logDir "$name.log"
  $err = Join-Path $logDir "$name.err.log"
  Write-Host "Start $name -> $log"
  return Start-Process -FilePath $uv -ArgumentList @("run", "python", "-m", $module) `
    -WorkingDirectory $root -RedirectStandardOutput $log -RedirectStandardError $err `
    -WindowStyle Hidden -PassThru
}

$api = Start-UvModule "api" "goalos.services.api.main"
$tw = Start-UvModule "temporal" "goalos.services.temporal_worker.main"
$bw = Start-UvModule "worker" "goalos.services.worker.main"

Write-Host "PID api=$($api.Id) temporal=$($tw.Id) worker=$($bw.Id)"
Write-Host "Waiting for /health ..."
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 2
  try {
    $h = Invoke-RestMethod "http://127.0.0.1:$apiPort/health" -TimeoutSec 2
    if ($h.status -eq "ok") {
      Write-Host ("health OK deepseek={0} llm={1}" -f $h.deepseek_configured, $h.llm_provider)
      $ok = $true
      break
    }
  } catch { }
}
if (-not $ok) {
  Write-Host "API not ready. See logs\api.err.log"
  Get-Content (Join-Path $logDir "api.err.log") -Tail 40 -ErrorAction SilentlyContinue
  exit 1
}

Write-Host ""
Write-Host "Backend started."
Write-Host "  API         http://127.0.0.1:$apiPort"
Write-Host "  Docs        http://127.0.0.1:$apiPort/docs"
Write-Host "  Temporal UI http://127.0.0.1:$temporalUi"
Write-Host "Frontend: cd apps\web; npm run dev"
Write-Host "Stop:     powershell -File scripts\stop-backend.ps1"
