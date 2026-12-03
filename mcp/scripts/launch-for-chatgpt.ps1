# Universal PC MCP - one-click launcher for the ChatGPT connector
# Starts the MCP server (if needed), starts the quick HTTPS tunnel, copies the MCP URL,
# warns when the URL changed, and opens the control panel.
param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$text) { Write-Host "==> $text" -ForegroundColor Cyan }
function Write-OK([string]$text) { Write-Host "    $text" -ForegroundColor Green }

Write-Host ''
Write-Host '  Universal PC MCP — запуск для ChatGPT' -ForegroundColor White
Write-Host '  --------------------------------------' -ForegroundColor DarkGray

# 1. MCP server
Write-Step 'Проверяю MCP-сервер (127.0.0.1:7331)'
$server = $null
try { $server = Invoke-RestMethod 'http://127.0.0.1:7331/health' -TimeoutSec 4 } catch { }
if (-not $server -or $server.status -ne 'ok') {
  Write-Host '    сервер не запущен — запускаю...' -ForegroundColor Yellow
  & (Join-Path $Root 'scripts\start.ps1')
  $deadline = (Get-Date).AddSeconds(25)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 700
    try { $server = Invoke-RestMethod 'http://127.0.0.1:7331/health' -TimeoutSec 3; if ($server.status -eq 'ok') { break } } catch { }
  }
}
if (-not $server -or $server.status -ne 'ok') { throw 'MCP-сервер не поднялся. Запустите scripts\start.ps1 вручную и посмотрите state\server.log.' }
Write-OK "сервер ok (pid $($server.pid), tools 181)"

# 2. Tunnel: ngrok static domain when configured, otherwise ephemeral cloudflared
$baseUrl = $null
$tunnelStop = 'scripts\quick-tunnel.ps1 -Stop'
$ngrokEnv = Join-Path $Root 'secrets\ngrok.env'
if (Test-Path $ngrokEnv) {
  Write-Step 'Туннель ngrok (статический домен)'
  try {
    & (Join-Path $Root 'scripts\ngrok-tunnel.ps1')
    $baseUrl = (Get-Content (Join-Path $Root 'state\ngrok.url') -Raw).Trim()
    $tunnelStop = 'scripts\ngrok-tunnel.ps1 -Stop'
  } catch {
    Write-Warning "ngrok не поднялся: $($_.Exception.Message)"
    Write-Host '    переключаюсь на временный cloudflared-туннель' -ForegroundColor Yellow
    & (Join-Path $Root 'scripts\quick-tunnel.ps1')
    $baseUrl = (Get-Content (Join-Path $Root 'state\cloudflared.url') -Raw).Trim()
  }
} else {
  Write-Step 'Проверяю публичный туннель (cloudflared)'
  & (Join-Path $Root 'scripts\quick-tunnel.ps1')
  $baseUrl = (Get-Content (Join-Path $Root 'state\cloudflared.url') -Raw).Trim()
}
if (-not $baseUrl) { throw 'Туннель не выдал URL. Смотрите state\tunnel.log / state\ngrok.err.log / state\cloudflared.err.log' }
$mcpUrl = "$baseUrl/mcp"
$tunnelHost = ([uri]$baseUrl).Host
Write-OK "туннель: $baseUrl"

# 3. DNS: consent-страница OAuth открывается в браузере, имя должно резолвиться локально
Write-Step 'Проверяю DNS для consent-страницы'
$resolved = $false
$deadline = (Get-Date).AddSeconds(40)
while ((Get-Date) -lt $deadline) {
  $dns = Resolve-DnsName $tunnelHost -Type A -ErrorAction SilentlyContinue
  if ($dns) { $resolved = $true; break }
  Start-Sleep -Seconds 2
}
if ($resolved) { Write-OK 'DNS ok' } else { Write-Warning 'Локальный DNS пока не видит имя; страница согласия может не открыться. Попробуйте снова через минуту или смените DNS.' }

# 4. External health check (bypasses a stale local DNS using --resolve with a public answer)
Write-Step 'Проверяю туннель снаружи'
try {
  $publicDns = Resolve-DnsName $tunnelHost -Server 1.1.1.1 -Type A -ErrorAction Stop | Where-Object { $_.IPAddress } | Select-Object -First 1
  if ($publicDns) {
    $probe = curl.exe -sS --max-time 20 --resolve "$tunnelHost`:443:$($publicDns.IPAddress)" "https://$tunnelHost/health" 2>$null
    if ($probe -match '"status":"ok"') { Write-OK 'публичный /health отвечает ok' } else { Write-Warning 'Публичный health не ответил ожидаемо.' }
  }
} catch { Write-Warning "Внешняя проверка не удалась: $($_.Exception.Message)" }

# 5. Clipboard + change detection
try { Set-Clipboard -Value $mcpUrl } catch { $mcpUrl | clip.exe }
$lastFile = Join-Path $Root 'state\last-connector.url'
$last = if (Test-Path $lastFile) { (Get-Content $lastFile -Raw).Trim() } else { '' }
if ($last -and $last -ne $mcpUrl) {
  Write-Host ''
  Write-Host '  ! URL изменился по сравнению с прошлым запуском.' -ForegroundColor Yellow
  Write-Host "    Было: $last" -ForegroundColor DarkYellow
  Write-Host '    Обновите URL существующего коннектора в ChatGPT (или создайте новый).' -ForegroundColor Yellow
}
$mcpUrl | Set-Content $lastFile

# 6. Instructions
Write-Host ''
Write-Host '  MCP URL (скопирован в буфер):' -ForegroundColor White
Write-Host "  $mcpUrl" -ForegroundColor Cyan
Write-Host ''
Write-Host '  ChatGPT (web) → Settings → Connectors → Add custom MCP server' -ForegroundColor White
Write-Host '    Name: Universal PC MCP'
Write-Host "    URL : $mcpUrl"
Write-Host '    Auth: OAuth → на странице согласия введите токен из:'
Write-Host "          $Root\secrets\token.txt"
Write-Host ''
Write-Host '  Панель: http://127.0.0.1:7331/panel' -ForegroundColor DarkGray
Write-Host "  Стоп туннеля: $tunnelStop" -ForegroundColor DarkGray
if ($baseUrl -match 'ngrok') {
  Write-Host '  Примечание: бесплатный ngrok может показать в браузере страницу-предупреждение — нажмите «Visit Site».' -ForegroundColor DarkGray
}
Write-Host ''

if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:7331/panel' }