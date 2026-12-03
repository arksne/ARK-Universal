# Universal PC MCP - start the server (detached HTTP by default, or stdio in foreground)
param(
  [switch]$Stdio,
  [int]$Port = 0
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path (Join-Path $Root 'node_modules'))) {
  throw "Dependencies are not installed. Run $Root\scripts\install.ps1 first."
}

if ($Stdio) {
  & node src/index.js --transport stdio
  return
}

$config = Get-Content (Join-Path $Root 'config.json') -Raw | ConvertFrom-Json
if ($Port -eq 0) { $Port = [int]$config.port }

New-Item -ItemType Directory -Force -Path (Join-Path $Root 'state') | Out-Null
$pidFile = Join-Path $Root 'state\server.pid'

$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($busy) {
  $owner = Get-Process -Id $busy.OwningProcess -ErrorAction SilentlyContinue
  throw "Port $Port is already in use by pid $($busy.OwningProcess) ($($owner.ProcessName)). Run scripts\stop.ps1 first."
}

if (Test-Path $pidFile) {
  $oldPid = (Get-Content $pidFile -Raw).Trim()
  if ($oldPid -and (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) {
    Write-Host "Universal PC MCP is already running (pid $oldPid)." -ForegroundColor Yellow
    Write-Host "Panel: http://127.0.0.1:$Port/panel"
    return
  }
  Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

$nodeArgs = @('src/index.js', '--transport', 'http', '--port', "$Port")
$proc = Start-Process -FilePath (Get-Command node).Source -ArgumentList $nodeArgs `
  -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput (Join-Path $Root 'state\server.out.log') `
  -RedirectStandardError (Join-Path $Root 'state\server.err.log')

$proc.Id | Set-Content $pidFile
Start-Sleep -Seconds 2

try {
  $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 5
  Write-Host "Started Universal PC MCP (pid $($proc.Id))." -ForegroundColor Green
  if ($health.pid -and [int]$health.pid -ne [int]$proc.Id) {
    Write-Warning "Health endpoint is answered by pid $($health.pid), not $($proc.Id). A stale server may still be running."
  }
  Write-Host "Status : $($health.status)"
  Write-Host "Panel  : http://127.0.0.1:$Port/panel"
  Write-Host "MCP    : http://127.0.0.1:$Port/mcp"
} catch {
  Write-Warning "Process started (pid $($proc.Id)) but /health did not answer yet."
  Write-Warning "Check state\server.err.log and state\server.log"
}