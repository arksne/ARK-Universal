# Universal PC MCP - ngrok tunnel with a stable static domain
param(
  [switch]$Stop,
  [switch]$Background,
  [switch]$KeepQuickTunnel
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $Root 'tools\ngrok\ngrok.exe'
$envFile = Join-Path $Root 'secrets\ngrok.env'
$pidFile = Join-Path $Root 'state\ngrok.pid'
$urlFile = Join-Path $Root 'state\ngrok.url'
$outLog = Join-Path $Root 'state\ngrok.out.log'
$errLog = Join-Path $Root 'state\ngrok.err.log'

if (-not (Test-Path $exe)) { throw "ngrok not found: $exe. Download it first (tools\ngrok)." }

if ($Stop) {
  $stopped = $false
  if (Test-Path $pidFile) {
    $ngrokPid = (Get-Content $pidFile -Raw).Trim()
    $proc = Get-Process -Id $ngrokPid -ErrorAction SilentlyContinue
    if ($proc -and $proc.ProcessName -like 'ngrok*') {
      & taskkill /PID $ngrokPid /F 2>$null | Out-Null
      Write-Host "Stopped ngrok (pid $ngrokPid)." -ForegroundColor Green
      $stopped = $true
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
  }
  Remove-Item $urlFile -Force -ErrorAction SilentlyContinue
  if (-not $stopped) { Write-Host 'ngrok is not running.' }
  return
}

if (-not (Test-Path $envFile)) {
  throw "Missing $envFile. Run scripts\ngrok-setup.ps1 first (authtoken + static domain)."
}

$cfg = @{}
foreach ($line in Get-Content $envFile) {
  $t = $line.Trim()
  if (-not $t -or $t.StartsWith('#')) { continue }
  $i = $t.IndexOf('=')
  if ($i -lt 1) { continue }
  $cfg[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim()
}
$token = $cfg['NGROK_AUTHTOKEN']
$domain = $cfg['NGROK_DOMAIN']
if (-not $token) { throw 'NGROK_AUTHTOKEN is empty in secrets\ngrok.env' }
if (-not $domain) { throw 'NGROK_DOMAIN is empty in secrets\ngrok.env' }

if (Test-Path $pidFile) {
  $ngrokPid = (Get-Content $pidFile -Raw).Trim()
  if (Get-Process -Id $ngrokPid -ErrorAction SilentlyContinue) {
    $url = (Get-Content $urlFile -Raw -ErrorAction SilentlyContinue).Trim()
    Write-Host "ngrok already running (pid $ngrokPid)." -ForegroundColor Yellow
    if ($url) { Write-Host "MCP URL: $url/mcp" }
    return
  }
}

try {
  $h = Invoke-RestMethod 'http://127.0.0.1:7331/health' -TimeoutSec 5
  Write-Host "Local MCP server: $($h.status) (pid $($h.pid))" -ForegroundColor Green
} catch {
  throw 'Local MCP server is not running. Start scripts\start.ps1 first.'
}

if (-not $KeepQuickTunnel) {
  try { & (Join-Path $Root 'scripts\quick-tunnel.ps1') -Stop | Out-Null } catch { }
}

$env:NGROK_AUTHTOKEN = $token
Remove-Item $outLog, $errLog, $urlFile -Force -ErrorAction SilentlyContinue
$ngArgs = @('http', '7331', '--url', "https://$domain", '--log=stdout', '--log-format=logfmt')
$proc = Start-Process -FilePath $exe -ArgumentList $ngArgs -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput $outLog -RedirectStandardError $errLog
$proc.Id | Set-Content $pidFile

$publicUrl = $null
$deadline = (Get-Date).AddSeconds(35)
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Milliseconds 800
  if ($proc.HasExited) { break }
  try {
    $api = Invoke-RestMethod 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 3
    $t = $api.tunnels | Where-Object { $_.public_url -like 'https://*' } | Select-Object -First 1
    if ($t) { $publicUrl = $t.public_url; break }
  } catch { }
}
if (-not $publicUrl) {
  if (-not $proc.HasExited) { & taskkill /PID $proc.Id /F 2>$null | Out-Null }
  $details = ((Get-Content $errLog -Raw -ErrorAction SilentlyContinue) + "`n" + (Get-Content $outLog -Raw -ErrorAction SilentlyContinue)).Trim()
  throw "ngrok не поднял туннель. Проверьте: домен зарезервирован в аккаунте и authtoken верный.`n$details"
}
$publicUrl = $publicUrl.TrimEnd('/')
$publicUrl | Set-Content $urlFile

Write-Host "ngrok started (pid $($proc.Id))." -ForegroundColor Green
Write-Host "MCP URL: $publicUrl/mcp" -ForegroundColor Cyan
Write-Host 'Connector: OAuth (owner token from secrets\token.txt).'
try {
  $probe = curl.exe -sS --max-time 20 "$publicUrl/health" 2>$null
  if ($probe -match '"status":"ok"') { Write-Host 'Public /health: ok' -ForegroundColor Green }
  else { Write-Warning 'Public /health did not return ok yet (DNS/agent warm-up). Retry in a few seconds.' }
} catch {
  Write-Warning "Public health check failed: $($_.Exception.Message)"
}
Write-Host 'Stop with: scripts\ngrok-tunnel.ps1 -Stop'