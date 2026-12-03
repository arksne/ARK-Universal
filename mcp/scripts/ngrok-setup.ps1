# Universal PC MCP - ngrok setup (authtoken + free static domain)
# Token and domain are stored in secrets\ngrok.env (git-ignored) and in the ngrok agent config.
param(
  [string]$Token,
  [string]$Domain
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $Root 'tools\ngrok\ngrok.exe'
if (-not (Test-Path $exe)) { throw "ngrok not found: $exe" }

if (-not $Token) {
  $secure = Read-Host 'Вставьте ngrok authtoken (ввод скрыт)' -AsSecureString
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
  try { $Token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}
$Token = $Token.Trim()
if (-not $Token) { throw 'Authtoken пустой.' }

if (-not $Domain) {
  $Domain = Read-Host 'Статический домен из dashboard.ngrok.com/domains (например my-mcp.ngrok-free.app)'
}
$Domain = $Domain.Trim().ToLowerInvariant()
$Domain = $Domain -replace '^https?://', '' -replace '/.*$', ''
if ($Domain -notmatch '^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$') {
  throw "Домен выглядит неверно: $Domain (нужно имя без https:// и пути)"
}

$secretsDir = Join-Path $Root 'secrets'
New-Item -ItemType Directory -Force -Path $secretsDir | Out-Null
$envFile = Join-Path $secretsDir 'ngrok.env'
[System.IO.File]::WriteAllText($envFile, "NGROK_AUTHTOKEN=$Token`nNGROK_DOMAIN=$Domain`n")
& icacls $envFile /inheritance:r /grant:r '*S-1-5-32-544:(F)' '*S-1-5-18:(F)' "$($env:USERNAME):(F)" | Out-Null

Write-Host 'Сохраняю authtoken в конфиг ngrok...'
& $exe config add-authtoken $Token | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'ngrok config add-authtoken завершился ошибкой.' }

Write-Host ''
Write-Host 'Готово.' -ForegroundColor Green
Write-Host "Домен: $Domain"
Write-Host "Секреты: $envFile"
Write-Host ''
Write-Host 'Проверка и запуск: .\scripts\ngrok-tunnel.ps1'
Write-Host 'Если домен ещё не зарезервирован в аккаунте, ngrok вернёт ошибку — создайте его на dashboard.ngrok.com/domains (бесплатный static domain).'