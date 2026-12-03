$ErrorActionPreference='Stop'
$dir=Join-Path $env:TEMP ('ark-acl-fixture-'+[guid]::NewGuid())
try{
 $result=& "$PSScriptRoot\..\src\native\private-dir.ps1" -Directory $dir
 if($result.pass -ne $true -or !$result.protected){throw 'Private directory ACL not verified'}
 [IO.File]::WriteAllText("$dir\fixture.txt",'fixture')
 $a=Get-Acl -LiteralPath "$dir\fixture.txt"
 $rules=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
 $allowed=@([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18')
 if(!$rules.Count -or @($rules|Where-Object {$_.IdentityReference.Value -notin $allowed}).Count){throw 'Child has unexpected principals'}
 "PASS inherited private directory ACL"
 try{& "$PSScriptRoot\..\src\native\private-dir.ps1" -Directory $dir;throw 'nonempty accepted'}catch{if($_.Exception.Message -eq 'nonempty accepted'){throw};"PASS existing nonempty state refused"}
}finally{if(Test-Path $dir){Remove-Item -LiteralPath $dir -Recurse -Force}}
