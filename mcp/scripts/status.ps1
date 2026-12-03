# Universal PC MCP - status
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$config = Get-Content (Join-Path $Root 'config.json') -Raw | ConvertFrom-Json
$port = [int]$config.port
$pidFile = Join-Path $Root 'state\server.pid'

$running = $false
if (Test-Path $pidFile) {
  $serverPid = (Get-Content $pidFile -Raw).Trim()
  $proc = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
  if ($proc) { $running = $true; Write-Host "Process: running (pid $serverPid)" -ForegroundColor Green }
}
if (-not $running) {
  $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($listener) {
    $ownerProc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)" -ErrorAction SilentlyContinue
    if ($ownerProc -and $ownerProc.CommandLine -match 'src[\\/]index\.js') {
      $running = $true
      Write-Host "Process: running (pid $($listener.OwningProcess), detected via port $port)" -ForegroundColor Green
    }
  }
}
if (-not $running) { Write-Host 'Process: not running' -ForegroundColor Yellow }

try {
  $h = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 4
  Write-Host "Health : $($h.status)"
  Write-Host "Version: $($h.version)"
  Write-Host "Uptime : $($h.uptime_sec) sec"
  Write-Host "Stop   : $($h.stop_active)"
  Write-Host "Tasks  : $($h.tasks.total) total"
  Write-Host "OAuth  : clients=$($h.oauth.clients) tokens=$($h.oauth.active_tokens)"
} catch {
  Write-Host "Health : unreachable ($($_.Exception.Message))" -ForegroundColor Yellow
}
Write-Host "Panel  : http://127.0.0.1:$port/panel"
Write-Host "MCP    : http://127.0.0.1:$port/mcp"