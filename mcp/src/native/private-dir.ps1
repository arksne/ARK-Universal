# Create or secure a NEW empty private directory; never silently rewrite existing data ACLs.
param([Parameter(Mandatory=$true)][string]$Directory)
$ErrorActionPreference='Stop'
$full=[IO.Path]::GetFullPath($Directory)
if(Test-Path -LiteralPath $full){
 $item=Get-Item -LiteralPath $full -Force
 if(!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Private state path must be a regular directory'}
 if(@(Get-ChildItem -LiteralPath $full -Force).Count -ne 0){throw 'Existing nonempty private directory requires explicit owner migration'}
}else{[IO.Directory]::CreateDirectory($full)|Out-Null}
$owner=[Security.Principal.WindowsIdentity]::GetCurrent().User
$system=[Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$acl=[Security.AccessControl.DirectorySecurity]::new()
$acl.SetOwner($owner)
$acl.SetAccessRuleProtection($true,$false)
$flags=[Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit
foreach($sid in @($owner,$system)|Sort-Object Value -Unique){
 $rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,[Security.AccessControl.FileSystemRights]::FullControl,$flags,[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow)
 $acl.AddAccessRule($rule)
}
Set-Acl -LiteralPath $full -AclObject $acl
$actual=Get-Acl -LiteralPath $full
$rules=@($actual.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
$expected=@($owner.Value,$system.Value)|Sort-Object -Unique
$actualSids=@($rules|ForEach-Object{$_.IdentityReference.Value}|Sort-Object -Unique)
if(!$actual.AreAccessRulesProtected -or @(Compare-Object $expected $actualSids).Count -ne 0 -or @($rules|Where-Object{$_.IsInherited -or $_.AccessControlType -ne 'Allow' -or ($_.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -ne [Security.AccessControl.FileSystemRights]::FullControl}).Count -ne 0){throw 'Private directory ACL verification failed'}
[pscustomobject]@{pass=$true;protected=$true;principal_count=$actualSids.Count;scope='new empty directory; current user and SYSTEM; not same-user isolation'}
