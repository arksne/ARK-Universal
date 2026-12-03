# Universal PC MCP - installer
param(
  [switch]$Autostart,
  [switch]$SkipBrowsers,
  [switch]$Force
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "=== Universal PC MCP installer ===" -ForegroundColor Cyan
Write-Host "Install path: $Root"

$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { throw 'Node.js 20+ is required (node not found in PATH).' }
$nodeVersion = (& node --version).Trim()
Write-Host "Node.js: $nodeVersion"

if ($Force -or -not (Test-Path (Join-Path $Root 'node_modules'))) {
  Write-Host 'Installing npm dependencies...'
  & npm install --no-fund --no-audit
  if ($LASTEXITCODE -ne 0) { throw 'npm install failed' }
} else {
  Write-Host 'npm dependencies already installed (use -Force to reinstall).'
}

New-Item -ItemType Directory -Force -Path (Join-Path $Root 'state'), (Join-Path $Root 'secrets') | Out-Null

if (-not $SkipBrowsers) {
  Write-Host 'Installing Chromium for Playwright...'
  & npx playwright install chromium
  if ($LASTEXITCODE -ne 0) { Write-Warning 'Playwright browser install failed; browser tools will report BROWSER_UNAVAILABLE until fixed.' }
} else {
  Write-Host 'Skipping Playwright browser download (-SkipBrowsers).'
}

$tokenFile = Join-Path $Root 'secrets\token.txt'
if (-not (Test-Path $tokenFile)) {
  $bytes = New-Object byte[] 32
  [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
  $token = ([BitConverter]::ToString($bytes) -replace '-', '').ToLowerInvariant()
  [System.IO.File]::WriteAllText($tokenFile, "$token`n")
  Write-Host "Generated access token: $tokenFile" -ForegroundColor Yellow
} else {
  Write-Host "Access token already exists: $tokenFile"
}

if (-not (Test-Path (Join-Path $Root 'config.json'))) { throw 'config.json is missing' }

if ($Autostart) {
  $startup = [Environment]::GetFolderPath('Startup')
  $lnkPath = Join-Path $startup 'UniversalPCMCP.lnk'
  $shell = New-Object -ComObject WScript.Shell
  $sc = $shell.CreateShortcut($lnkPath)
  $sc.TargetPath = (Get-Command pwsh).Source
  $sc.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Root\scripts\start.ps1`""
  $sc.WorkingDirectory = $Root
  $sc.Description = 'Universal PC MCP autostart'
  $sc.Save()
  Write-Host "Autostart shortcut created: $lnkPath" -ForegroundColor Green
}

Write-Host ''
Write-Host 'Installation complete.' -ForegroundColor Green
Write-Host "Token file : $tokenFile"
Write-Host "Start      : $Root\scripts\start.ps1"
Write-Host "Panel      : http://127.0.0.1:7331/panel"
Write-Host "MCP HTTP   : http://127.0.0.1:7331/mcp"
Write-Host "MCP stdio  : node $Root\src\index.js --transport stdio"