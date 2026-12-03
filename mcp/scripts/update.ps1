# Universal PC MCP - update dependencies and browsers
param([switch]$RestartServer)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host 'Updating npm dependencies...'
& npm install --no-fund --no-audit
if ($LASTEXITCODE -ne 0) { throw 'npm install failed' }

Write-Host 'Verifying Playwright Chromium...'
& npx playwright install chromium
if ($LASTEXITCODE -ne 0) { Write-Warning 'Playwright browser update failed.' }

Write-Host 'Update complete.' -ForegroundColor Green
if ($RestartServer) { & (Join-Path $Root 'scripts\restart.ps1') }