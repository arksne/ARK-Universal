# Universal PC MCP - uninstall (autostart + optional data/folder removal)
param(
  [switch]$RemoveData,
  [switch]$RemoveFolder
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

& (Join-Path $Root 'scripts\stop.ps1')

$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'UniversalPCMCP.lnk'
if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "Removed autostart shortcut: $lnk" -ForegroundColor Yellow }

if ($RemoveData) {
  foreach ($d in @('state', 'secrets')) {
    $p = Join-Path $Root $d
    if (Test-Path $p) { Remove-Item $p -Recurse -Force; Write-Host "Removed $p" -ForegroundColor Yellow }
  }
}

if ($RemoveFolder) {
  Set-Location $env:TEMP
  Remove-Item $Root -Recurse -Force
  Write-Host "Removed installation folder: $Root" -ForegroundColor Red
} else {
  Write-Host ''
  Write-Host 'Uninstalled. The installation folder is kept.' -ForegroundColor Green
  Write-Host "To delete everything: powershell -File `"$PSScriptRoot\uninstall.ps1`" -RemoveData -RemoveFolder"
}