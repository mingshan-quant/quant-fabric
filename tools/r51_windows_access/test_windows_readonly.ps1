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
# Diagnostic cut: collect every fixed qualified command before any Source
# assertion. Get-Command metadata is read only; no resolved command is invoked.
$qualifiedResolution=@{}
$qualifiedDiagnosticRows=@()
foreach($command in @($qualifiedNames.Keys|Sort-Object)){
 $resolutionError=$null;$resolved=@()
 try{$resolved=@(Microsoft.PowerShell.Core\Get-Command -Name $command -ErrorAction Stop)}catch{
  $resolutionError=@{id=$_.FullyQualifiedErrorId;message=$_.Exception.Message}
 }
 $qualifiedResolution[$command]=@{resolved=$resolved;error=$resolutionError}
 $returned=@()
 foreach($actual in $resolved){
  $modulePath=$null;$assemblyPath=$null
  if($null -ne $actual.Module){$modulePath=$actual.Module.Path}
  $implementing=$actual.PSObject.Properties['ImplementingType']
  if($null -ne $implementing -and $null -ne $implementing.Value){$assemblyPath=$implementing.Value.Assembly.Location}
  $returned+=@{name=$actual.Name;source=$actual.Source;module_name=$actual.ModuleName;module_path=$modulePath;
   command_type=[string]$actual.CommandType;assembly_path=$assemblyPath}
 }
 # Exact requested module export metadata is included to diagnose composite
 # CDXML exports without accepting a different Source or changing any gate.
 $requestedModules=@();$leaf=$command.Split([char]92)[1]
 foreach($requested in @(Microsoft.PowerShell.Core\Get-Module -Name $qualifiedNames[$command])){
  $exported=$null
  if($requested.ExportedCommands.ContainsKey($leaf)){
   $e=$requested.ExportedCommands[$leaf];$ep=$null
   if($null -ne $e.Module){$ep=$e.Module.Path}
   $exported=@{name=$e.Name;source=$e.Source;module_name=$e.ModuleName;module_path=$ep;
    command_type=[string]$e.CommandType;reference_matches_returned=@($resolved|ForEach-Object {[object]::ReferenceEquals($_,$e)})}
  }
  $nested=@($requested.NestedModules|ForEach-Object {@{name=$_.Name;path=$_.Path;module_type=[string]$_.ModuleType}})
  $requestedModules+=@{name=$requested.Name;path=$requested.Path;module_type=[string]$requested.ModuleType;
    exported_command=$exported;nested_modules=$nested}
 }
 $qualifiedDiagnosticRows+=@{requested=$command;expected_source=$qualifiedNames[$command];returned_count=$resolved.Count;
  returned=$returned;resolution_error=$resolutionError;requested_modules=$requestedModules}
}
[Console]::Out.WriteLine('R51_QUALIFIED_COMMAND_ORIGINS='+($qualifiedDiagnosticRows|ConvertTo-Json -Depth 10 -Compress))
# Retain the original rejection after the complete actual metadata was emitted.
foreach($command in @($qualifiedNames.Keys|Sort-Object)){
 $item=$qualifiedResolution[$command]
 if($null -ne $item.error){throw ('QUALIFIED_COMMAND_RESOLUTION_FAILED_'+$command+':'+$item.error.id)}
 $resolved=@($item.resolved)
 if($resolved.Count -ne 1 -or $resolved[0].Source -ine $qualifiedNames[$command]){throw ('QUALIFIED_COMMAND_SOURCE_MISMATCH_'+$command)}
 $actual=$resolved[0];$modulePath=$null;$assemblyPath=$null
 if($null -ne $actual.Module){$modulePath=$actual.Module.Path}
 $implementing=$actual.PSObject.Properties['ImplementingType']
 if($null -ne $implementing -and $null -ne $implementing.Value){$assemblyPath=$implementing.Value.Assembly.Location}
 $qualifiedOrigins+=@{name=$command;source=$actual.Source;module_name=$actual.ModuleName;module_path=$modulePath;
   command_type=[string]$actual.CommandType;assembly_path=$assemblyPath}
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
if($pass -ne 92 -or $compiled -ne 3 -or $names.Count -ne 10 -or $resolvedTypes -le 0){throw 'EXPECTED_TEST_COUNTS'}
@{schema='qf.r51.windows-ps51-source-contract-test.v2';passed=$pass;script_parse_count=$names.Count;
    ps_version=$PSVersionTable.PSVersion.ToString();os_version=[Environment]::OSVersion.Version.ToString();
    is64bit=[Environment]::Is64BitProcess;opt='NOT_APPLICABLE_PS51';source_inputs=$sourceInputs;
    embedded_csharp_compile_count=$compiled;resolved_type_literal_count=$resolvedTypes;
    system_module_roots=$actualRoots;imported_module_sources=$loadedModuleRows;qualified_command_origins=$qualifiedOrigins;system_module_selections=$script:R51ResolvedSystemModules;qualified_system_command_count=$qualifiedNames.Count;dism_scratch_parameter_metadata='PRESENT_NO_OPERATION_INVOKED';
    manifest_sha256=$manifestDigest;source_binding='MATCHED_BEFORE_PARSE_SAME_CAPTURED_BYTES';
    test_path_scope='PARSER_CSHARP_COMPILE_PURE_PREDICATES_AND_SDDL';
    installer_service_account_firewall_or_signer_entry_calls='NONE_BY_SOURCE_CONSTRUCTION_NOT_INSTRUMENTED';
    ssh_acl_firewall_actual_expiry_native_acceptance='NOT_RUN'}|ConvertTo-Json -Depth 8 -Compress
}finally{foreach($stream in $sourceHandles){$stream.Dispose()}}
