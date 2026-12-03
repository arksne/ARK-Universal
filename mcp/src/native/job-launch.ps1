# Start the Windows Job Object owner independently of the transient MCP process.
param([Parameter(Mandatory=$true)][string]$NodeExe,[Parameter(Mandatory=$true)][string]$Runner,[Parameter(Mandatory=$true)][string]$TaskDir,[Parameter(Mandatory=$true)][string]$Supervisor)
$ErrorActionPreference='Stop'
foreach($p in @($NodeExe,$Runner,$TaskDir,$Supervisor)){if($p.Contains('"') -or $p.EndsWith('\')){throw 'Invalid launch path'}}
$exe=(Get-Process -Id $PID).Path
$arguments=@('-NoLogo','-NoProfile','-NonInteractive','-File',('"'+$Supervisor+'"'),'-NodeExe',('"'+$NodeExe+'"'),'-Runner',('"'+$Runner+'"'),'-TaskDir',('"'+$TaskDir+'"'))
$process=Start-Process -FilePath $exe -ArgumentList $arguments -WindowStyle Hidden -PassThru
$cfg=Get-Content -LiteralPath (Join-Path $TaskDir 'cmd.json') -Raw -Encoding utf8|ConvertFrom-Json
$dest=Join-Path $TaskDir 'launch.json';$tmp="$dest.$PID.tmp"
[IO.File]::WriteAllText($tmp,(@{task_id=$cfg.task_id;run_id=$cfg.run_id;runner_pid=$process.Id}|ConvertTo-Json -Compress),[Text.UTF8Encoding]::new($false))
[IO.File]::Move($tmp,$dest,$false)
