# Universal PC MCP - ephemeral public HTTPS tunnel via bundled cloudflared (no account needed)
param([switch]$Stop)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$cf = Join-Path $Root 'tools\tunnel-client\cloudflared.exe'
$pidFile = Join-Path $Root 'state\cloudflared.pid'
$urlFile = Join-Path $Root 'state\cloudflared.url'
$outLog = Join-Path $Root 'state\cloudflared.out.log'
$errLog = Join-Path $Root 'state\cloudflared.err.log'

if (-not (Test-Path $cf)) { throw "cloudflared not found: $cf" }

if ($Stop) {
  $stopped = $false
  if (Test-Path $pidFile) {
    $cfPid = (Get-Content $pidFile -Raw).Trim()
    $proc = Get-Process -Id $cfPid -ErrorAction SilentlyContinue
    if ($proc -and $proc.ProcessName -like 'cloudflared*') {
      & taskkill /PID $cfPid /F 2>$null | Out-Null
      Write-Host "Stopped cloudflared (pid $cfPid)." -ForegroundColor Green
      $stopped = $true
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
  }
  Remove-Item $urlFile -Force -ErrorAction SilentlyContinue
  if (-not $stopped) { Write-Host 'Quick tunnel is not running.' }
  return
}

if (Test-Path $pidFile) {
  $cfPid = (Get-Content $pidFile -Raw).Trim()
  if (Get-Process -Id $cfPid -ErrorAction SilentlyContinue) {
    $url = (Get-Content $urlFile -Raw -ErrorAction SilentlyContinue).Trim()
    Write-Host "Quick tunnel already running (pid $cfPid)." -ForegroundColor Yellow
    if ($url) { Write-Host "URL: $url/mcp" }
    return
  }
}

try {
  $h = Invoke-RestMethod -Uri 'http://127.0.0.1:7331/health' -TimeoutSec 5
  Write-Host "Local MCP server: $($h.status) (pid $($h.pid))" -ForegroundColor Green
} catch {
  throw 'Local MCP server is not running. Start it with scripts\start.ps1.'
}

Remove-Item $outLog, $errLog, $urlFile -Force -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $cf -ArgumentList @('tunnel', '--url', 'http://127.0.0.1:7331', '--no-autoupdate') `
  -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput $outLog -RedirectStandardError $errLog
$proc.Id | Set-Content $pidFile

$url = $null
for ($i = 0; $i -lt 60; $i++) {
  Start-Sleep -Milliseconds 750
  $text = (Get-Content $outLog -Raw -ErrorAction SilentlyContinue) + "`n" + (Get-Content $errLog -Raw -ErrorAction SilentlyContinue)
  $m = [regex]::Match($text, 'https://[a-z0-9-]+\.trycloudflare\.com')
  if ($m.Success) { $url = $m.Value; break }
}
if (-not $url) {
  & taskkill /PID $proc.Id /F 2>$null | Out-Null
  throw "cloudflared did not publish a URL. See $errLog"
}
$url | Set-Content $urlFile

Write-Host "Quick tunnel started (pid $($proc.Id))." -ForegroundColor Green
Write-Host "MCP URL for ChatGPT: $url/mcp" -ForegroundColor Cyan
Write-Host 'Connector authentication: OAuth (owner token from secrets\token.txt).'
Write-Host 'Stop with: scripts\quick-tunnel.ps1 -Stop'