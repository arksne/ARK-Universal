# Universal PC MCP - restart the HTTP server
param([int]$Port = 0)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

& (Join-Path $Root 'scripts\stop.ps1')
Start-Sleep -Milliseconds 800
& (Join-Path $Root 'scripts\start.ps1') -Port $Port