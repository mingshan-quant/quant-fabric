# Read-only firewall metadata semantics probe. No rule/profile/service/account writes.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
if($PSVersionTable.PSVersion.Major -ne 5 -or -not [Environment]::Is64BitProcess){throw 'PS51_X64_REQUIRED'}
if(-not (@([Environment]::GetCommandLineArgs()) -icontains '-NoProfile')){throw 'NOPROFILE_REQUIRED'}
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
foreach($m in @('Microsoft.PowerShell.Utility','NetSecurity')){
 Microsoft.PowerShell.Core\Import-Module (Resolve-R51SystemModuleManifest $m) -Force
}
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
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
$result=@{schema='qf.r51.firewall-native-readonly-metadata.v1';utc=[datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ');
 ps_version=$PSVersionTable.PSVersion.ToString();os_version=[Environment]::OSVersion.Version.ToString();is64bit=[Environment]::Is64BitProcess;
 declared_scope='READONLY_CURRENT_PROFILE_AND_EXISTING_RULES; NO_ENFORCEMENT_CLAIM; NOT_INSTRUMENTED';
 admin_role=([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)}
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
$raw=$result|Microsoft.PowerShell.Utility\ConvertTo-Json -Depth 12 -Compress
if([Text.Encoding]::UTF8.GetByteCount($raw) -gt 50000){throw 'METADATA_OUTPUT_BOUND_NO_TRUNCATION'}
[Console]::Out.WriteLine($raw)
