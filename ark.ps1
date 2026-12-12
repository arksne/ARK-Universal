param([ValidateSet('capabilities','smoke','mcp','job','validate','test')][string]$Command='capabilities',[string]$Job)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$env:ARK_HOME=$root
if(Test-Path "$root\local.settings.json"){ $local=Get-Content "$root\local.settings.json" -Raw|ConvertFrom-Json; if(!$env:ARK_PYTHON){$env:ARK_PYTHON=$local.python};if(!$env:ARK_BLENDER_EXE){$env:ARK_BLENDER_EXE=$local.blender} }
if(!$env:ARK_PYTHON){$env:ARK_PYTHON="$root\.venv\Scripts\python.exe"}
$py=$env:ARK_PYTHON
if(!(Test-Path $py)){throw 'Set ARK_PYTHON or run setup.ps1'}
$runtime="$root\engine\ark-universal-2.1.0\runtime\ark_v20.py"
switch($Command){
 'capabilities' {& $py -B -c "import sys,json;sys.path.insert(0,sys.argv[1]);import ark_v20;print(json.dumps(ark_v20.caps(),indent=2))" (Split-Path $runtime)}
 'smoke' {
  $d="$root\workspace\smoke-$([guid]::NewGuid().ToString('N'))";New-Item -ItemType Directory -Force $d|Out-Null
  Copy-Item "$root\examples\fabrik.json" "$d\job.json";& $py -B $runtime "$d\job.json"
  if($LASTEXITCODE){throw 'Smoke failed'};if(!(Get-Content "$d\result.json" -Raw|ConvertFrom-Json).pass){throw 'Gate failed'}
  Write-Host "PASS: $d\result.json"
 }
 { $_ -in 'job','validate' } {
  if(!$Job){throw 'Provide -Job'}
  $jobPath=(Resolve-Path -LiteralPath $Job).Path
  if($Command -eq 'validate'){& $py -B $runtime $jobPath --validate}
  else {& $py -B $runtime $jobPath}
 }
 'mcp' {& node "$root\mcp\src\index.js" --transport stdio}
 'test' {
  foreach($pattern in @('test_ark30_hardening.py','test_release_audit.py','test_job_contract.py','test_broad_audit.py','test_route_fixtures.py','test_concurrent_pipeline.py')){
   & $py -B -m unittest discover -s "$root\engine\ark-universal-2.1.0\tests" -p $pattern
   if($LASTEXITCODE){exit $LASTEXITCODE}
  }
 }
}
exit $LASTEXITCODE
