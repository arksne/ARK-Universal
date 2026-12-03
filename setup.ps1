param([switch]$SkipPython,[switch]$Upstream)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
if(!$SkipPython){
 if(!(Test-Path "$root\.venv\Scripts\python.exe")){py -3.12 -m venv "$root\.venv";if($LASTEXITCODE){throw 'venv failed'}}
 & "$root\.venv\Scripts\python.exe" -m pip install -r "$root\requirements-core.txt" -c "$root\requirements-core-constraints.txt"
 if($LASTEXITCODE){throw 'Python dependency install failed'}
}
Push-Location "$root\mcp"
try {if((Test-Path 'node_modules') -and ((Get-Item 'node_modules').Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'node_modules is a junction; use an independent checkout for npm ci'};npm ci --no-fund --no-audit;if($LASTEXITCODE){throw 'npm ci failed'}} finally {Pop-Location}
New-Item -ItemType Directory -Force "$root\workspace" | Out-Null
foreach($dir in @("$root\mcp\state","$root\mcp\secrets")){
 if(!(Test-Path -LiteralPath $dir)){
  & "$root\mcp\src\native\private-dir.ps1" -Directory $dir|Out-Null
 }else{
  Write-Warning "Existing private state directory retained without ACL migration: $dir"
 }
}
if(!(Test-Path "$root\mcp\config.json")){
 $c=@{name='ARK Universal';version='3.0.0-rc.1';host='127.0.0.1';port=7332;auth=@{mode='oauth';oauthFullAccess=$false;oauthAllowedTools=@('ark_runtime_capabilities')};roots=@("$root\workspace");protectedWritePaths=@();denyReadPaths=@("$root\mcp\secrets","$root\mcp\state");allowSystemWrite=$false;autoBackup=$true;maxOutputBytes=1048576;maxReadBytes=2097152;defaultTimeoutMs=30000;gui=@{enabled=$false;coordinateFallback=$false};browser=@{enabled=$false;headless=$true;userDataDir="$root\mcp\state\browser";downloadDir="$root\workspace\downloads"};git=@{allowPush=$false;secretScan=$true};audit=@{enabled=$true;maxBytes=8388608};autostart=$false;transport='stdio';externalMcpEnabled=$false;discoverClaudeMcp=$false;externalServers=@{};maxTaskLogBytes=8388608;maxTaskRuntimeMs=1800000;maxActiveTasks=4;maxJobMemoryBytes=4294967296;maxJobProcesses=32;maxJobCpuRate=7500;skills=@{roots=@("$root\plugin\skills");max_skill_bytes=65536;max_resource_bytes=1048576;max_preflight_skills=16;preflight_max_bytes=120000};blender=@{host='127.0.0.1';port=19877;exe=$env:ARK_BLENDER_EXE}}
 [IO.File]::WriteAllText("$root\mcp\config.json",($c|ConvertTo-Json -Depth 10),[Text.UTF8Encoding]::new($false))
}
if($Upstream){
 $repos=@(@('blender-skills','https://github.com/EL4CTEO/blender-skills.git','e21818b3bc3a27aba73f516722ddc95d82f18854'),@('superpowers','https://github.com/obra/superpowers.git','22f0b463e7a5e579904dd6211a520321035526f7'),@('matt-skills','https://github.com/mattpocock/skills.git','fe3b143d813e0d9f0b22531e4e4c5f239745d643'))
 New-Item -ItemType Directory -Force "$root\upstream"|Out-Null
 foreach($repo in $repos){$d="$root\upstream\$($repo[0])";if(!(Test-Path $d)){git clone --filter=blob:none $repo[1] $d;if($LASTEXITCODE){throw 'clone failed'};git -C $d checkout --detach $repo[2];if($LASTEXITCODE){throw 'checkout failed'}}else{if((git -C $d rev-parse HEAD) -ne $repo[2]){throw "Existing upstream checkout has another revision: $d"}}}
}
Write-Host 'Setup completed. Run ark.ps1 capabilities, then smoke.'
