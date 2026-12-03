# Universal PC MCP - stop the HTTP server (background tasks are detached and keep running)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$config = Get-Content (Join-Path $Root 'config.json') -Raw | ConvertFrom-Json
$configPort = [int]$config.port
$pidFile = Join-Path $Root 'state\server.pid'
$stopped = @()

function Stop-ServerPid([int]$serverPid) {
  if (-not $serverPid) { return }
  if ($script:stopped -contains $serverPid) { return }
  $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$serverPid" -ErrorAction SilentlyContinue
  if (-not $proc) { return }
  $cmd = [string]$proc.CommandLine
  $isNode = $proc.Name -match '^node(\.exe)?$'
  $isOurServer = $isNode -and $cmd -match 'src[\\/]index\.js' -and $cmd -match '--transport\s+http'
  if ($isOurServer) {
    # Kill only the server process; detached background tasks must keep running.
    & taskkill /PID $serverPid /F 2>$null | Out-Null
    $script:stopped += $serverPid
    Write-Host "Stopped Universal PC MCP (pid $serverPid). Background tasks keep running." -ForegroundColor Green
  } else {
    Write-Warning "pid $serverPid is not a Universal PC MCP HTTP server; not stopping it."
  }
}

if (Test-Path $pidFile) {
  $serverPid = (Get-Content $pidFile -Raw).Trim()
  if ($serverPid) { Stop-ServerPid ([int]$serverPid) }
  Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

$listener = Get-NetTCPConnection -LocalPort $configPort -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) { Stop-ServerPid ([int]$listener.OwningProcess) }

$procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
  $_.Name -match '^node(\.exe)?$' -and $_.CommandLine -and $_.CommandLine -match 'src[\\/]index\.js' -and $_.CommandLine -match '--transport\s+http'
}
foreach ($p in $procs) { Stop-ServerPid ([int]$p.ProcessId) }

Get-ChildItem (Join-Path $Root 'state') -Filter 'server-*.pid' -ErrorAction SilentlyContinue | ForEach-Object {
  $otherPid = (Get-Content $_.FullName -Raw).Trim()
  if ($otherPid) { Stop-ServerPid ([int]$otherPid) }
  Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue
}

if ($stopped.Count -eq 0) { Write-Host 'Universal PC MCP is not running.' }
Remove-Item (Join-Path $Root 'state\server-*.pid') -Force -ErrorAction SilentlyContinue