# Stop GoalOS backend processes and docker compose stop
$ErrorActionPreference = "Continue"
$root = Split-Path $PSScriptRoot -Parent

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

Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='uv.exe'" | ForEach-Object {
  $cmd = $_.CommandLine
  if ($cmd -match 'goalos\.services\.(api\.main|temporal_worker\.main|worker\.main)') {
    Write-Host "Stop PID=$($_.ProcessId) $($_.Name)"
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
}

Get-NetTCPConnection -LocalPort $apiPort -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
  Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
}

Set-Location $root
docker compose stop
Write-Host "Backend processes stopped; docker compose stop done."
