# Universal PC MCP - OpenAI Secure MCP Tunnel launcher
# Requires secrets\tunnel.env with CONTROL_PLANE_TUNNEL_ID and CONTROL_PLANE_API_KEY.
param(
  [switch]$Stop,
  [switch]$Background,
  [switch]$OAuth
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $Root 'tools\tunnel-client\tunnel-client-runtime-cloudflared.exe'
$pidFile = Join-Path $Root 'state\tunnel.pid'
$logFile = Join-Path $Root 'state\tunnel.log'

if (-not (Test-Path $exe)) {
  throw "tunnel-client not found: $exe. Download the windows-amd64 release from openai/tunnel-client."
}

if ($Stop) {
  $stopped = $false
  if (Test-Path $pidFile) {
    $tunnelPid = (Get-Content $pidFile -Raw).Trim()
    if ($tunnelPid -and (Get-Process -Id $tunnelPid -ErrorAction SilentlyContinue)) {
      & taskkill /PID $tunnelPid /F 2>$null | Out-Null
      Write-Host "Stopped tunnel-client (pid $tunnelPid)." -ForegroundColor Green
      $stopped = $true
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
  }
  if (-not $stopped) { Write-Host 'tunnel-client is not running.' }
  return
}

$envFile = Join-Path $Root 'secrets\tunnel.env'
if (-not (Test-Path $envFile)) {
  throw "Missing $envFile. Copy secrets\tunnel.env.example and fill CONTROL_PLANE_TUNNEL_ID / CONTROL_PLANE_API_KEY from the OpenAI Platform tunnel settings."
}

foreach ($line in Get-Content $envFile) {
  $trimmed = $line.Trim()
  if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
  $idx = $trimmed.IndexOf('=')
  if ($idx -lt 1) { continue }
  $key = $trimmed.Substring(0, $idx).Trim()
  $value = $trimmed.Substring($idx + 1).Trim().Trim('"').Trim("'")
  [Environment]::SetEnvironmentVariable($key, $value, 'Process')
}

$tunnelId = $env:CONTROL_PLANE_TUNNEL_ID
$apiKey = if ($env:CONTROL_PLANE_API_KEY) { $env:CONTROL_PLANE_API_KEY } else { $env:OPENAI_API_KEY }
if (-not $tunnelId) { throw 'CONTROL_PLANE_TUNNEL_ID is empty in secrets\tunnel.env' }
if (-not $apiKey) { throw 'CONTROL_PLANE_API_KEY (or OPENAI_API_KEY) is empty in secrets\tunnel.env' }

$tokenFile = Join-Path $Root 'secrets\token.txt'
if (-not (Test-Path $tokenFile)) { throw "MCP token not found: $tokenFile" }
$env:UPCM_AUTH = 'Bearer ' + (Get-Content $tokenFile -Raw).Trim()

try {
  $health = Invoke-RestMethod -Uri 'http://127.0.0.1:7331/health' -TimeoutSec 5
  Write-Host "Local MCP server: $($health.status) (pid $($health.pid))" -ForegroundColor Green
} catch {
  Write-Warning 'Local MCP server is not answering on 127.0.0.1:7331. Start it with scripts\start.ps1.'
}

$exeArgs = @(
  'run',
  '--mcp.server-url', 'url=http://127.0.0.1:7331/mcp,channel=main',
  '--health.listen-addr', '127.0.0.1:8081',
  '--log.file', $logFile,
  '--pid.file', $pidFile
)
if (-not $OAuth) {
  # Static owner token is injected into proxied MCP requests. Use connector auth "No authentication"
  # (the tunnel itself authenticates ChatGPT). With -OAuth the header is omitted and ChatGPT's
  # OAuth flow is forwarded instead.
  $exeArgs += @('--mcp.extra-headers', 'Authorization: env:UPCM_AUTH')
} else {
  Write-Host 'OAuth mode: no static Authorization header; ChatGPT will run the OAuth flow.' -ForegroundColor Yellow
}

if ($Background) {
  $quoted = $exeArgs | ForEach-Object { if ($_ -match '\s') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }
  $proc = Start-Process -FilePath $exe -ArgumentList $quoted -WorkingDirectory $Root -WindowStyle Hidden -PassThru
  Start-Sleep -Seconds 3
  if ($proc.HasExited) {
    Write-Warning "tunnel-client exited with code $($proc.ExitCode). See $logFile"
  } else {
    Write-Host "tunnel-client started (pid $($proc.Id))." -ForegroundColor Green
    Write-Host "Health: http://127.0.0.1:8081/health"
    Write-Host "Logs  : $logFile"
  }
  return
}

Write-Host 'Starting tunnel-client in the foreground (Ctrl+C to stop)...' -ForegroundColor Cyan
& $exe @exeArgs