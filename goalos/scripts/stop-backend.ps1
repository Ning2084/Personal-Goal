# Stop GoalOS backend processes and docker compose stop
$ErrorActionPreference = "Continue"
$root = Split-Path $PSScriptRoot -Parent

Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='uv.exe'" | ForEach-Object {
  $cmd = $_.CommandLine
  if ($cmd -match 'goalos\.services\.(api\.main|temporal_worker\.main|worker\.main)') {
    Write-Host "Stop PID=$($_.ProcessId) $($_.Name)"
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
}

Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
  Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
}

Set-Location $root
docker compose stop
Write-Host "Backend processes stopped; docker compose stop done."
