# R2 precheck ONLY: normal non-admin, no installer invocation, no signature.
# This code has NOT been run on Windows. Captured fixed-SHA body only.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
$stage='D:\qf_thin\handoff\r51-windows-access-r2-precheck'
if($PSVersionTable.PSVersion.Major -ne 5 -or -not [Environment]::Is64BitProcess){throw 'PS51_X64_REQUIRED'}
if(-not (@([Environment]::GetCommandLineArgs()) -icontains '-NoProfile')){throw 'FRESH_NOPROFILE_PROCESS_REQUIRED'}
if(([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole(
 [Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'MUST_NOT_BE_ADMIN'}
if([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -cne 'S-1-5-21-1699619911-1929483567-3757661427-1001'){throw 'ORIGINAL_SID_REQUIRED'}
$env:PSModulePath=$PSHOME+'\Modules';$PSModuleAutoLoadingPreference='None'
$resolverPath=($PSScriptRoot+'\system_module_resolver.ps1')
$resolverFile=[IO.File]::Open($resolverPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
try{
 if($resolverFile.Length -le 0 -or $resolverFile.Length -gt 20000){throw 'RESOLVER_SOURCE_BOUND'}
 $resolverRaw=[Array]::CreateInstance([byte],[int]$resolverFile.Length);$resolverOffset=0
 while($resolverOffset -lt $resolverRaw.Length){$n=$resolverFile.Read($resolverRaw,$resolverOffset,$resolverRaw.Length-$resolverOffset);if($n -le 0){throw 'RESOLVER_SOURCE_SHORT'};$resolverOffset+=$n}
}finally{$resolverFile.Dispose()}
$resolverHash=[Security.Cryptography.SHA256]::Create()
try{$resolverDigest=([BitConverter]::ToString($resolverHash.ComputeHash($resolverRaw))).Replace('-','').ToLowerInvariant()}finally{$resolverHash.Dispose()}
if($resolverDigest -cne '026d518ca17afb97802c16f48ba3edfce940fdf90ef4cbc26f19238f0d2cd283'){throw 'FIXED_SYSTEM_RESOLVER_CHANGED'}
. ([scriptblock]::Create(([Text.UTF8Encoding]::new($false,$true)).GetString($resolverRaw)))
foreach($name in @('Get-R51SystemRoots','Assert-R51TrustedWindowsFileSystem','Assert-R51SystemSourcePath','Get-R51ExactSystemBindings','Get-R51ExactSystemBinding','Assert-R51ExactSystemBinding','Assert-R51LoadedModuleSource','Read-R51SystemManifest','Select-R51SystemModuleCandidate','Resolve-R51SystemModuleManifest','Get-R51CommandMetadata','Assert-R51CommandMetadataEqual','Assert-R51QualifiedCommandMetadata','Resolve-R51QualifiedSystemCommand')){
 if($null -ne $ExecutionContext.SessionState.InvokeCommand.GetCommand($name,[Management.Automation.CommandTypes]::Alias)){throw 'SYSTEM_RESOLVER_ALIAS_SHADOW'}
}
foreach($module in @('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Security','Microsoft.PowerShell.Management','Microsoft.PowerShell.LocalAccounts','CimCmdlets','NetSecurity','NetConnection','NetTCPIP','Dism')){
 Microsoft.PowerShell.Core\Import-Module (Resolve-R51SystemModuleManifest $module) -Force
}
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function H([byte[]]$raw){$v=[Security.Cryptography.SHA256]::Create();try{return ([BitConverter]::ToString($v.ComputeHash($raw))).Replace('-','').ToLowerInvariant()}finally{$v.Dispose()}}
function Capture([string]$path,[int]$cap){
 $f=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
 try{if($f.Length -gt $cap){throw 'READ_BOUND'};$raw=New-Object byte[] ([int]$f.Length);$o=0
  while($o -lt $raw.Length){$n=$f.Read($raw,$o,$raw.Length-$o);if($n -le 0){throw 'SHORT'};$o+=$n};return ,$raw
 }finally{$f.Dispose()}
}
function NativeValue($value){
 if($null -eq $value){return @{is_null=$true;type='NULL';items=@()}}
 $items=@();foreach($x in @($value)){
  if($null -eq $x){$items+=@{is_null=$true};continue}
  $row=@{text=[string]$x;type=$x.GetType().FullName}
  if($x.GetType().IsEnum){$row.numeric=[Convert]::ToInt64($x)}
  $items+=$row
 };return @{is_null=$false;type=$value.GetType().FullName;items=$items}
}
function NativeProperty($object,[string]$name){
 $p=$object.PSObject.Properties[$name]
 if($null -eq $p){return @{present=$false}}
 return @{present=$true;value=(NativeValue $p.Value)}
}
$result=@{schema='qf.r51.windows-bootstrap-r2-readonly-precheck.v1';utc=[datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ');
 evidence='WINDOWS_LOCAL_ORIGINAL_PENDING_TRANSPORT_AUTHENTICATION';declared_scope='READONLY_STATE_QUERY_NOT_INSTRUMENTED';no_installer_no_signature_call_in_source=$true;
 ps=$PSVersionTable.PSVersion.ToString();os=[Environment]::OSVersion.Version.ToString();process64=[Environment]::Is64BitProcess;
 sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;command_line=@([Environment]::GetCommandLineArgs());
 execution_policy=@(Microsoft.PowerShell.Security\Get-ExecutionPolicy -List|Select-Object Scope,ExecutionPolicy);
 language_mode=[string]$ExecutionContext.SessionState.LanguageMode;
 modules=@(Microsoft.PowerShell.Core\Get-Module|Select-Object Name,Path,ModuleBase)}
# No personal profile/module directory or HKCU AutoRun scan: the actual clean
# NoProfile/NonInteractive launch and fixed module/cmdlet sources are checked.
foreach($key in @('TEMP','TMP')){
 $value=[Environment]::GetEnvironmentVariable($key)
 if(-not [IO.Directory]::Exists($value)){throw 'TEMP_DIRECTORY_UNKNOWN'}
 $a=[IO.Directory]::GetAccessControl($value)
 $result[$key.ToLowerInvariant()]=@{path=$value;owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value;
  sddl=$a.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access)}
}
$result.commands=@()
foreach($name in @('Add-Type','Import-Module','Get-Module','Get-Command','Get-NetFirewallProfile','Set-NetFirewallProfile',
 'Get-NetFirewallRule','New-NetFirewallRule','Get-CimInstance','Get-LocalUser','Get-LocalGroup','Get-WindowsCapability','Add-WindowsCapability','ConvertTo-Json','Where-Object','ForEach-Object','Select-Object')){
 $c=@(Microsoft.PowerShell.Core\Get-Command -Name $name -All -ErrorAction SilentlyContinue)
 $result.commands+=@{name=$name;resolutions=@($c|ForEach-Object {@{type=[string]$_.CommandType;module=$_.ModuleName;source=$_.Source}})}
}
$result.dism_scratch_parameter=@()
foreach($name in @('Get-WindowsCapability','Add-WindowsCapability')){
 $c=Microsoft.PowerShell.Core\Get-Command ('Dism\'+$name)
 $result.dism_scratch_parameter+=@{name=$name;source=$c.Source;has_scratch_directory=$c.Parameters.ContainsKey('ScratchDirectory')}
}
$result.profiles=@()
foreach($p in @(NetSecurity\Get-NetFirewallProfile -PolicyStore ActiveStore)){
 $result.profiles+=@{name=$p.Name;enabled=(NativeProperty $p Enabled);default_in=(NativeProperty $p DefaultInboundAction);
  allow_local=(NativeProperty $p AllowLocalFirewallRules);allow_inbound=(NativeProperty $p AllowInboundRules);
  primary_status=(NativeProperty $p PrimaryStatus);status=(NativeProperty $p Status)}
}
$all=@(NetSecurity\Get-NetFirewallRule -PolicyStore ActiveStore -Enabled True -Direction Inbound -Action Allow)
if($all.Count -gt 2048){throw 'RULE_ENUM_BOUND'}
$result.rule_count=$all.Count;$result.possible_22_rules=@()
foreach($r in $all){
 if([string]$r.Profile -notmatch 'Any|Public'){continue}
 $port=@($r|NetSecurity\Get-NetFirewallPortFilter)
 if($port.Count -ne 1){throw 'PORT_FILTER_UNKNOWN'}
 if([string]$port[0].Protocol -notin @('TCP','6','Any','256')){continue}
 $possible=$false
 foreach($v in @($port[0].LocalPort)){
  $x=[string]$v;if($x -ceq '22' -or $x -ceq 'Any'){$possible=$true;continue}
  if($x -match '^([0-9]+)-([0-9]+)$'){
   if([int]$Matches[1] -le 22 -and [int]$Matches[2] -ge 22){$possible=$true};continue}
  if($x -notmatch '^[0-9]+$'){$possible=$true}
 }
 if(-not $possible){continue}
 $app=@($r|NetSecurity\Get-NetFirewallApplicationFilter);$svc=@($r|NetSecurity\Get-NetFirewallServiceFilter)
 $addr=@($r|NetSecurity\Get-NetFirewallAddressFilter);$security=@($r|NetSecurity\Get-NetFirewallSecurityFilter)
 if($app.Count -ne 1 -or $svc.Count -ne 1 -or $addr.Count -ne 1 -or $security.Count -ne 1){throw 'RULE_FILTER_UNKNOWN'}
 $native=$r.CimInstanceProperties['EnforcementStatus']
 $result.possible_22_rules+=@{name=$r.Name;profile=[string]$r.Profile;primary=(NativeProperty $r PrimaryStatus);
  enforcement=(NativeProperty $r EnforcementStatus);native_cim_enforcement=$(if($null -eq $native){@{missing=$true}}else{NativeValue $native.Value});
  policy_source=[string]$r.PolicyStoreSourceType;status=(NativeProperty $r Status);program=[string]$app[0].Program;
  service=[string]$svc[0].Service;protocol=[string]$port[0].Protocol;ports=@($port[0].LocalPort);
  remote=@($addr[0].RemoteAddress);local=@($addr[0].LocalAddress);override_block=(NativeValue $security[0].OverrideBlockRules)}
 if($result.possible_22_rules.Count -gt 128){throw 'SELECTED_RULE_BOUND'}
}
$result.network=@(NetConnection\Get-NetConnectionProfile|Select-Object InterfaceAlias,InterfaceIndex,NetworkCategory)
$result.os_boot=@(CimCmdlets\Get-CimInstance Win32_OperatingSystem -OperationTimeoutSec 5|ForEach-Object {
 @{last_boot_utc=$_.LastBootUpTime.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffffffZ')}})
$k=[Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters',$false)
$result.boot_id=@{present=$false}
if($null -ne $k){try{$v=$k.GetValue('BootId',$null);if($null -ne $v){$result.boot_id=@{present=$true;value=(NativeValue $v)}}}finally{$k.Dispose()}}
# No target policy/rule is changed, no new rule is created. Disabled Public cannot
# prove effective filtering: these are current native values, not a green gate.
$bytes=[Text.Encoding]::UTF8.GetBytes(($result|ConvertTo-Json -Depth 12 -Compress))
if($bytes.Length -gt 50000){throw 'PRECHECK_OUTPUT_BOUND_NO_TRUNCATION'}
[Console]::Out.WriteLine([Text.Encoding]::UTF8.GetString($bytes))
