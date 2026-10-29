# Windows PS5.1 source gate: captured-SHA AST/type resolution and C# compile,
# pure selectors/expiry, synthetic SDDL/status/recovery-action predicates and
# fixed system-command metadata resolution (no command entry is invoked).
# CodeDom and framework constructors may use OS APIs/temp files; not instrumented.
# No installer, project account/service/firewall or signer entry is invoked.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
if($PSVersionTable.PSVersion.Major -ne 5 -or -not [Environment]::Is64BitProcess){throw 'PS51_X64_REQUIRED'}
$folder=$PSScriptRoot;$asts=@{};$sourceInputs=@();$sourceHandles=@()
$names=@('inspect_windows.ps1','read_only.ps1','read_prepared_host.ps1','bootstrap.ps1','owner_loader.ps1','windows_readonly_precheck.ps1','sample_firewall_metadata.ps1','system_module_resolver.ps1','sample_system_module_metadata.ps1','test_windows_readonly.ps1')
try{
$manifestPin=$env:R51_MANIFEST_SHA256
if($manifestPin -cnotmatch '\A[0-9a-f]{64}\z'){throw 'MANIFEST_PIN_REQUIRED'}
$manifestStream=[IO.File]::Open(($folder+'\PS51_CI_MANIFEST.json'),[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
$sourceHandles+=,$manifestStream
if($manifestStream.Length -le 0 -or $manifestStream.Length -gt 8192){throw 'MANIFEST_BOUND'}
$manifestRaw=New-Object byte[] ([int]$manifestStream.Length);$manifestOffset=0
while($manifestOffset -lt $manifestRaw.Length){
    $n=$manifestStream.Read($manifestRaw,$manifestOffset,$manifestRaw.Length-$manifestOffset)
    if($n -le 0){throw 'MANIFEST_SHORT'};$manifestOffset+=$n
}
$sha=[Security.Cryptography.SHA256]::Create()
try{$manifestDigest=([BitConverter]::ToString($sha.ComputeHash($manifestRaw))).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
if($manifestDigest -cne $manifestPin){throw 'MANIFEST_BINDING_MISMATCH'}
$manifest=([Text.UTF8Encoding]::new($false,$true)).GetString($manifestRaw)|ConvertFrom-Json
if($manifest.schema -cne 'qf.r51.windows-r2-readonly-ps51-ci-source.v1' -or
    @($manifest.files).Count -ne $names.Count){throw 'MANIFEST_SCHEMA_OR_COUNT'}
foreach($name in $names){
    $path=$folder+'\'+$name
    $stream=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    $sourceHandles+=,$stream
    if($stream.Length -gt 100000){throw 'SOURCE_BOUND'}
    $raw=New-Object byte[] ([int]$stream.Length);$o=0
    while($o -lt $raw.Length){$n=$stream.Read($raw,$o,$raw.Length-$o);if($n -le 0){throw 'SOURCE_SHORT'};$o+=$n}
    $sha=[Security.Cryptography.SHA256]::Create()
    try{$digest=([BitConverter]::ToString($sha.ComputeHash($raw))).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
    $expected=@($manifest.files|Where-Object path -ceq $name)
    if($expected.Count -ne 1 -or $expected[0].bytes -ne $raw.Length -or $expected[0].sha256 -cne $digest){throw ('SOURCE_BINDING_MISMATCH_'+$name)}
    foreach($value in $raw){if($value -gt 127){throw ('ASCII_SOURCE_REQUIRED_'+$name)}}
    $sourceInputs+=@{path=$name;bytes=$raw.Length;sha256=$digest}
    $tokens=$null;$errors=$null
    $sourceText=([Text.UTF8Encoding]::new($false,$true)).GetString($raw)
    $ast=[Management.Automation.Language.Parser]::ParseInput($sourceText,$path,[ref]$tokens,[ref]$errors)
    if($errors.Count -ne 0){throw ('PS_PARSE_FAILED_'+$name+':'+(($errors|ForEach-Object Message)-join '|'))}
    $asts[$name]=$ast
}
# Verify every module-qualified literal command in these captured sources.
# Import fixed system manifests and inspect CommandInfo only; never invoke the
# installer/account/service/firewall/DISM operation whose metadata is checked.
. ($asts['system_module_resolver.ps1'].GetScriptBlock())
$fixedModules=@('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management','Microsoft.PowerShell.Security',
 'Microsoft.PowerShell.LocalAccounts','CimCmdlets','NetConnection','NetTCPIP','NetSecurity','Dism')
foreach($module in $fixedModules){
 Microsoft.PowerShell.Core\Import-Module (Resolve-R51SystemModuleManifest $module) -Force
}
$loadedModuleRows=@(Microsoft.PowerShell.Core\Get-Module -All|ForEach-Object {@{name=$_.Name;path=$_.Path;module_type=[string]$_.ModuleType}})
[Console]::Out.WriteLine('R51_IMPORTED_MODULES='+($loadedModuleRows|ConvertTo-Json -Depth 5 -Compress))
foreach($loaded in @(Microsoft.PowerShell.Core\Get-Module -All)){Assert-R51LoadedModuleSource $loaded}
$qualifiedOrigins=@()
$qualifiedNames=@{}
foreach($name in $names){
 $calls=@($asts[$name].FindAll({param($n) $n -is [Management.Automation.Language.CommandAst]},$true))
 foreach($call in $calls){
  $command=$call.GetCommandName()
  if($null -eq $command -or -not $command.Contains([char]92)){continue}
  $parts=$command.Split([char]92)
  if($parts.Count -ne 2 -or -not $parts[0] -or -not $parts[1]){throw 'QUALIFIED_COMMAND_SHAPE'}
  $module=$parts[0]
  if($module -ine 'Microsoft.PowerShell.Core' -and $module -notin $fixedModules){throw 'QUALIFIED_MODULE_NOT_FIXED_SYSTEM_SOURCE'}
  $qualifiedNames[$command]=$module
 }
}
# Emit every native CommandInfo first; parent/nested tables are deduplicated.
$qualifiedDiagnosticRows=@();$qualifiedParentTable=@{};$qualifiedResolutionErrors=@{}
foreach($command in @($qualifiedNames.Keys|Sort-Object)){
 $resolved=@();$resolutionError=$null
 try{$resolved=@(Microsoft.PowerShell.Core\Get-Command -Name $command -ErrorAction Stop)}catch{
  $resolutionError=@{id=$_.FullyQualifiedErrorId;message=$_.Exception.Message}
 }
 $qualifiedResolutionErrors[$command]=$resolutionError
 $returned=@();foreach($actual in $resolved){$returned+=,(Get-R51CommandMetadata $actual)}
 $module=$qualifiedNames[$command];$leaf=$command.Split([char]92)[1];$exported=@()
 $parents=@(Microsoft.PowerShell.Core\Get-Module -Name $module)
 if(-not $qualifiedParentTable.ContainsKey($module)){
  $topRows=@()
  foreach($parent in $parents){
   $nested=@();foreach($n in $parent.NestedModules){$nested+=@{name=$n.Name;path=$n.Path;module_type=[string]$n.ModuleType}}
   $topRows+=@{name=$parent.Name;path=$parent.Path;module_type=[string]$parent.ModuleType;nested_modules=$nested}
  }
  $qualifiedParentTable[$module]=@{count=$parents.Count;modules=$topRows}
 }
 foreach($parent in $parents){if($parent.ExportedCommands.ContainsKey($leaf)){
  $exported+=,(Get-R51CommandMetadata $parent.ExportedCommands[$leaf])
 }}
 $qualifiedDiagnosticRows+=@{requested=$command;expected_parent=$module;returned_count=$resolved.Count;
  returned=$returned;resolution_error=$resolutionError;parent_exported_command=$exported}
}
[Console]::Out.WriteLine('R51_QUALIFIED_COMMAND_ORIGINS='+(@{commands=$qualifiedDiagnosticRows;parents=$qualifiedParentTable}|ConvertTo-Json -Depth 10 -Compress))
foreach($command in @($qualifiedNames.Keys|Sort-Object)){
 if($null -ne $qualifiedResolutionErrors[$command]){throw ('QUALIFIED_COMMAND_RESOLUTION_FAILED_'+$command)}
 $actual=Resolve-R51QualifiedSystemCommand $command
 $row=Get-R51CommandMetadata $actual;$row.requested=$command;$qualifiedOrigins+=,$row
}
foreach($command in @('Dism\Get-WindowsCapability','Dism\Add-WindowsCapability')){
 $info=Microsoft.PowerShell.Core\Get-Command $command
 if(-not $info.Parameters.ContainsKey('ScratchDirectory')){throw 'DISM_SCRATCH_PARAMETER_NOT_SUPPORTED'}
}
$wanted=@('Need','SelectFixedRead','SelectProjectCommand','CheckAccessWindow')
$functions=@($asts['read_only.ps1'].FindAll({param($n)
    $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -in $wanted},$true))
if($functions.Count -ne $wanted.Count){throw 'PURE_SOURCE_NON_UNIQUE'}
foreach($f in $functions){. ([scriptblock]::Create($f.Extent.Text))}
$pass=0
function Denied([scriptblock]$call,[string]$why){
    $denied=$false
    try{[void](& $call)}catch{if($_.Exception.Message -ceq $why){$denied=$true}else{throw}}
    if(-not $denied){throw ('UNEXPECTED_ACCEPT_'+$why)}
    $script:pass++
}
foreach($command in @('migration stat preflight','migration read preflight','migration stat host-proof','migration read host-proof')){
    $v=SelectFixedRead $command ('a'*64)
    if($command.EndsWith('preflight')){
        if($v.path -cne 'D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json' -or $v.cap -ne 3065 -or
            $v.pin -cne '82596209d03b77f3e5e4a569ded156800dd81083d225eff70cf61cc604108152'){throw 'PREFLIGHT_SELECTOR'}
    }else{if($v.path -cne 'C:\ProgramData\QuantFabricR51\host-proof.json' -or $v.cap -ne 8192 -or $v.pin -cne ('a'*64)){throw 'PROOF_SELECTOR'}}
    $pass++
}
foreach($command in @('', 'id','powershell','cmd /c whoami','sftp','scp -f D:\qf_thin',
    'Migration read preflight','migration  read preflight','migration read preflight ',
    ('migration read preflight'+[char]10),('migration read'+[char]9+'preflight'),'migration read ../preflight',
    'migration read preflight;whoami','migration read $(whoami)','migration read host-proof extra')){
    Denied {SelectFixedRead $command ('a'*64)} 'COMMAND_NOT_ALLOWED'
}
Denied {SelectFixedRead 'migration read host-proof' ''} 'FIXED_PIN_UNKNOWN'
$h='a'*64
$v=SelectProjectCommand ('migration stage5-pin-approved '+$h+' 67108864')
if($v.kind -cne 'pin' -or $v.hash -cne $h -or $v.size -ne 67108864){throw 'PIN_SELECTOR'};$pass++
$v=SelectProjectCommand ('migration read-export '+$h+' 66060288 1048576')
if($v.kind -cne 'chunk' -or $v.offset -ne 66060288 -or $v.length -ne 1048576){throw 'CHUNK_SELECTOR'};$pass++
if((SelectProjectCommand 'migration close').kind -cne 'close'){throw 'CLOSE_SELECTOR'};$pass++
if((SelectProjectCommand ('migration stage5-unpin '+$h)).kind -cne 'unpin'){throw 'UNPIN_SELECTOR'};$pass++
foreach($bad in @('migration close now','migration close ',('migration close'+[char]10),
    ('migration read-export '+$h+' 01 10'),('migration read-export '+$h.ToUpperInvariant()+' 0 10'),
    ('migration read-export '+$h+' -1 1'),('migration read-export '+$h+' 0 0'),
    ('migration stage5-pin-approved '+$h+' 01'),('migration read-export ../x 0 1'),
    ('migration read-export '+$h+' 0 1;whoami'))){
    if($null -ne (SelectProjectCommand $bad)){throw 'PROJECT_SELECTOR_OVERACCEPT'};$pass++
}
Denied {SelectProjectCommand ('migration stage5-pin-approved '+$h+' 67108865')} 'EXPORT_SIZE_BOUND'
Denied {SelectProjectCommand ('migration read-export '+$h+' 67108865 1')} 'EXPORT_CHUNK_BOUND'
Denied {SelectProjectCommand ('migration read-export '+$h+' 0 1048577')} 'EXPORT_CHUNK_BOUND'
$s=@{access_started_at='2026-10-29T12:00:00Z';access_expires_at='2026-11-01T12:00:00Z';
    boot_identity='fixture-boot';counter_start=1000L;counter_end=259201000L}
$now=[datetime]::Parse('2026-10-29T12:01:00Z').ToUniversalTime()
CheckAccessWindow $s $now 'fixture-boot' 61000;$pass++
Denied {CheckAccessWindow $s ([datetime]::Parse('2026-11-01T12:00:00Z').ToUniversalTime()) 'fixture-boot' 61000} 'ACCESS_UTC_EXPIRED_OR_CLOCK_UNKNOWN'
Denied {CheckAccessWindow $s ([datetime]::Parse('2026-10-29T11:59:59Z').ToUniversalTime()) 'fixture-boot' 61000} 'ACCESS_UTC_EXPIRED_OR_CLOCK_UNKNOWN'
Denied {CheckAccessWindow $s $now 'different-boot' 61000} 'ACCESS_BOOT_OR_MONOTONIC_EXPIRED'
Denied {CheckAccessWindow $s $now 'fixture-boot' 999} 'ACCESS_BOOT_OR_MONOTONIC_EXPIRED'
Denied {CheckAccessWindow $s $now 'fixture-boot' 259201000} 'ACCESS_BOOT_OR_MONOTONIC_EXPIRED'
$s.counter_end=259201001L
Denied {CheckAccessWindow $s $now 'fixture-boot' 61000} 'ACCESS_BOOT_OR_MONOTONIC_EXPIRED'
$s.counter_end=259201000L;$s.access_expires_at='2026-11-01T12:00:01Z'
Denied {CheckAccessWindow $s $now 'fixture-boot' 61000} 'ACCESS_UTC_EXPIRED_OR_CLOCK_UNKNOWN'
$compiled=0
foreach($name in @('bootstrap.ps1','read_only.ps1','read_prepared_host.ps1')){
    $commands=@($asts[$name].FindAll({param($n)
        $n -is [Management.Automation.Language.CommandAst] -and $n.GetCommandName() -in @('Add-Type','Microsoft.PowerShell.Utility\Add-Type') -and
        $n.CommandElements.Count -eq 3 -and $n.CommandElements[1].Extent.Text -ceq '-TypeDefinition'},$true))
    if($commands.Count -ne 1 -or $commands[0].CommandElements[2] -isnot [Management.Automation.Language.StringConstantExpressionAst]){throw 'CSHARP_LITERAL_NOT_UNIQUE'}
    Add-Type -TypeDefinition $commands[0].CommandElements[2].Value
    $compiled++
}
# Resolve every PS type literal/constraint after the three local C# types exist.
# Parser success alone does not catch unsupported PS5.1 type accelerators.
# The installer uses Get-Service before ServiceControllerStatus. Load the same
# system framework assembly for type validation without calling the service API.
Add-Type -AssemblyName System.ServiceProcess
$resolvedTypes=0
foreach($name in $names){
    $types=@($asts[$name].FindAll({param($n)
        $n -is [Management.Automation.Language.TypeExpressionAst] -or
        $n -is [Management.Automation.Language.TypeConstraintAst]},$true))
    foreach($node in $types){
        $full=$node.TypeName.FullName
        if($null -eq ($full -as [type])){throw ('PS51_TYPE_UNRESOLVED_'+$name+':'+$full)}
        $resolvedTypes++
    }
}
# Pure in-memory descriptor transform only; never call ServiceDacl/GrantStopOnly.
$sid='S-1-5-21-1-2-3-987'
$before='D:(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWLOCRRC;;;AU)'
$after=[R51Native]::StopOnlyDescriptor($before,$sid)
$old=[Security.AccessControl.CommonSecurityDescriptor]::new($false,$false,$before)
$new=[Security.AccessControl.CommonSecurityDescriptor]::new($false,$false,$after)
$newAces=@($new.DiscretionaryAcl|Where-Object {$_.SecurityIdentifier.Value -ceq $sid})
if($newAces.Count -ne 2){throw 'STOP_ONLY_SID_ACE_COUNT'}
$deny=@($newAces|Where-Object AceQualifier -eq ([Security.AccessControl.AceQualifier]::AccessDenied))
$allow=@($newAces|Where-Object AceQualifier -eq ([Security.AccessControl.AceQualifier]::AccessAllowed))
if($deny.Count -ne 1 -or $allow.Count -ne 1 -or $deny[0].AccessMask -ne 0xF01DB -or $allow[0].AccessMask -ne 0x24){throw 'STOP_ONLY_MASK'}
foreach($ace in $old.DiscretionaryAcl){
    $same=@($new.DiscretionaryAcl|Where-Object {$_.SecurityIdentifier.Value -ceq $ace.SecurityIdentifier.Value -and
        $_.AccessMask -eq $ace.AccessMask -and $_.AceQualifier -eq $ace.AceQualifier})
    if($same.Count -ne 1){throw 'OTHER_SERVICE_ACE_CHANGED'}
};$pass++
$denied=$false
try{[void][R51Native]::StopOnlyDescriptor($after,$sid)}catch{if($_.Exception.Message -match 'PREEXISTING_PROJECT_SERVICE_ACE'){$denied=$true}else{throw}}
if(-not $denied){throw 'STOP_ACE_REAPPLICATION_NOT_REJECTED'};$pass++
# Only these three exact source functions; no RecoverProject/native getter runs.
$rootWanted=@('RequireLocalRulePolicy','AssertNativeRuleStatus','RecoveryStep')
$rootFunctions=@($asts['bootstrap.ps1'].FindAll({param($n)
    $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -in $rootWanted},$true))
if($rootFunctions.Count -ne 3){throw 'ROOT_PURE_SOURCE_NON_UNIQUE'}
foreach($f in $rootFunctions){. ([scriptblock]::Create($f.Extent.Text))}
function FixtureRule([object]$values,[string]$primary='OK'){
 return [pscustomobject]@{PrimaryStatus=$primary;CimInstanceProperties=@{EnforcementStatus=@{Value=$values}};
    EnforcementStatus=@('ProfileInactive','Enforced')}
}
$profile=[pscustomobject]@{Enabled=$true;AllowLocalFirewallRules=$true}
AssertNativeRuleStatus (FixtureRule ([uint16[]]@(5,1))) $profile;$pass++
Denied {AssertNativeRuleStatus (FixtureRule ([string[]]@('ProfileInactive','Enforced'))) $profile} 'OWN_RULE_NATIVE_STATUS_TYPE_UNKNOWN'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(5))) $profile} 'OWN_RULE_NOT_FULLY_ENFORCED'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(0))) $profile} 'OWN_RULE_NOT_FULLY_ENFORCED'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(1,20))) $profile} 'OWN_RULE_NOT_FULLY_ENFORCED'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(1)) 'Inactive') $profile} 'OWN_RULE_NOT_FULLY_ENFORCED'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(1))) ([pscustomobject]@{Enabled=$true;AllowLocalFirewallRules=$false})} 'ACTIVE_LOCAL_FIREWALL_RULE_POLICY_NOT_TRUE'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(1))) ([pscustomobject]@{Enabled=$true})} 'ACTIVE_LOCAL_FIREWALL_RULE_POLICY_NOT_TRUE'
Denied {AssertNativeRuleStatus (FixtureRule ([uint16[]]@(1))) ([pscustomobject]@{Enabled=$false;AllowLocalFirewallRules=$true})} 'ACTIVE_PUBLIC_FIREWALL_NOT_ENABLED'
# Real source helper with inert fixture actions; no SCM/account/FW API is called.
$journal=[Collections.ArrayList]::new();$failures=[Collections.ArrayList]::new()
RecoveryStep 'service_stop' {[void]$journal.Add('service_stop')} $failures
RecoveryStep 'account_disable' {[void]$journal.Add('account_disable');throw 'FIXTURE_ACCOUNT_ERROR'} $failures
RecoveryStep 'listener_readback' {[void]$journal.Add('listener_readback')} $failures
if(($journal -join ',') -cne 'service_stop,account_disable,listener_readback' -or $failures.Count -ne 1 -or
 $failures[0].step -cne 'account_disable'){throw 'RECOVERY_ACCOUNT_ERROR_SKIPPED_OTHER_RESTRICTIONS'};$pass++
$journal=[Collections.ArrayList]::new();$failures=[Collections.ArrayList]::new()
RecoveryStep 'guard' {throw 'FIXTURE_GUARD_ERROR'} $failures
RecoveryStep 'service_stop' {[void]$journal.Add('service_stop')} $failures
RecoveryStep 'account_disable' {[void]$journal.Add('account_disable')} $failures
if(($journal -join ',') -cne 'service_stop,account_disable' -or $failures.Count -ne 1 -or
 $failures[0].step -cne 'guard'){throw 'RECOVERY_GUARD_ERROR_SKIPPED_STOP'};$pass++
# Actual roots expression contract: catches comma/+ concatenation before lookup.
$actualRoots=@(Get-R51SystemRoots)
if($actualRoots.Count -ne 2 -or $actualRoots[0] -cne ($PSHOME+'\Modules') -or
 $actualRoots[1] -cne 'C:\Program Files\WindowsPowerShell\Modules'){throw 'ACTUAL_ROOTS_EXPRESSION'};$pass++
# Four exact empirically observed implementations: tuple positives and cross-
# source/path/type negatives. No assembly load, GAC search or cmdlet entry call.
foreach($binding in (Get-R51ExactSystemBindings)){
 Assert-R51ExactSystemBinding $binding.name $binding.path 'Binary' 'Cmdlet' $binding.source $binding.path;$pass++
 Denied {Assert-R51ExactSystemBinding $binding.name ($binding.path+'.other') 'Binary' 'Cmdlet' $binding.source $binding.path} 'SYSTEM_IMPLEMENTATION_BINDING_NOT_EXACT'
 Denied {Assert-R51ExactSystemBinding $binding.name $binding.path 'Binary' 'Cmdlet' $binding.source ($binding.path+'.other')} 'SYSTEM_IMPLEMENTATION_BINDING_NOT_EXACT'
 Denied {Assert-R51ExactSystemBinding $binding.name $binding.path 'Binary' 'Cmdlet' 'Other.Source' $binding.path} 'SYSTEM_IMPLEMENTATION_BINDING_NOT_EXACT'
 Denied {Assert-R51ExactSystemBinding $binding.name $binding.path 'Binary' 'Function' $binding.source $binding.path} 'SYSTEM_IMPLEMENTATION_BINDING_NOT_EXACT'
 Denied {Assert-R51ExactSystemBinding $binding.name $binding.path 'Script' 'Cmdlet' $binding.source $binding.path} 'SYSTEM_IMPLEMENTATION_BINDING_NOT_EXACT'
 $wrongName=$binding.name+'.other';$bad=$false
 try{Assert-R51ExactSystemBinding $wrongName $binding.path 'Binary' 'Cmdlet' $binding.source $binding.path}catch{
  if($_.Exception.Message -ceq ('LOADED_MODULE_NAME_NOT_FIXED: '+$wrongName)){$bad=$true}else{throw}}
 if(-not $bad){throw 'UNKNOWN_LOADED_NAME_ACCEPTED'};$pass++
}
# Pure selection contract only: no OS file/module command invoked here.
$c=@(@{path='C:\system\A\1.psd1';version='1.0.0.0';root_index=0},@{path='C:\system\A\2.psd1';version='2.0.0.0';root_index=0})
if((Select-R51SystemModuleCandidate $c).version -cne '2.0.0.0'){throw 'VERSIONED_MODULE_SELECTION'};$pass++
$c+=@{path='C:\other-system\A\3.psd1';version='3.0.0.0';root_index=1}
if((Select-R51SystemModuleCandidate $c).root_index -ne 0){throw 'SYSTEM_ROOT_PRIORITY'};$pass++
Denied {Select-R51SystemModuleCandidate @()} 'SYSTEM_MODULE_NOT_AVAILABLE_IN_TRUSTED_ROOTS'
Denied {Select-R51SystemModuleCandidate @(@{path='C:\system\a.psd1';version='1.0';root_index=0},@{path='C:\system\b.psd1';version='1.0';root_index=0})} 'SYSTEM_MODULE_SAME_VERSION_AMBIGUOUS'
Denied {Resolve-R51SystemModuleManifest 'UnregisteredUserModule'} 'MODULE_NAME_NOT_FIXED'

# Exact 43-command native metadata captured in cf393, 157400B/a397b95a9c29.
# One aggregate positive contract (43 subrows), including 15 CDXML exports.
$nativeQualifiedFixture=@'
[{"requested":"CimCmdlets\\Get-CimInstance","actual":{"module_name":"CimCmdlets","name":"Get-CimInstance","source":"CimCmdlets","module_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.Management.Infrastructure.CimCmdlets\\v4.0_1.0.0.0__31bf3856ad364e35\\Microsoft.Management.Infrastructure.CimCmdlets.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.Management.Infrastructure.CimCmdlets\\v4.0_1.0.0.0__31bf3856ad364e35\\Microsoft.Management.Infrastructure.CimCmdlets.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Dism\\Add-WindowsCapability","actual":{"module_name":"Dism","name":"Add-WindowsCapability","source":"Dism","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Dism\\Dism.psm1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Dism\\Microsoft.Dism.PowerShell.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Dism\\Get-WindowsCapability","actual":{"module_name":"Dism","name":"Get-WindowsCapability","source":"Dism","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Dism\\Dism.psm1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Dism\\Microsoft.Dism.PowerShell.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Core\\Get-Command","actual":{"module_name":"Microsoft.PowerShell.Core","name":"Get-Command","source":"Microsoft.PowerShell.Core","module_path":null,"command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\System.Management.Automation\\v4.0_3.0.0.0__31bf3856ad364e35\\System.Management.Automation.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Core\\Get-Module","actual":{"module_name":"Microsoft.PowerShell.Core","name":"Get-Module","source":"Microsoft.PowerShell.Core","module_path":null,"command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\System.Management.Automation\\v4.0_3.0.0.0__31bf3856ad364e35\\System.Management.Automation.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Core\\Import-Module","actual":{"module_name":"Microsoft.PowerShell.Core","name":"Import-Module","source":"Microsoft.PowerShell.Core","module_path":null,"command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\System.Management.Automation\\v4.0_3.0.0.0__31bf3856ad364e35\\System.Management.Automation.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Core\\Where-Object","actual":{"module_name":"Microsoft.PowerShell.Core","name":"Where-Object","source":"Microsoft.PowerShell.Core","module_path":null,"command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\System.Management.Automation\\v4.0_3.0.0.0__31bf3856ad364e35\\System.Management.Automation.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.LocalAccounts\\Add-LocalGroupMember","actual":{"module_name":"Microsoft.PowerShell.LocalAccounts","name":"Add-LocalGroupMember","source":"Microsoft.PowerShell.LocalAccounts","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.LocalAccounts\\Disable-LocalUser","actual":{"module_name":"Microsoft.PowerShell.LocalAccounts","name":"Disable-LocalUser","source":"Microsoft.PowerShell.LocalAccounts","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.LocalAccounts\\Enable-LocalUser","actual":{"module_name":"Microsoft.PowerShell.LocalAccounts","name":"Enable-LocalUser","source":"Microsoft.PowerShell.LocalAccounts","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.LocalAccounts\\Get-LocalGroup","actual":{"module_name":"Microsoft.PowerShell.LocalAccounts","name":"Get-LocalGroup","source":"Microsoft.PowerShell.LocalAccounts","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.LocalAccounts\\Get-LocalUser","actual":{"module_name":"Microsoft.PowerShell.LocalAccounts","name":"Get-LocalUser","source":"Microsoft.PowerShell.LocalAccounts","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.LocalAccounts\\New-LocalUser","actual":{"module_name":"Microsoft.PowerShell.LocalAccounts","name":"New-LocalUser","source":"Microsoft.PowerShell.LocalAccounts","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll","command_type":"Cmdlet","assembly_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.LocalAccounts\\1.0.0.0\\Microsoft.Powershell.LocalAccounts.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Management\\Get-Service","actual":{"module_name":"Microsoft.PowerShell.Management","name":"Get-Service","source":"Microsoft.PowerShell.Management","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Management\\Microsoft.PowerShell.Management.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Management\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Management.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Management\\Set-Service","actual":{"module_name":"Microsoft.PowerShell.Management","name":"Set-Service","source":"Microsoft.PowerShell.Management","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Management\\Microsoft.PowerShell.Management.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Management\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Management.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Management\\Start-Service","actual":{"module_name":"Microsoft.PowerShell.Management","name":"Start-Service","source":"Microsoft.PowerShell.Management","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Management\\Microsoft.PowerShell.Management.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Management\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Management.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Management\\Stop-Service","actual":{"module_name":"Microsoft.PowerShell.Management","name":"Stop-Service","source":"Microsoft.PowerShell.Management","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Management\\Microsoft.PowerShell.Management.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Management\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Management.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Security\\Get-Acl","actual":{"module_name":"Microsoft.PowerShell.Security","name":"Get-Acl","source":"Microsoft.PowerShell.Security","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Security\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Security.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Security\\Get-AuthenticodeSignature","actual":{"module_name":"Microsoft.PowerShell.Security","name":"Get-AuthenticodeSignature","source":"Microsoft.PowerShell.Security","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Security\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Security.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Security\\Get-ExecutionPolicy","actual":{"module_name":"Microsoft.PowerShell.Security","name":"Get-ExecutionPolicy","source":"Microsoft.PowerShell.Security","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Security\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Security.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\Add-Type","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"Add-Type","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\ConvertFrom-Json","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"ConvertFrom-Json","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\ConvertTo-Json","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"ConvertTo-Json","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\Get-Variable","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"Get-Variable","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\New-Object","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"New-Object","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\Select-Object","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"Select-Object","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\Sort-Object","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"Sort-Object","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"Microsoft.PowerShell.Utility\\Start-Sleep","actual":{"module_name":"Microsoft.PowerShell.Utility","name":"Start-Sleep","source":"Microsoft.PowerShell.Utility","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\Microsoft.PowerShell.Utility\\Microsoft.PowerShell.Utility.psd1","command_type":"Cmdlet","assembly_path":"C:\\Windows\\Microsoft.Net\\assembly\\GAC_MSIL\\Microsoft.PowerShell.Commands.Utility\\v4.0_3.0.0.0__31bf3856ad364e35\\Microsoft.PowerShell.Commands.Utility.dll"},"selected":"","parent":null,"exported":null,"nested":[]},{"requested":"NetConnection\\Get-NetConnectionProfile","actual":{"module_name":"MSFT_NetConnectionProfile","name":"Get-NetConnectionProfile","source":"MSFT_NetConnectionProfile","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetConnection\\MSFT_NetConnectionProfile.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetConnection\\NetConnection.psd1","parent":{"name":"NetConnection","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetConnection\\NetConnection.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetConnectionProfile","source":"MSFT_NetConnectionProfile","module_name":"MSFT_NetConnectionProfile","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetConnection\\MSFT_NetConnectionProfile.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetConnection\\MSFT_NetConnectionProfile.cdxml","name":"MSFT_NetConnectionProfile"}]},{"requested":"NetSecurity\\Get-NetFirewallAddressFilter","actual":{"module_name":"NetFirewallAddressFilter.cmdletDefinition","name":"Get-NetFirewallAddressFilter","source":"NetFirewallAddressFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallAddressFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallAddressFilter","source":"NetFirewallAddressFilter.cmdletDefinition","module_name":"NetFirewallAddressFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallAddressFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallAddressFilter.cmdletDefinition.cdxml","name":"NetFirewallAddressFilter.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallApplicationFilter","actual":{"module_name":"NetFirewallApplicationFilter.cmdletDefinition","name":"Get-NetFirewallApplicationFilter","source":"NetFirewallApplicationFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallApplicationFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallApplicationFilter","source":"NetFirewallApplicationFilter.cmdletDefinition","module_name":"NetFirewallApplicationFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallApplicationFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallApplicationFilter.cmdletDefinition.cdxml","name":"NetFirewallApplicationFilter.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallInterfaceFilter","actual":{"module_name":"NetFirewallInterfaceFilter.cmdletDefinition","name":"Get-NetFirewallInterfaceFilter","source":"NetFirewallInterfaceFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallInterfaceFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallInterfaceFilter","source":"NetFirewallInterfaceFilter.cmdletDefinition","module_name":"NetFirewallInterfaceFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallInterfaceFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallInterfaceFilter.cmdletDefinition.cdxml","name":"NetFirewallInterfaceFilter.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallPortFilter","actual":{"module_name":"NetFirewallPortFilter.cmdletDefinition","name":"Get-NetFirewallPortFilter","source":"NetFirewallPortFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallPortFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallPortFilter","source":"NetFirewallPortFilter.cmdletDefinition","module_name":"NetFirewallPortFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallPortFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallPortFilter.cmdletDefinition.cdxml","name":"NetFirewallPortFilter.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallProfile","actual":{"module_name":"NetFirewallProfile.cmdletDefinition","name":"Get-NetFirewallProfile","source":"NetFirewallProfile.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallProfile.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallProfile","source":"NetFirewallProfile.cmdletDefinition","module_name":"NetFirewallProfile.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallProfile.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallProfile.cmdletDefinition.cdxml","name":"NetFirewallProfile.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallRule","actual":{"module_name":"NetFirewallRule.cmdletDefinition","name":"Get-NetFirewallRule","source":"NetFirewallRule.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallRule","source":"NetFirewallRule.cmdletDefinition","module_name":"NetFirewallRule.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","name":"NetFirewallRule.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallSecurityFilter","actual":{"module_name":"NetFirewallSecurityFilter.cmdletDefinition","name":"Get-NetFirewallSecurityFilter","source":"NetFirewallSecurityFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallSecurityFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallSecurityFilter","source":"NetFirewallSecurityFilter.cmdletDefinition","module_name":"NetFirewallSecurityFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallSecurityFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallSecurityFilter.cmdletDefinition.cdxml","name":"NetFirewallSecurityFilter.cmdletDefinition"}]},{"requested":"NetSecurity\\Get-NetFirewallServiceFilter","actual":{"module_name":"NetFirewallServiceFilter.cmdletDefinition","name":"Get-NetFirewallServiceFilter","source":"NetFirewallServiceFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallServiceFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetFirewallServiceFilter","source":"NetFirewallServiceFilter.cmdletDefinition","module_name":"NetFirewallServiceFilter.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallServiceFilter.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallServiceFilter.cmdletDefinition.cdxml","name":"NetFirewallServiceFilter.cmdletDefinition"}]},{"requested":"NetSecurity\\New-NetFirewallRule","actual":{"module_name":"NetFirewallRule.cmdletDefinition","name":"New-NetFirewallRule","source":"NetFirewallRule.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"New-NetFirewallRule","source":"NetFirewallRule.cmdletDefinition","module_name":"NetFirewallRule.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","name":"NetFirewallRule.cmdletDefinition"}]},{"requested":"NetSecurity\\Set-NetFirewallProfile","actual":{"module_name":"NetFirewallProfile.cmdletDefinition","name":"Set-NetFirewallProfile","source":"NetFirewallProfile.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallProfile.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Set-NetFirewallProfile","source":"NetFirewallProfile.cmdletDefinition","module_name":"NetFirewallProfile.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallProfile.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallProfile.cmdletDefinition.cdxml","name":"NetFirewallProfile.cmdletDefinition"}]},{"requested":"NetSecurity\\Set-NetFirewallRule","actual":{"module_name":"NetFirewallRule.cmdletDefinition","name":"Set-NetFirewallRule","source":"NetFirewallRule.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","parent":{"name":"NetSecurity","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetSecurity.psd1","module_type":"Manifest"},"exported":{"name":"Set-NetFirewallRule","source":"NetFirewallRule.cmdletDefinition","module_name":"NetFirewallRule.cmdletDefinition","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetSecurity\\NetFirewallRule.cmdletDefinition.cdxml","name":"NetFirewallRule.cmdletDefinition"}]},{"requested":"NetTCPIP\\Get-NetIPAddress","actual":{"module_name":"MSFT_NetIPAddress","name":"Get-NetIPAddress","source":"MSFT_NetIPAddress","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetIPAddress.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\NetTCPIP.psd1","parent":{"name":"NetTCPIP","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\NetTCPIP.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetIPAddress","source":"MSFT_NetIPAddress","module_name":"MSFT_NetIPAddress","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetIPAddress.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetIPAddress.cdxml","name":"MSFT_NetIPAddress"}]},{"requested":"NetTCPIP\\Get-NetIPInterface","actual":{"module_name":"MSFT_NetIPInterface","name":"Get-NetIPInterface","source":"MSFT_NetIPInterface","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetIPInterface.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\NetTCPIP.psd1","parent":{"name":"NetTCPIP","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\NetTCPIP.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetIPInterface","source":"MSFT_NetIPInterface","module_name":"MSFT_NetIPInterface","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetIPInterface.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetIPInterface.cdxml","name":"MSFT_NetIPInterface"}]},{"requested":"NetTCPIP\\Get-NetTCPConnection","actual":{"module_name":"MSFT_NetTCPConnection","name":"Get-NetTCPConnection","source":"MSFT_NetTCPConnection","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetTCPConnection.cdxml","command_type":"Function","assembly_path":null},"selected":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\NetTCPIP.psd1","parent":{"name":"NetTCPIP","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\NetTCPIP.psd1","module_type":"Manifest"},"exported":{"name":"Get-NetTCPConnection","source":"MSFT_NetTCPConnection","module_name":"MSFT_NetTCPConnection","module_path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetTCPConnection.cdxml","command_type":"Function","assembly_path":null},"nested":[{"module_type":"Cim","path":"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules\\NetTCPIP\\MSFT_NetTCPConnection.cdxml","name":"MSFT_NetTCPConnection"}]}]
'@|ConvertFrom-Json
if(@($nativeQualifiedFixture).Count -ne 43){throw 'NATIVE_43_FIXTURE_COUNT'}
$delegated=0;$fixtureForNegative=$null
foreach($fixture in $nativeQualifiedFixture){
 $classification=Assert-R51QualifiedCommandMetadata $fixture.requested $fixture.actual $fixture.selected $fixture.parent $fixture.exported @($fixture.nested)
 if($classification -ceq 'CDXML_DIRECT_EXPORT'){$delegated++;if($null -eq $fixtureForNegative){$fixtureForNegative=$fixture}}
}
if($delegated -ne 15){throw 'NATIVE_15_DELEGATED_FIXTURE_COUNT'};$pass++
function CopyQualifiedFixture {return ($fixtureForNegative|ConvertTo-Json -Depth 10 -Compress|ConvertFrom-Json)}
$f=CopyQualifiedFixture;$f.parent.name='OtherParent'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_PARENT_MANIFEST_NOT_SELECTED'
$f=CopyQualifiedFixture;$f.parent.path=$f.parent.path+'.other'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_PARENT_MANIFEST_NOT_SELECTED'
$f=CopyQualifiedFixture;$f.exported.source='OtherExport'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'COMMAND_EXPORT_METADATA_MISMATCH_source'
$f=CopyQualifiedFixture;$f.actual.name='OtherCommand'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_COMMAND_NAME_OR_TYPE_UNKNOWN'
$f=CopyQualifiedFixture;$badPath='C:\Windows\System32\WindowsPowerShell\v1.0\Modules\OtherParent\'+[IO.Path]::GetFileName($f.actual.module_path)
$f.actual.module_path=$badPath;$f.exported.module_path=$badPath;$f.nested[0].path=$badPath
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_CDXML_NOT_DIRECT_PARENT_LEAF'
$f=CopyQualifiedFixture;$f.actual.command_type='Cmdlet'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_COMMAND_DELEGATION_NOT_FIXED'
$f=CopyQualifiedFixture;$f.nested[0].module_type='Script'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_CDXML_NESTED_MODULE_NOT_EXACT'
$f=CopyQualifiedFixture;$f.nested[0].name='OtherNested'
Denied {Assert-R51QualifiedCommandMetadata $f.requested $f.actual $f.selected $f.parent $f.exported @($f.nested)} 'QUALIFIED_CDXML_NESTED_MODULE_NOT_EXACT'
if($pass -ne 101 -or $compiled -ne 3 -or $names.Count -ne 10 -or $resolvedTypes -le 0){throw 'EXPECTED_TEST_COUNTS'}
@{schema='qf.r51.windows-ps51-source-contract-test.v2';passed=$pass;script_parse_count=$names.Count;
    ps_version=$PSVersionTable.PSVersion.ToString();os_version=[Environment]::OSVersion.Version.ToString();
    is64bit=[Environment]::Is64BitProcess;opt='NOT_APPLICABLE_PS51';source_inputs=$sourceInputs;
    embedded_csharp_compile_count=$compiled;resolved_type_literal_count=$resolvedTypes;
    native_qualified_fixture_rows=43;native_qualified_fixture_cdxml_rows=15;system_module_roots=$actualRoots;imported_module_sources=$loadedModuleRows;qualified_command_origins=$qualifiedOrigins;system_module_selections=$script:R51ResolvedSystemModules;qualified_system_command_count=$qualifiedNames.Count;dism_scratch_parameter_metadata='PRESENT_NO_OPERATION_INVOKED';
    manifest_sha256=$manifestDigest;source_binding='MATCHED_BEFORE_PARSE_SAME_CAPTURED_BYTES';
    test_path_scope='PARSER_CSHARP_COMPILE_PURE_PREDICATES_AND_SDDL';
    installer_service_account_firewall_or_signer_entry_calls='NONE_BY_SOURCE_CONSTRUCTION_NOT_INSTRUMENTED';
    ssh_acl_firewall_actual_expiry_native_acceptance='NOT_RUN'}|ConvertTo-Json -Depth 8 -Compress
}finally{foreach($stream in $sourceHandles){$stream.Dispose()}}
