# Source-only candidate. Execute only captured fixed-SHA bytes in an elevated
# Windows PowerShell5.1 console. Never execute directly from writable D: stage.
[CmdletBinding()]
param([ValidateSet('Inspect','Apply','Recover')][string]$Mode='Inspect',[byte[]]$InstallerBytes)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
$Root='C:\ProgramData\QuantFabricR51'
$Stage='D:\qf_thin\handoff\r51-windows-access-r2m1'
$OriginalSid='S-1-5-21-1699619911-1929483567-3757661427-1001'
$Mini='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIH+Sc5pAjg99chhYdzckU19VEuna35URFgZENxJS5r9p'
$MiniFp='SHA256:So8U6mn/FbvXHdjHu2ixkXhdNXtAzQ0y5LVv4GRNsDI'
$Sshd='C:\Windows\System32\OpenSSH\sshd.exe'
$Keygen='C:\Windows\System32\OpenSSH\ssh-keygen.exe'
$Config='C:\ProgramData\ssh\sshd_config'
$WrapperPin='2cbf95fa50e74b2f7c23b57f466231594348c63bb2f3011c12890773038477a2'
$ConfigPin='b53b1882dc8ac834cab770d4476a3e320cb90f810539693c6f537e11710e8511'
$script:R=$null
$script:ReceiptPin=$null
$script:Lock=$null
$script:DirHandle=$null
$script:NetworkChangesBegun=$false
$global:R51BootstrapExitCode=0
$env:PATH='C:\Windows\System32'
$env:SystemRoot='C:\Windows';$env:WINDIR='C:\Windows';$env:ProgramData='C:\ProgramData'
$env:ComSpec='C:\Windows\System32\cmd.exe'
[Environment]::CurrentDirectory='C:\Windows\System32'
$env:PSModulePath=$PSHOME+'\Modules'
$PSModuleAutoLoadingPreference='None'
if($PSVersionTable.PSVersion.Major -ne 5 -or -not [Environment]::Is64BitProcess -or $PSHOME -ine 'C:\Windows\System32\WindowsPowerShell\v1.0'){throw 'WINDOWS_PS51_X64_REQUIRED'}
if(-not (@([Environment]::GetCommandLineArgs()) -icontains '-NoProfile') -or
   -not (@([Environment]::GetCommandLineArgs()) -icontains '-NonInteractive')){throw 'CLEAN_NONINTERACTIVE_NOPROFILE_PROCESS_REQUIRED'}
foreach($m in @(Microsoft.PowerShell.Core\Get-Module -All)){
 $path=[IO.Path]::GetFullPath([string]$m.Path)
 if(-not ($path.StartsWith($PSHOME+'\Modules\',[StringComparison]::OrdinalIgnoreCase) -or
   $path.StartsWith('C:\Program Files\WindowsPowerShell\Modules\',[StringComparison]::OrdinalIgnoreCase))){throw 'LOADED_MODULE_OUTSIDE_SYSTEM_ROOT'}
}
$resolverPath=$(if([IO.File]::Exists($Root+'\system_module_resolver.ps1')){$Root+'\system_module_resolver.ps1'}else{$Stage+'\system_module_resolver.ps1'})
$resolverFile=[IO.File]::Open($resolverPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
try{
 if($resolverFile.Length -le 0 -or $resolverFile.Length -gt 20000){throw 'RESOLVER_SOURCE_BOUND'}
 $resolverRaw=[Array]::CreateInstance([byte],[int]$resolverFile.Length);$resolverOffset=0
 while($resolverOffset -lt $resolverRaw.Length){$n=$resolverFile.Read($resolverRaw,$resolverOffset,$resolverRaw.Length-$resolverOffset);if($n -le 0){throw 'RESOLVER_SOURCE_SHORT'};$resolverOffset+=$n}
}finally{$resolverFile.Dispose()}
$resolverHash=[Security.Cryptography.SHA256]::Create()
try{$resolverDigest=([BitConverter]::ToString($resolverHash.ComputeHash($resolverRaw))).Replace('-','').ToLowerInvariant()}finally{$resolverHash.Dispose()}
if($resolverDigest -cne '2f4d2fbf53398919f0e8c0eca4dc6c9f7388346dcb35cb68085a2f489e8e3cdc'){throw 'FIXED_SYSTEM_RESOLVER_CHANGED'}
. ([scriptblock]::Create(([Text.UTF8Encoding]::new($false,$true)).GetString($resolverRaw)))
foreach($name in @('Assert-R51SystemSourcePath','Read-R51SystemManifest','Select-R51SystemModuleCandidate','Resolve-R51SystemModuleManifest')){
 if($null -ne $ExecutionContext.SessionState.InvokeCommand.GetCommand($name,[Management.Automation.CommandTypes]::Alias)){throw 'SYSTEM_RESOLVER_ALIAS_SHADOW'}
}
foreach($module in @('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management','Microsoft.PowerShell.Security',
 'CimCmdlets','NetSecurity','NetTCPIP','NetConnection','Microsoft.PowerShell.LocalAccounts','Dism')){
 Microsoft.PowerShell.Core\Import-Module (Resolve-R51SystemModuleManifest $module) -Force
}
foreach($m in @(Microsoft.PowerShell.Core\Get-Module -All)){
 $path=[IO.Path]::GetFullPath([string]$m.Path)
 if(-not ($path.StartsWith($PSHOME+'\Modules\',[StringComparison]::OrdinalIgnoreCase) -or
   $path.StartsWith('C:\Program Files\WindowsPowerShell\Modules\',[StringComparison]::OrdinalIgnoreCase))){throw 'LOADED_MODULE_OUTSIDE_SYSTEM_ROOT'}
}
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function Need([bool]$ok,[string]$why){if(-not $ok){throw $why}}
function Stamp {return [datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')}
function Hash([byte[]]$raw){$h=[Security.Cryptography.SHA256]::Create();try{
    return ([BitConverter]::ToString($h.ComputeHash($raw))).Replace('-','').ToLowerInvariant()
}finally{$h.Dispose()}}
function Plain([string]$path){
    if([IO.Directory]::Exists($path)){$p=[IO.FileSystemInfo]([IO.DirectoryInfo]::new($path))}
    else{$p=[IO.FileSystemInfo]([IO.FileInfo]::new($path))}
    while($null -ne $p){
        Need ($p.Exists -and (($p.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0)) 'PATH_REPARSE_OR_UNKNOWN'
        if($p -is [IO.DirectoryInfo]){$p=$p.Parent}else{$p=$p.Directory}
    }
}
function ReadBytes([string]$path,[int]$cap){
    Plain $path
    $s=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{Need ($s.Length -le $cap) 'READ_BOUND';$b=Microsoft.PowerShell.Utility\New-Object byte[] ([int]$s.Length);$o=0
        while($o -lt $b.Length){$n=$s.Read($b,$o,$b.Length-$o);Need ($n -gt 0) 'READ_SHORT';$o+=$n}
        Plain $path;return ,$b
    }finally{$s.Dispose()}
}
function Trusted([string]$path,[bool]$dir){
    Plain $path
    if($dir){$a=[IO.Directory]::GetAccessControl($path)}else{$a=[IO.File]::GetAccessControl($path)}
    $ids=@('S-1-5-18','S-1-5-32-544')
    Need ($ids -contains $a.GetOwner([Security.Principal.SecurityIdentifier]).Value) 'CONTROL_OWNER_UNKNOWN'
    $w=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor
       [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
       [Security.AccessControl.FileSystemRights]::TakeOwnership
    foreach($ace in $a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if($ace.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
           (($ace.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) -and
           (($ace.FileSystemRights -band $w) -ne 0)){
            Need ($ids -contains $ace.IdentityReference.Value) 'CONTROL_WRITABLE_BY_OTHER'
        }
    }
}
function TrustedScratch([string]$path){
    Trusted $path $true
    $a=[IO.Directory]::GetAccessControl($path)
    Need $a.AreAccessRulesProtected 'SCRATCH_ACL_INHERITANCE_UNKNOWN'
    foreach($ace in $a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        # Include InheritOnly: compiler-created .cs/.dll children must not inherit
        # a non-admin writer even when that ACE does not apply to this directory.
        if($ace.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow){
            Need ($ace.IdentityReference.Value -in @('S-1-5-18','S-1-5-32-544')) 'SCRATCH_NONROOT_INHERITED_ACCESS'
        }
    }
}
function TrustedControlParent([string]$path){
    Plain $path
    $a=[IO.Directory]::GetAccessControl($path)
    $w=[Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor
       [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership
    foreach($ace in $a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if($ace.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
           (($ace.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) -and
           (($ace.FileSystemRights -band $w) -ne 0)){
            Need ($ace.IdentityReference.Value -in @('S-1-5-18','S-1-5-32-544')) 'CONTROL_PARENT_CAN_REPLACE_CHILD'
        }
    }
}
function ControlAcl([bool]$dir,[string[]]$readers){
    if($dir){$a=[Security.AccessControl.DirectorySecurity]::new()}else{$a=[Security.AccessControl.FileSecurity]::new()}
    $a.SetAccessRuleProtection($true,$false)
    $a.SetOwner([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))
    $flags=[Security.AccessControl.InheritanceFlags]::None
    if($dir){$flags=[Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit}
    foreach($sid in @('S-1-5-18','S-1-5-32-544')){
        $a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($sid),[Security.AccessControl.FileSystemRights]::FullControl,
            $flags,[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow))
    }
    foreach($sid in $readers){
        $a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($sid),[Security.AccessControl.FileSystemRights]::ReadAndExecute,
            $flags,[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow))
    }
    return $a
}
function SetControl([string]$path,[bool]$dir){
    $readers=@($OriginalSid)
    if($null -ne $script:R -and $script:R.account_sid){$readers+=$script:R.account_sid}
    $a=ControlAcl $dir $readers
    if($dir){[IO.Directory]::SetAccessControl($path,$a)}else{[IO.File]::SetAccessControl($path,$a)}
    Trusted $path $dir
}
function SetHostPrivate([string]$path){
    Plain $path
    [IO.File]::SetAccessControl($path,(ControlAcl $false @()))
    Trusted $path $false
}
function SshDirectoryReaders {
    $path='C:\ProgramData\ssh';Trusted $path $true
    $a=[IO.Directory]::GetAccessControl($path)
    foreach($sid in @($OriginalSid,$script:R.account_sid)){
        $a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($sid),[Security.AccessControl.FileSystemRights]::ReadAndExecute,
            [Security.AccessControl.InheritanceFlags]::None,[Security.AccessControl.PropagationFlags]::None,
            [Security.AccessControl.AccessControlType]::Allow))
    };[IO.Directory]::SetAccessControl($path,$a)
}
function WriteControl([string]$path,[byte[]]$raw,[bool]$replace){
    Need ($raw.Length -le 524288) 'CONTROL_WRITE_BOUND'
    Need ([IO.Path]::GetDirectoryName($path) -in @($Root,'C:\ProgramData\ssh')) 'CONTROL_WRITE_PATH'
    $tmp=[IO.Path]::GetDirectoryName($path)+'\.r51-'+[guid]::NewGuid().ToString('N')+'.tmp'
    $s=[IO.FileStream]::new($tmp,[IO.FileMode]::CreateNew,[Security.AccessControl.FileSystemRights]::Write,
        [IO.FileShare]::None,4096,[IO.FileOptions]::WriteThrough,(ControlAcl $false @($OriginalSid)))
    try{$s.Write($raw,0,$raw.Length);$s.Flush($true)}finally{$s.Dispose()}
    SetControl $tmp $false
    if([IO.File]::Exists($path)){
        Need $replace 'CONTROL_EXISTS_DO_NOT_OVERWRITE';Trusted $path $false
        [IO.File]::Replace($tmp,$path,$null)
    }else{[IO.File]::Move($tmp,$path)}
    SetControl $path $false
    Need ((Hash (ReadBytes $path 524288)) -ceq (Hash $raw)) 'CONTROL_WRITE_READBACK_UNKNOWN'
}
function SaveReceipt {
    $p=$Root+'\install-receipt.json'
    if($script:ReceiptPin){
        Need ((Hash (ReadBytes $p 524288)) -ceq $script:ReceiptPin) 'RECEIPT_CAS_CHANGED'
    }else{Need (-not [IO.File]::Exists($p)) 'RECEIPT_ALREADY_EXISTS'}
    $script:R.updated_at=Stamp
    $raw=[Text.Encoding]::UTF8.GetBytes(($script:R|Microsoft.PowerShell.Utility\ConvertTo-Json -Depth 12 -Compress))
    WriteControl $p $raw $true
    $script:ReceiptPin=Hash $raw
}
function ToHash($v){
    if($null -eq $v){return $null}
    if($v -is [Management.Automation.PSCustomObject]){
        $h=@{};foreach($p in $v.PSObject.Properties){$h[$p.Name]=ToHash $p.Value};return ,$h
    }
    if($v -is [Collections.IEnumerable] -and $v -isnot [string] -and $v -isnot [Collections.IDictionary]){
        $a=@();foreach($x in $v){$a+=,(ToHash $x)};return ,$a
    }
    return $v
}
function User {
    try{return Microsoft.PowerShell.LocalAccounts\Get-LocalUser -Name 'qfmigrate' -ErrorAction Stop}
    catch{if($_.Exception.GetType().Name -eq 'UserNotFoundException'){return $null};throw}
}
function Service {
    $a=@(CimCmdlets\Get-CimInstance Win32_Service -Filter "Name='sshd'" -OperationTimeoutSec 5)
    Need ($a.Count -le 1) 'SERVICE_NON_UNIQUE'
    if($a.Count){return $a[0]};return $null
}
function ShellBaseline {
    $k=[Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SOFTWARE\OpenSSH',$false)
    if($null -eq $k){return}
    try{
        Need ($null -eq $k.GetValue('DefaultShell',$null) -and
            $null -eq $k.GetValue('DefaultShellCommandOption',$null)) 'DEFAULT_SHELL_CHANGED_REQUIRES_REVIEW'
    }finally{$k.Dispose()}
}
function Network {
    $p=@(NetConnection\Get-NetConnectionProfile)
    Need ($p.Count -eq 1 -and $p[0].InterfaceAlias -ceq 'WLAN' -and
        $p[0].InterfaceIndex -eq 3 -and [string]$p[0].NetworkCategory -ceq 'Public') 'ACTIVE_NETWORK_SCOPE_CHANGED'
    $ip=@(NetTCPIP\Get-NetIPAddress -InterfaceIndex 3 -AddressFamily IPv4|Microsoft.PowerShell.Core\Where-Object IPAddress -eq '192.168.1.4')
    Need ($ip.Count -eq 1 -and $ip[0].PrefixLength -eq 24) 'WINDOWS_LAN_CHANGED'
    $link=@(NetTCPIP\Get-NetIPInterface -InterfaceIndex 3 -AddressFamily IPv4)
    Need ($link.Count -eq 1 -and [string]$link[0].WeakHostReceive -ceq 'Disabled') 'WEAK_HOST_RECEIVE_OR_UNKNOWN'
}
function Profile {
    $a=@(NetSecurity\Get-NetFirewallProfile -PolicyStore ActiveStore -Name Public)
    Need ($a.Count -eq 1) 'PUBLIC_PROFILE_UNKNOWN'
    return $a[0]
}
function RequireLocalRulePolicy($profile){
    $local=$profile.PSObject.Properties['AllowLocalFirewallRules']
    Need ($null -ne $local -and [string]$local.Value -ceq 'True') 'ACTIVE_LOCAL_FIREWALL_RULE_POLICY_NOT_TRUE'
}
function AssertNativeRuleStatus($rule,$profile){
    $native=$rule.CimInstanceProperties['EnforcementStatus']
    Need ($null -ne $native -and $native.Value -is [uint16[]]) 'OWN_RULE_NATIVE_STATUS_TYPE_UNKNOWN'
    $values=$native.Value
    Need ($values.Length -gt 0 -and $values.Length -le 20 -and
        @($values|Microsoft.PowerShell.Core\Where-Object {$_ -gt 19}).Count -eq 0 -and
        ($values -contains 1) -and [string]$rule.PrimaryStatus -ceq 'OK') 'OWN_RULE_NOT_FULLY_ENFORCED'
    RequireLocalRulePolicy $profile
    Need ([string]$profile.Enabled -ceq 'True') 'ACTIVE_PUBLIC_FIREWALL_NOT_ENABLED'
}
function PortCould22($values){
    foreach($value in @($values)){
        $x=[string]$value
        if($x -eq 'Any' -or $x -eq '22'){return $true}
        if($x -match '^([0-9]+)-([0-9]+)$'){
            if([int]$Matches[1] -le 22 -and [int]$Matches[2] -ge 22){return $true};continue
        }
        if($x -notmatch '^[0-9]+$'){return $true}
    };return $false
}
function MatchingAllows {
    $all=@(NetSecurity\Get-NetFirewallRule -PolicyStore ActiveStore -Enabled True -Direction Inbound -Action Allow)
    Need ($all.Count -le 2048) 'FIREWALL_RULE_BOUND'
    $out=@()
    foreach($r in $all){
        if([string]$r.Profile -notmatch 'Any|Public'){continue}
        $p=@($r|NetSecurity\Get-NetFirewallPortFilter);$a=@($r|NetSecurity\Get-NetFirewallApplicationFilter);$s=@($r|NetSecurity\Get-NetFirewallServiceFilter)
        Need ($p.Count -eq 1 -and $a.Count -eq 1 -and $s.Count -eq 1) 'FIREWALL_FILTER_UNKNOWN'
        if([string]$p[0].Protocol -notin @('TCP','6','Any','256') -or -not (PortCould22 $p[0].LocalPort)){continue}
        $program=[Environment]::ExpandEnvironmentVariables([string]$a[0].Program)
        if($program -notin @('Any',$Sshd) -and $program -notmatch '[*?]' -and $program -notmatch 'sshd[.]exe$'){continue}
        if([string]$s[0].Service -notin @('Any','sshd')){continue}
        $security=@($r|NetSecurity\Get-NetFirewallSecurityFilter)
        Need ($security.Count -eq 1 -and $null -ne $security[0].OverrideBlockRules) 'FIREWALL_SECURITY_FILTER_UNKNOWN'
        Need ([string]$security[0].OverrideBlockRules -ceq 'False') 'AUTHENTICATED_BYPASS_REQUIRES_SEPARATE_REVIEW'
        $out+=@{name=$r.Name;profile=[string]$r.Profile;program=$program;service=[string]$s[0].Service;
            protocol=[string]$p[0].Protocol;ports=@($p[0].LocalPort);override_block=$false}
    };return ,$out
}
function RuleName([string]$role){return 'QuantFabric-R51-'+$script:R.attempt+'-'+$role}
function Rule([string]$role){
    return @(NetSecurity\Get-NetFirewallRule -PolicyStore PersistentStore -Name (RuleName $role) -ErrorAction SilentlyContinue)
}
function NewRule([string]$role,[string]$action,[string[]]$remote,[bool]$scoped){
    Need ((Rule $role).Count -eq 0) 'OWN_RULE_EXISTS_UNKNOWN'
    $ruleArgs=@{Name=(RuleName $role);DisplayName=('QuantFabric R51 '+$role);Description=('R51 '+$script:R.attempt);
        Direction='Inbound';Action=$action;Enabled='True';Protocol='TCP';LocalPort=22;RemoteAddress=$remote;
        Profile='Public';Program=$Sshd;PolicyStore='PersistentStore'}
    if($role -ceq 'guard'){$ruleArgs.Program='Any'}
    if($scoped){$ruleArgs.Profile='Public';$ruleArgs.InterfaceAlias='WLAN';$ruleArgs.LocalAddress='192.168.1.4'}
    [void](NetSecurity\New-NetFirewallRule @ruleArgs)
}
function VerifyRule([string]$role,[string]$action,[string[]]$remote,[bool]$scoped){
    $a=@(NetSecurity\Get-NetFirewallRule -PolicyStore ActiveStore -Name (RuleName $role))
    Need ($a.Count -eq 1 -and [string]$a[0].Enabled -ceq 'True' -and [string]$a[0].Action -ceq $action -and
        $a[0].Description -ceq ('R51 '+$script:R.attempt)) 'OWN_RULE_NOT_EFFECTIVE'
    # PS adapted property is display strings (ProfileInactive/Enforced).
    # Actual Server26100 native evidence: the CIM property is UInt16[] [5,1].
    $native=$a[0].CimInstanceProperties['EnforcementStatus']
    Need ($null -ne $native -and $native.Value -is [uint16[]]) 'OWN_RULE_NATIVE_STATUS_TYPE_UNKNOWN'
    $values=$native.Value
    if(-not $script:R.ContainsKey('rule_native_readbacks')){$script:R.rule_native_readbacks=@{}}
    $script:R.rule_native_readbacks[$role]=@{primary=[string]$a[0].PrimaryStatus;
        native_enforcement=@($values);display_enforcement=@($a[0].EnforcementStatus)}
    AssertNativeRuleStatus $a[0] (Profile)

    $port=@($a[0]|NetSecurity\Get-NetFirewallPortFilter);$app=@($a[0]|NetSecurity\Get-NetFirewallApplicationFilter)
    $addr=@($a[0]|NetSecurity\Get-NetFirewallAddressFilter);$sec=@($a[0]|NetSecurity\Get-NetFirewallSecurityFilter)
    $program=$Sshd;if($role -ceq 'guard'){$program='Any'}
    Need ($port.Count -eq 1 -and [string]$port[0].Protocol -in @('TCP','6') -and
        (@($port[0].LocalPort) -join ',') -ceq '22' -and $app.Count -eq 1 -and
        [string]$app[0].Program -ieq $program -and $addr.Count -eq 1 -and $sec.Count -eq 1 -and
        [string]$sec[0].OverrideBlockRules -ceq 'False') 'OWN_RULE_FILTER_CHANGED'
    Need (((@($addr[0].RemoteAddress)|Microsoft.PowerShell.Utility\Sort-Object)-join ',') -ceq (($remote|Microsoft.PowerShell.Utility\Sort-Object)-join ',')) 'OWN_RULE_REMOTE_CHANGED'
    if($scoped){
        $i=@($a[0]|NetSecurity\Get-NetFirewallInterfaceFilter)
        Need ([string]$a[0].Profile -ceq 'Public' -and (@($addr[0].LocalAddress)-join ',') -ceq '192.168.1.4' -and
            $i.Count -eq 1 -and (@($i[0].InterfaceAlias)-join ',') -ceq 'WLAN') 'OWN_RULE_INTERFACE_CHANGED'
    }else{Need ([string]$a[0].Profile -ceq 'Public' -and (@($addr[0].LocalAddress)-join ',') -ceq 'Any') 'OWN_BLOCK_SCOPE_CHANGED'}
}
function Guard {
    $a=Rule 'guard'
    if($a.Count -eq 0){NewRule 'guard' 'Block' @('Any') $false}
    elseif($a.Count -eq 1 -and $a[0].Description -ceq ('R51 '+$script:R.attempt)){
        NetSecurity\Set-NetFirewallRule -InputObject $a[0] -Enabled True
    }else{throw 'GUARD_RULE_IDENTITY_UNKNOWN'}
    NetSecurity\Set-NetFirewallProfile -Name Public -Enabled True
    Need ([string](Profile).Enabled -ceq 'True') 'PUBLIC_ENABLE_UNKNOWN'
    VerifyRule 'guard' 'Block' @('Any') $false
}
function ServiceOwned {
    $s=Service
    if($null -eq $s){return $null}
    Need ($script:R.service_before_absent -eq $true -and $script:R.capability_started -eq $true -and
        [string]$s.PathName -in @('C:\Windows\System32\OpenSSH\sshd.exe','"C:\Windows\System32\OpenSSH\sshd.exe"') -and
        [string]$s.StartName -in @('LocalSystem','NT AUTHORITY\LocalSystem')) 'SERVICE_OWNERSHIP_UNKNOWN'
    return $s
}
function SaveWrapper([string]$phase,[string]$proofPin){
    $v=@{schema='qf.r51.windows-access-installed.v1';phase=$phase;attempt=$script:R.attempt;
        account_sid=$script:R.account_sid;original_user_sid=$OriginalSid;mini_fingerprint=$MiniFp;
        wrapper_sha256=$WrapperPin;config_sha256=$ConfigPin;host_public=$script:R.host_public;proof_sha256=$proofPin;
        access_started_at=$script:R.access_started_at;access_expires_at=$script:R.access_expires_at;
        counter_start=$script:R.counter_start;counter_end=$script:R.counter_end;boot_identity=$script:R.boot_identity}
    WriteControl ($Root+'\state.json') ([Text.Encoding]::UTF8.GetBytes(($v|Microsoft.PowerShell.Utility\ConvertTo-Json -Compress))) $true
}
function DenyProjectWrite([string]$path,[bool]$dir){
    Plain $path
    if($dir){$a=[IO.Directory]::GetAccessControl($path)}else{$a=[IO.File]::GetAccessControl($path)}
    $script:R.project_acl_before[$path]=$a.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::All)
    SaveReceipt
    $w=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor
        [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
        [Security.AccessControl.FileSystemRights]::TakeOwnership
    $flags=[Security.AccessControl.InheritanceFlags]::None
    if($dir){$flags=[Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit}
    $a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.SecurityIdentifier]::new($script:R.account_sid),$w,$flags,
        [Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Deny))
    if($dir){[IO.Directory]::SetAccessControl($path,$a)}else{[IO.File]::SetAccessControl($path,$a)}
    if($dir){$a=[IO.Directory]::GetAccessControl($path)}else{$a=[IO.File]::GetAccessControl($path)}
    $denies=@($a.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier])|Microsoft.PowerShell.Core\Where-Object {
        $_.IdentityReference.Value -ceq $script:R.account_sid -and
        $_.AccessControlType -eq [Security.AccessControl.AccessControlType]::Deny -and
        ($_.FileSystemRights -band $w) -eq $w -and $_.InheritanceFlags -eq $flags})
    Need ($denies.Count -eq 1) 'NEW_SID_WRITE_DENY_READBACK_UNKNOWN'
    $script:R.project_acl_after[$path]=$a.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::All)
    SaveReceipt
}
function ExportGateDirectory {
    $path=$Root+'\export-gates'
    Need (-not [IO.Directory]::Exists($path)) 'EXPORT_GATE_DIRECTORY_PREEXIST_UNKNOWN'
    $a=ControlAcl $true @()
    $a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.SecurityIdentifier]::new($script:R.account_sid),
        [Security.AccessControl.FileSystemRights]::Modify,
        ([Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit),
        [Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow))
    [void][IO.Directory]::CreateDirectory($path,$a)
}
function StopOnlyServicePermission {
    [void](ServiceOwned)
    $script:R.service_dacl_before=[R51Native]::ServiceDacl()
    SaveReceipt
    $after=[R51Native]::GrantStopOnly($script:R.account_sid)
    Need ($after -ceq [R51Native]::ServiceDacl()) 'SERVICE_DACL_READBACK_UNKNOWN'
    $script:R.service_dacl_after=$after;SaveReceipt
}
function Tool([string]$exe,[string]$arguments){
    $sig=Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $exe
    Need ($sig.Status -eq 'Valid' -and $sig.SignerCertificate.Subject -match 'O=Microsoft Corporation') 'SYSTEM_TOOL_SIGNATURE_UNKNOWN'
    $script:R.native_tool_unconfirmed=$true;SaveReceipt
    $v=[R51Native]::Run($exe,$arguments,15000,32768)
    $script:R.native_tool_unconfirmed=$false;SaveReceipt
    Need ($v[0] -ceq '0' -and [string]::IsNullOrEmpty($v[2])) 'SYSTEM_TOOL_FAILED'
    return [string]$v[1]
}
function Policy {
    [void](Tool $Sshd '-t -f C:\ProgramData\ssh\sshd_config')
    $text=Tool $Sshd '-T -f C:\ProgramData\ssh\sshd_config -C user=qfmigrate,host=windows,addr=192.168.1.42,laddr=192.168.1.4,lport=22'
    $expected=@{passwordauthentication='no';pubkeyauthentication='yes';authenticationmethods='publickey';
        allowtcpforwarding='no';allowagentforwarding='no';permittty='no';allowusers='qfmigrate@192.168.1.42';
        authorizedkeysfile='C:/ProgramData/QuantFabricR51/authorized_keys';
        hostkey='C:/ProgramData/QuantFabricR51/hostkeys/ssh_host_ed25519_key';
        hostkeyalgorithms='ssh-ed25519';listenaddress='192.168.1.4:22';maxsessions='1';maxauthtries='2'}
    $pairs=@{};foreach($line in ($text -split [char]10)){
        $line=$line.Trim();if(-not $line){continue};$a=$line -split ' ',2
        Need ($a.Count -eq 2) 'SSHD_EFFECTIVE_UNKNOWN';$pairs[$a[0]]=$a[1]
    }
    foreach($key in $expected.Keys){Need ($pairs.ContainsKey($key) -and $pairs[$key] -ceq $expected[$key]) ('SSHD_EFFECTIVE_'+$key)}
    $keyNames=@('pubkeyacceptedkeytypes','pubkeyacceptedalgorithms')|Microsoft.PowerShell.Core\Where-Object {$pairs.ContainsKey($_)}
    Need (@($keyNames).Count -eq 1 -and $pairs[@($keyNames)[0]] -ceq 'ssh-ed25519') 'SSHD_ACCEPTED_KEY_ALGORITHM_UNKNOWN'
    Need ($pairs.ContainsKey('forcecommand') -and $pairs.forcecommand -ceq
        'C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File C:/ProgramData/QuantFabricR51/read_only.ps1') 'SSHD_FORCECOMMAND_CHANGED'
    $script:R.effective_policy=$text;SaveReceipt
}
function RecoveryStep([string]$name,[scriptblock]$action,[Collections.IList]$errors){
    try{& $action}catch{[void]$errors.Add(@{step=$name;error=$_.Exception.GetType().FullName})}
}
function RecoverProject([bool]$normal){
    $errors=[Collections.ArrayList]::new()
    RecoveryStep 'close_state' {SaveWrapper 'CLOSED_RESTRICTED' ''} $errors
    RecoveryStep 'guard' {Guard} $errors
    RecoveryStep 'allow_disable' {
        $allow=Rule 'allow'
        Need ($allow.Count -le 1) 'ALLOW_NON_UNIQUE'
        if($allow.Count -eq 1){
            Need ($allow[0].Description -ceq ('R51 '+$script:R.attempt)) 'ALLOW_OWNER_UNKNOWN'
            NetSecurity\Set-NetFirewallRule -InputObject $allow[0] -Enabled False
        }
    } $errors
    # Each restriction is independent: an account/NSS error must not skip STOP.
    RecoveryStep 'service_stop' {
        $s=ServiceOwned
        if($null -ne $s){
            Microsoft.PowerShell.Management\Set-Service -Name sshd -StartupType Manual
            Microsoft.PowerShell.Management\Stop-Service -Name sshd -ErrorAction Stop
            (Microsoft.PowerShell.Management\Get-Service sshd).WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[timespan]::FromSeconds(10))
        }
    } $errors
    RecoveryStep 'account_disable' {
        $u=User
        if($null -ne $u){
            Need ($script:R.account_sid -and $u.SID.Value -ceq $script:R.account_sid) 'ACCOUNT_CREATED_WITHOUT_RECORDED_SID_UNKNOWN'
            Microsoft.PowerShell.LocalAccounts\Disable-LocalUser -SID $u.SID
            Need (-not (User).Enabled) 'ACCOUNT_DISABLE_UNKNOWN'
        }
    } $errors
    RecoveryStep 'listener_readback' {
        Need (@(NetTCPIP\Get-NetTCPConnection -State Listen|Microsoft.PowerShell.Core\Where-Object LocalPort -eq 22).Count -eq 0) 'PORT22_REMAINS_UNKNOWN'
    } $errors
    $script:R.recovery_step_errors=$errors.ToArray()
    $script:R.public_profile_retained_enabled=$true
    # No rollback to PublicDisabled; delayed/unknown operations meet restrictions.
    if($errors.Count -or -not $script:R.enable_completion_confirmed -or $script:R.native_tool_unconfirmed){
        $script:R.phase='UNKNOWN_RESTRICTIONS_RETAINED';$global:R51BootstrapExitCode=2
    }elseif($normal){$script:R.phase='CLOSED_RESTRICTED_PUBLIC_RETAINED'}
    else{$script:R.phase='RECOVERED_PROJECT_CLOSED_PUBLIC_RETAINED'}
    SaveReceipt
    RecoveryStep 'final_close_state' {SaveWrapper 'CLOSED_RESTRICTED' ''} $errors
    if($errors.Count -ne $script:R.recovery_step_errors.Count){
        $script:R.recovery_step_errors=$errors.ToArray()
        $script:R.phase='UNKNOWN_RESTRICTIONS_RETAINED';$global:R51BootstrapExitCode=2;SaveReceipt
    }
}
function Apply {
    Need (-not [IO.File]::Exists($Root+'\install-receipt.json')) 'EXISTING_RECEIPT_USE_INSPECT_OR_RECOVER'
    Network;ShellBaseline;[void](MatchingAllows)
    Need ([string]$ExecutionContext.SessionState.LanguageMode -ceq 'FullLanguage') 'LANGUAGE_POLICY_NOT_SUPPORTED_DO_NOT_BYPASS'
    $policy=@(Microsoft.PowerShell.Security\Get-ExecutionPolicy -List|Microsoft.PowerShell.Utility\Select-Object Scope,ExecutionPolicy)
    foreach($p in $policy){
        if([string]$p.Scope -in @('MachinePolicy','UserPolicy')){
            Need ([string]$p.ExecutionPolicy -notin @('AllSigned','Restricted')) 'EXPLICIT_SCRIPT_POLICY_REFUSES_UNSIGNED_WRAPPER'
        }
    }
    Need ($null -eq (User) -and $null -eq (Service)) 'PREEXISTING_ACCOUNT_OR_SERVICE'
    Need (@(NetTCPIP\Get-NetTCPConnection -State Listen|Microsoft.PowerShell.Core\Where-Object LocalPort -eq 22).Count -eq 0) 'PREEXISTING_PORT22'
    Need (-not [IO.File]::Exists($Config)) 'PREEXISTING_SSHD_CONFIG_REQUIRES_REVIEW'
    Need ((Hash (ReadBytes 'D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json' 3065)) -ceq
        '82596209d03b77f3e5e4a569ded156800dd81083d225eff70cf61cc604108152') 'PREFLIGHT_CHANGED'
    foreach($path in @('D:\qf_thin','D:\qf_thin\handoff','D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json')){
        Need ((Microsoft.PowerShell.Security\Get-Acl -LiteralPath $path).GetOwner([Security.Principal.SecurityIdentifier]).Value -ceq $OriginalSid) 'ORIGINAL_PROJECT_OWNER_CHANGED'
    }
    $wrapper=ReadBytes ($Stage+'\read_only.ps1') 32768;$configBytes=ReadBytes ($Stage+'\sshd_config.candidate') 8192
    Need ((Hash $wrapper) -ceq $WrapperPin -and (Hash $configBytes) -ceq $ConfigPin) 'PAYLOAD_SOURCE_CHANGED'
    $before=Profile;RequireLocalRulePolicy $before
    $script:R=@{schema='qf.r51.windows-bootstrap-receipt.v1';attempt=[guid]::NewGuid().ToString('N');
        phase='PRECHECKED';created_at=(Stamp);updated_at=(Stamp);original_user_sid=$OriginalSid;account_sid='';
        service_before_absent=$true;capability_started=$false;enable_completion_confirmed=$true;native_tool_unconfirmed=$false;
        public_before=@{enabled=[string]$before.Enabled;default_in=[string]$before.DefaultInboundAction;default_out=[string]$before.DefaultOutboundAction;allow_local=[string]$before.AllowLocalFirewallRules};
        matching_allows_before=(MatchingAllows);project_acl_before=@{};project_acl_after=@{};effective_policy='';
        execution_policy_before=$policy;system_module_manifests=$script:R51ResolvedSystemModules;
        host_public='';access_started_at='';access_expires_at='';counter_start=0;counter_end=0;boot_identity='';
        installer_sha256=(Hash $InstallerBytes);public_profile_retained_enabled=$false}
    SaveReceipt
    $script:NetworkChangesBegun=$true
    Guard
    $script:R.phase='PUBLIC_ENABLED_GUARD_HELD';SaveReceipt
    $defaultBefore=@(NetSecurity\Get-NetFirewallRule -Name OpenSSH-Server-In-TCP -ErrorAction SilentlyContinue)
    $script:R.default_rule_preexisting=($defaultBefore.Count -gt 0);$script:R.capability_started=$true;SaveReceipt
    $cap=Dism\Get-WindowsCapability -Online -ScratchDirectory ($Root+'\tmp') -Name 'OpenSSH.Server~~~~0.0.1.0'
    if([string]$cap.State -ceq 'NotPresent'){[void](Dism\Add-WindowsCapability -Online -ScratchDirectory ($Root+'\tmp') -Name 'OpenSSH.Server~~~~0.0.1.0')}
    Need ([string](Dism\Get-WindowsCapability -Online -ScratchDirectory ($Root+'\tmp') -Name 'OpenSSH.Server~~~~0.0.1.0').State -ceq 'Installed') 'CAPABILITY_NOT_INSTALLED'
    $s=ServiceOwned;Need ($null -ne $s -and $s.State -eq 'Stopped') 'NEW_SERVICE_NOT_STOPPED'
    Microsoft.PowerShell.Management\Set-Service -Name sshd -StartupType Manual
    if(-not $script:R.default_rule_preexisting){
        $d=@(NetSecurity\Get-NetFirewallRule -Name OpenSSH-Server-In-TCP -ErrorAction SilentlyContinue)
        if($d.Count){Need ($d.Count -eq 1) 'DEFAULT_RULE_NON_UNIQUE';NetSecurity\Set-NetFirewallRule -InputObject $d[0] -Enabled False}
    }
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create();$secret=Microsoft.PowerShell.Utility\New-Object byte[] 48
    try{$rng.GetBytes($secret);$password=[Security.SecureString]::new()
        foreach($c in ('R51!aA7'+[Convert]::ToBase64String($secret)).ToCharArray()){$password.AppendChar($c)}
        $password.MakeReadOnly()}
    finally{[Array]::Clear($secret,0,$secret.Length);$rng.Dispose()}
    $script:R.phase='ACCOUNT_CREATE_PENDING';SaveReceipt
    $u=Microsoft.PowerShell.LocalAccounts\New-LocalUser -Name qfmigrate -Password $password -Disabled -Description 'R51 fixed migration read-only access'
    $password.Dispose();$password=$null
    $script:R.account_sid=$u.SID.Value;SaveReceipt
    Need (-not $u.Enabled) 'NEW_ACCOUNT_NOT_DISABLED'
    Microsoft.PowerShell.LocalAccounts\Add-LocalGroupMember -SID ([Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')) -Member $u
    $admins=@(Microsoft.PowerShell.LocalAccounts\Get-LocalGroup -SID ([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')))
    Need ($admins.Count -eq 1 -and -not [R51Native]::IsLocalMemberSid($admins[0].Name,$u.SID.Value)) 'ACCOUNT_IS_ADMIN_OR_MEMBERSHIP_UNKNOWN'
    SetControl $Root $true
    SetControl ($Root+'\system_module_resolver.ps1') $false
    DenyProjectWrite 'D:\qf_thin' $true
    DenyProjectWrite 'D:\qf_thin\handoff' $true
    DenyProjectWrite 'D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json' $false
    ExportGateDirectory
    StopOnlyServicePermission
    if(-not [IO.Directory]::Exists('C:\ProgramData\ssh')){
        [void][IO.Directory]::CreateDirectory('C:\ProgramData\ssh',(ControlAcl $true @()))
    };Trusted 'C:\ProgramData\ssh' $true
    SshDirectoryReaders
    if([IO.File]::Exists($Config)){
        Need ((Hash (ReadBytes $Config 32768)) -ceq (Hash (ReadBytes 'C:\Windows\System32\OpenSSH\sshd_config_default' 32768))) 'POST_INSTALL_UNKNOWN_CONFIG'
    }
    WriteControl $Config $configBytes $true
    WriteControl ($Root+'\read_only.ps1') $wrapper $false
    WriteControl ($Root+'\authorized_keys') ([Text.Encoding]::ASCII.GetBytes('restrict,from="192.168.1.42" '+$Mini+[char]10)) $false
    Need (-not [IO.Directory]::Exists($Root+'\hostkeys')) 'PROJECT_HOSTKEYS_PREEXIST_UNKNOWN'
    [void][IO.Directory]::CreateDirectory($Root+'\hostkeys',(ControlAcl $true @()))
    $key=$Root+'\hostkeys\ssh_host_ed25519_key'
    [void](Tool $Keygen '-q -t ed25519 -N "" -C R51 -f C:\ProgramData\QuantFabricR51\hostkeys\ssh_host_ed25519_key')
    SetHostPrivate $key
    Trusted $key $false
    $derivedRaw=(Tool $Keygen '-y -f C:\ProgramData\QuantFabricR51\hostkeys\ssh_host_ed25519_key').Trim()
    Need ($derivedRaw -notmatch '[\r\n]') 'HOST_PUBLIC_MULTILINE'
    $derivedParts=$derivedRaw -split '\s+'
    Need ($derivedParts.Count -in @(2,3) -and $derivedParts[0] -ceq 'ssh-ed25519' -and
        $derivedParts[1] -cmatch '^[A-Za-z0-9+/]+={0,2}$') 'HOST_KEY_NOT_ED25519'
    $derived=$derivedParts[0]+' '+$derivedParts[1]
    # Never grant any reader access to the private hostkeys directory or file.
    # Publish only derived public bytes in a separate protected public leaf.
    WriteControl ($Root+'\host-public.pub') ([Text.Encoding]::ASCII.GetBytes($derived+[char]10)) $false
    $script:R.host_public=$derived
    Policy;Network;ShellBaseline;[void](MatchingAllows)
    NewRule 'deny-v4' 'Block' @('0.0.0.0-192.168.1.41','192.168.1.43-255.255.255.255') $false
    NewRule 'deny-v6' 'Block' @('::/0') $false
    NewRule 'allow' 'Allow' @('192.168.1.42') $true
    VerifyRule 'deny-v4' 'Block' @('0.0.0.0-192.168.1.41','192.168.1.43-255.255.255.255') $false
    VerifyRule 'deny-v6' 'Block' @('::/0') $false
    VerifyRule 'allow' 'Allow' @('192.168.1.42') $true
    $script:R.phase='WAITING_ORIGINAL_PROOF';SaveReceipt;SaveWrapper 'WAITING_ORIGINAL_PROOF' ''
    [Console]::Out.WriteLine((@{state='WAITING_ORIGINAL_PROOF';attempt=$script:R.attempt;public_state=$Root+'\state.json';
        host_public=$derived;public_profile_now_enabled=$true}|Microsoft.PowerShell.Utility\ConvertTo-Json -Compress))
    $timer=[Diagnostics.Stopwatch]::StartNew()
    $proofPath=$Stage+'\host-proof-'+$script:R.attempt+'.json'
    while(-not [IO.File]::Exists($proofPath)){Need ($timer.Elapsed.TotalSeconds -lt 900) 'ORIGINAL_PROOF_WAIT_TIMEOUT';Microsoft.PowerShell.Utility\Start-Sleep -Milliseconds 500}
    Need ((Microsoft.PowerShell.Security\Get-Acl -LiteralPath $proofPath).GetOwner([Security.Principal.SecurityIdentifier]).Value -ceq $OriginalSid) 'PUBLIC_PROOF_OWNER_UNKNOWN'
    $proof=ReadBytes $proofPath 8192
    Need ((Microsoft.PowerShell.Security\Get-Acl -LiteralPath $proofPath).GetOwner([Security.Principal.SecurityIdentifier]).Value -ceq $OriginalSid) 'PUBLIC_PROOF_OWNER_CHANGED'
    $p=[Text.Encoding]::UTF8.GetString($proof)|Microsoft.PowerShell.Utility\ConvertFrom-Json
    $miniBlob=[Convert]::FromBase64String(($Mini -split ' ')[1])
    Need ($p.domain -ceq 'qf.migration.ssh-host.v1' -and $p.producer_id -ceq 'local-01-qfthin' -and
        $p.host_ssh_public_key -ceq $derived -and $p.mini_ssh_public_key_sha256 -ceq (Hash $miniBlob)) 'PUBLIC_PROOF_SHAPE_MISMATCH'
    WriteControl ($Root+'\host-proof.json') $proof $false
    $script:R.proof_sha256=Hash $proof
    $script:R.proof_signature='NOT_VERIFIED_BY_ADMIN; MINI_MUST_VERIFY_AUTHENTICATED_HUB_KEY_AND_HANDSHAKE'
    $start=[datetime]::UtcNow;$script:R.access_started_at=$start.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $hard=[datetime]::ParseExact('2026-11-01T12:00:00Z','yyyy-MM-ddTHH:mm:ssZ',
        [Globalization.CultureInfo]::InvariantCulture,[Globalization.DateTimeStyles]::AssumeUniversal -bor
        [Globalization.DateTimeStyles]::AdjustToUniversal)
    Need ($hard -gt $start) 'FIXED_ACCESS_WINDOW_NOT_CURRENT'
    $start=[datetime]::ParseExact($script:R.access_started_at,'yyyy-MM-ddTHH:mm:ssZ',[Globalization.CultureInfo]::InvariantCulture,[Globalization.DateTimeStyles]::AssumeUniversal -bor [Globalization.DateTimeStyles]::AdjustToUniversal)
    $end=$start.AddHours(72);if($end -gt $hard){$end=$hard}
    $script:R.access_expires_at=$end.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $os=@(CimCmdlets\Get-CimInstance Win32_OperatingSystem -OperationTimeoutSec 5);Need ($os.Count -eq 1) 'BOOT_IDENTITY_UNKNOWN'
    $script:R.boot_identity=$os[0].LastBootUpTime.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffffffZ')
    $script:R.counter_start=[R51Native]::GetTickCount64()
    $script:R.counter_end=[uint64]$script:R.counter_start+[uint64]([math]::Floor(($end-$start).TotalMilliseconds))
    SaveWrapper 'READY_RESTRICTED' $script:R.proof_sha256
    $script:R.enable_completion_confirmed=$false;$script:R.phase='ENABLE_OR_START_PENDING';SaveReceipt
    Microsoft.PowerShell.LocalAccounts\Enable-LocalUser -SID $u.SID
    Microsoft.PowerShell.Management\Start-Service sshd
    (Microsoft.PowerShell.Management\Get-Service sshd).WaitForStatus([ServiceProcess.ServiceControllerStatus]::Running,[timespan]::FromSeconds(15))
    Need ((User).SID.Value -ceq $script:R.account_sid -and (User).Enabled) 'ACCOUNT_ENABLE_UNKNOWN'
    $s=ServiceOwned
    $listen=@(NetTCPIP\Get-NetTCPConnection -State Listen|Microsoft.PowerShell.Core\Where-Object LocalPort -eq 22)
    Need ($listen.Count -eq 1 -and $listen[0].LocalAddress -ceq '192.168.1.4' -and
        $listen[0].OwningProcess -eq $s.ProcessId) 'SSHD_LISTENER_SCOPE_UNKNOWN'
    Policy;Network;ShellBaseline;[void](MatchingAllows)
    VerifyRule 'guard' 'Block' @('Any') $false
    VerifyRule 'deny-v4' 'Block' @('0.0.0.0-192.168.1.41','192.168.1.43-255.255.255.255') $false
    VerifyRule 'deny-v6' 'Block' @('::/0') $false
    VerifyRule 'allow' 'Allow' @('192.168.1.42') $true
    $script:R.enable_completion_confirmed=$true;$script:R.phase='ACTIVE_FILES_AND_POLICY_CONFIRMED';SaveReceipt
    NetSecurity\Set-NetFirewallRule -InputObject (Rule 'guard')[0] -Enabled False
    Need ([string](Rule 'guard')[0].Enabled -ceq 'False') 'GUARD_RELEASE_UNKNOWN'
    $script:R.phase='ACTIVE_RESTRICTED_NOT_MINI_HOST_ACCEPTED';SaveReceipt
    [Console]::Out.WriteLine((@{state=$script:R.phase;attempt=$script:R.attempt;proof_sha256=$script:R.proof_sha256;
        temporary_until=$script:R.access_expires_at;owner_console_may_close=$true;
        future_phase5_fixed_hash_transport_preinstalled=$true;new_scheduler_or_admin_resident_process=$false}|Microsoft.PowerShell.Utility\ConvertTo-Json -Compress))
}

# Cmdlet and CDXML function origins are checked; legitimate system NetSecurity
# exported functions are not confused with a user/global function shadow.
$commandOrigins=@{'Import-Module'='Microsoft.PowerShell.Core';'Get-Module'='Microsoft.PowerShell.Core';'Get-Command'='Microsoft.PowerShell.Core';'New-Object'='Microsoft.PowerShell.Utility';'Select-Object'='Microsoft.PowerShell.Utility';'Where-Object'='Microsoft.PowerShell.Core';'ForEach-Object'='Microsoft.PowerShell.Core';'Sort-Object'='Microsoft.PowerShell.Utility';'ConvertFrom-Json'='Microsoft.PowerShell.Utility';'ConvertTo-Json'='Microsoft.PowerShell.Utility';'Start-Sleep'='Microsoft.PowerShell.Utility';'Add-Type'='Microsoft.PowerShell.Utility';'Get-AuthenticodeSignature'='Microsoft.PowerShell.Security';'Get-Acl'='Microsoft.PowerShell.Security';'Get-ExecutionPolicy'='Microsoft.PowerShell.Security';'Get-Service'='Microsoft.PowerShell.Management';'Set-Service'='Microsoft.PowerShell.Management';'Start-Service'='Microsoft.PowerShell.Management';'Stop-Service'='Microsoft.PowerShell.Management';'Get-LocalUser'='Microsoft.PowerShell.LocalAccounts';'New-LocalUser'='Microsoft.PowerShell.LocalAccounts';'Add-LocalGroupMember'='Microsoft.PowerShell.LocalAccounts';'Get-LocalGroup'='Microsoft.PowerShell.LocalAccounts';'Disable-LocalUser'='Microsoft.PowerShell.LocalAccounts';'Enable-LocalUser'='Microsoft.PowerShell.LocalAccounts';'Get-CimInstance'='CimCmdlets';'Get-NetConnectionProfile'='NetConnection';'Get-NetIPAddress'='NetTCPIP';'Get-NetIPInterface'='NetTCPIP';'Get-NetTCPConnection'='NetTCPIP';'Get-NetFirewallProfile'='NetSecurity';'Set-NetFirewallProfile'='NetSecurity';'Get-NetFirewallRule'='NetSecurity';'New-NetFirewallRule'='NetSecurity';'Set-NetFirewallRule'='NetSecurity';'Get-NetFirewallPortFilter'='NetSecurity';'Get-NetFirewallApplicationFilter'='NetSecurity';'Get-NetFirewallServiceFilter'='NetSecurity';'Get-NetFirewallAddressFilter'='NetSecurity';'Get-NetFirewallSecurityFilter'='NetSecurity';'Get-NetFirewallInterfaceFilter'='NetSecurity';'Get-WindowsCapability'='Dism';'Add-WindowsCapability'='Dism'}
foreach($name in $commandOrigins.Keys){
 $commands=@($ExecutionContext.SessionState.InvokeCommand.GetCommands($name,[Management.Automation.CommandTypes]::All,$false))
 if($commands.Count -eq 0){throw 'FIXED_SYSTEM_COMMAND_MISSING'}
 foreach($c in $commands){
  if($c.CommandType -eq [Management.Automation.CommandTypes]::Alias -or $c.Source -ine $commandOrigins[$name]){throw 'FIXED_COMMAND_SHADOW_OR_SOURCE_UNKNOWN'}
 }
}
foreach($name in @('Need','Stamp','Hash','Plain','ReadBytes','Trusted','TrustedScratch','TrustedControlParent','ControlAcl','SetControl','SetHostPrivate','SshDirectoryReaders','WriteControl','SaveReceipt','ToHash','User','Service','ShellBaseline','Network','Profile','RequireLocalRulePolicy','AssertNativeRuleStatus','PortCould22','MatchingAllows','RuleName','Rule','NewRule','VerifyRule','Guard','ServiceOwned','SaveWrapper','DenyProjectWrite','ExportGateDirectory','StopOnlyServicePermission','Tool','Policy','RecoveryStep','RecoverProject','Apply')){
 if($null -ne $ExecutionContext.SessionState.InvokeCommand.GetCommand($name,[Management.Automation.CommandTypes]::Alias)){throw 'PROJECT_FUNCTION_ALIAS_SHADOW'}
}

if($Mode -ceq 'Inspect'){
    if([IO.File]::Exists($Root+'\install-receipt.json')){
        Trusted $Root $true
        Trusted ($Root+'\install-receipt.json') $false
        $v=[Text.Encoding]::UTF8.GetString((ReadBytes ($Root+'\install-receipt.json') 524288))|Microsoft.PowerShell.Utility\ConvertFrom-Json
        @{schema='qf.r51.windows-bootstrap-inspect.v1';phase=$v.phase;attempt=$v.attempt;account_sid=$v.account_sid;
            enable_completion_confirmed=$v.enable_completion_confirmed;public_retained=$v.public_profile_retained_enabled;
            current_public_enabled=[string](Profile).Enabled}|Microsoft.PowerShell.Utility\ConvertTo-Json -Compress
    }else{@{state='NOT_INITIALIZED';mutations=0}|Microsoft.PowerShell.Utility\ConvertTo-Json -Compress};return
}
Need ($PSVersionTable.PSVersion.Major -eq 5 -and [Environment]::Is64BitProcess -and $env:SystemRoot -ieq 'C:\Windows' -and
    $env:ProgramData -ieq 'C:\ProgramData') 'NATIVE_RUNTIME_NOT_REVIEWED'
Need (([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)) 'OWNER_ELEVATED_CONSOLE_REQUIRED'
Need ($null -ne $InstallerBytes -and $InstallerBytes.Length -gt 0 -and $InstallerBytes.Length -le 100000) 'CAPTURED_REVIEWED_INSTALLER_BYTES_REQUIRED'

try{
    TrustedControlParent 'C:\';TrustedControlParent 'C:\ProgramData'
    if(-not [IO.Directory]::Exists($Root)){[void][IO.Directory]::CreateDirectory($Root,(ControlAcl $true @($OriginalSid)))}
    Trusted $Root $true
    $script:Lock=[IO.File]::Open($Root+'\.install.lock',[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
    SetControl ($Root+'\.install.lock') $false
    $scratch=$Root+'\tmp'
    if(-not [IO.Directory]::Exists($scratch)){
        [void][IO.Directory]::CreateDirectory($scratch,(ControlAcl $true @()))
    }
    TrustedScratch $scratch
    $env:TEMP=$scratch;$env:TMP=$scratch
    Need ([string]::Equals([IO.Path]::GetTempPath().TrimEnd([char]92),$scratch,[StringComparison]::OrdinalIgnoreCase)) 'ROOT_COMPILER_TEMP_NOT_ROOT'

Microsoft.PowerShell.Utility\Add-Type -TypeDefinition @'
using System;using System.IO;using System.Diagnostics;using System.Threading;
using System.Runtime.InteropServices;using System.ComponentModel;using Microsoft.Win32.SafeHandles;
using System.Security.AccessControl;using System.Security.Principal;
public static class R51Native {
 [DllImport("kernel32.dll")]public static extern ulong GetTickCount64();
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
 static extern SafeFileHandle CreateFileW(string p,uint a,uint s,IntPtr x,uint d,uint f,IntPtr t);
 [StructLayout(LayoutKind.Sequential)] struct FI {public uint Attr,CT1,CT2,AT1,AT2,WT1,WT2,Volume,High,Low,Links,IndexHigh,IndexLow;}
 [DllImport("kernel32.dll",SetLastError=true)]static extern bool GetFileInformationByHandle(SafeFileHandle h,out FI i);
 public static SafeFileHandle HoldDirectory(string p){
  var h=CreateFileW(p,1,3,IntPtr.Zero,3,0x02200000,IntPtr.Zero);
  if(h.IsInvalid)throw new Win32Exception();FI i;
  if(!GetFileInformationByHandle(h,out i)||(i.Attr&0x10)==0||(i.Attr&0x400)!=0){h.Dispose();throw new Exception("ROOT_DIRECTORY_UNKNOWN");}
  return h;
 }
 [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern IntPtr OpenSCManagerW(string m,string d,uint a);
 [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern IntPtr OpenServiceW(IntPtr m,string n,uint a);
 [DllImport("advapi32.dll")]static extern bool CloseServiceHandle(IntPtr h);
 [DllImport("advapi32.dll",SetLastError=true)]static extern bool QueryServiceObjectSecurity(IntPtr s,uint i,byte[] b,uint n,out uint needed);
 [DllImport("advapi32.dll",SetLastError=true)]static extern bool SetServiceObjectSecurity(IntPtr s,uint i,byte[] b);
 static IntPtr Svc(uint rights){
  var m=OpenSCManagerW(null,null,1);if(m==IntPtr.Zero)throw new Win32Exception();
  try{var s=OpenServiceW(m,"sshd",rights);if(s==IntPtr.Zero)throw new Win32Exception();return s;}
  finally{CloseServiceHandle(m);}
 }
 static byte[] Dacl(IntPtr s){
  uint n;QueryServiceObjectSecurity(s,4,null,0,out n);
  if(n==0||n>65536)throw new Exception("SERVICE_DACL_BOUND");
  var b=new byte[n];if(!QueryServiceObjectSecurity(s,4,b,n,out n))throw new Win32Exception();return b;
 }
 public static string StopOnlyDescriptor(string sddl,string sid){
  var v=new CommonSecurityDescriptor(false,false,sddl);
  var who=new SecurityIdentifier(sid);
  foreach(GenericAce a in v.DiscretionaryAcl){
   var q=a as QualifiedAce;if(q!=null&&q.SecurityIdentifier==who)throw new Exception("PREEXISTING_PROJECT_SERVICE_ACE");
  }
  v.DiscretionaryAcl.AddAccess(AccessControlType.Deny,who,0x000F01DB,InheritanceFlags.None,PropagationFlags.None);
  v.DiscretionaryAcl.AddAccess(AccessControlType.Allow,who,0x24,InheritanceFlags.None,PropagationFlags.None);
  return v.GetSddlForm(AccessControlSections.Access);
 }
 public static string ServiceDacl(){
  var s=Svc(0x20000);try{return new CommonSecurityDescriptor(false,false,Dacl(s),0).GetSddlForm(AccessControlSections.Access);}
  finally{CloseServiceHandle(s);}
 }
 public static string GrantStopOnly(string sid){
  var s=Svc(0x60000);try{
   var old=new CommonSecurityDescriptor(false,false,Dacl(s),0);
   var next=new CommonSecurityDescriptor(false,false,StopOnlyDescriptor(old.GetSddlForm(AccessControlSections.Access),sid));
   var b=new byte[next.BinaryLength];next.GetBinaryForm(b,0);
   if(!SetServiceObjectSecurity(s,4,b))throw new Win32Exception();
   return new CommonSecurityDescriptor(false,false,Dacl(s),0).GetSddlForm(AccessControlSections.Access);
  }finally{CloseServiceHandle(s);}
 }
 [DllImport("Netapi32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]static extern uint NetLocalGroupGetMembers(string server,string group,uint level,out IntPtr buffer,int max,out int read,out int total,ref IntPtr resume);
 [DllImport("Netapi32.dll")]static extern uint NetApiBufferFree(IntPtr b);
 public static bool IsLocalMemberSid(string group,string sid){
  IntPtr b=IntPtr.Zero,resume=IntPtr.Zero;int read,total;
  uint code=NetLocalGroupGetMembers(null,group,0,out b,65536,out read,out total,ref resume);
  try{if(code!=0||read<0||read>4096||total!=read||(read>0&&b==IntPtr.Zero))throw new Exception("LOCAL_GROUP_MEMBERSHIP_UNKNOWN");
   for(int i=0;i<read;i++)if(new SecurityIdentifier(Marshal.ReadIntPtr(b,i*IntPtr.Size)).Value==sid)return true;
   return false;
  }finally{if(b!=IntPtr.Zero)NetApiBufferFree(b);}
 }
 public static string[] Run(string exe,string args,int ms,int cap){
  var p=new Process();p.StartInfo=new ProcessStartInfo(exe,args){UseShellExecute=false,WorkingDirectory=@"C:\Windows\System32\OpenSSH",RedirectStandardInput=true,
   RedirectStandardOutput=true,RedirectStandardError=true,CreateNoWindow=true};
  var gate=new object();var outs=new MemoryStream();var errs=new MemoryStream();int total=0;bool overflow=false;
  p.Start();p.StandardInput.Close();
  Action<Stream,MemoryStream> read=(src,dst)=>{var b=new byte[1024];try{int n;
   while((n=src.Read(b,0,b.Length))>0){lock(gate){if(total+n>cap){overflow=true;try{p.Kill();}catch{}return;}
    total+=n;dst.Write(b,0,n);}}}catch{lock(gate){overflow=true;}}};
  var a=new Thread(()=>read(p.StandardOutput.BaseStream,outs)){IsBackground=true};
  var bth=new Thread(()=>read(p.StandardError.BaseStream,errs)){IsBackground=true};a.Start();bth.Start();
  if(!p.WaitForExit(ms)){try{p.Kill();}catch{}p.WaitForExit(2000);throw new Exception("NATIVE_TOOL_TIMEOUT_UNKNOWN");}
  var clock=Stopwatch.StartNew();a.Join(2000);bth.Join(Math.Max(0,2000-(int)clock.ElapsedMilliseconds));
  if(a.IsAlive||bth.IsAlive||overflow)throw new Exception("NATIVE_TOOL_PIPE_UNKNOWN");
  return new[]{p.ExitCode.ToString(),System.Text.Encoding.UTF8.GetString(outs.ToArray()),System.Text.Encoding.UTF8.GetString(errs.ToArray())};
 }
}
'@
    $script:DirHandle=[R51Native]::HoldDirectory($Root)
    if([IO.File]::Exists($Root+'\system_module_resolver.ps1')){
        Trusted ($Root+'\system_module_resolver.ps1') $false
        Need ((Hash (ReadBytes ($Root+'\system_module_resolver.ps1') 20000)) -ceq $resolverDigest) 'INSTALLED_RESOLVER_SOURCE_CHANGED'
    }else{WriteControl ($Root+'\system_module_resolver.ps1') $resolverRaw $false}

    if($Mode -ceq 'Apply'){
        if([IO.File]::Exists($Root+'\bootstrap.ps1')){
            Trusted ($Root+'\bootstrap.ps1') $false
            Need ((Hash (ReadBytes ($Root+'\bootstrap.ps1') 100000)) -ceq (Hash $InstallerBytes)) 'ROOT_INSTALLER_ALREADY_DIFFERENT'
        }else{WriteControl ($Root+'\bootstrap.ps1') $InstallerBytes $false}
        Apply
    }else{
        Trusted ($Root+'\install-receipt.json') $false
        $raw=ReadBytes ($Root+'\install-receipt.json') 524288
        $script:R=ToHash ([Text.Encoding]::UTF8.GetString($raw)|Microsoft.PowerShell.Utility\ConvertFrom-Json);$script:ReceiptPin=Hash $raw
        Need ($script:R.schema -ceq 'qf.r51.windows-bootstrap-receipt.v1' -and
            $script:R.installer_sha256 -ceq (Hash $InstallerBytes)) 'RECOVERY_SOURCE_OR_RECEIPT_UNKNOWN'
        RecoverProject $false
    }
    $lastUser=User;$lastService=Service
    $enabled=$false;$serviceState='ABSENT'
    if($null -ne $lastUser){$enabled=[bool]$lastUser.Enabled}
    if($null -ne $lastService){$serviceState=[string]$lastService.State}
    [Console]::Out.WriteLine((@{state=$script:R.phase;attempt=$script:R.attempt;receipt=$Root+'\install-receipt.json';
        public_firewall_left_enabled=$true;new_account_enabled=$enabled;service_state=$serviceState}|Microsoft.PowerShell.Utility\ConvertTo-Json -Compress))
}catch{
    $failure=$_.Exception.GetType().FullName
    if($null -ne $script:R){
        $script:R.failure_type=$failure
        if($script:NetworkChangesBegun -or $Mode -ceq 'Recover'){
            try{RecoverProject $false}catch{$script:R.phase='UNKNOWN_RESTRICTIONS_RETAINED';$script:R.recovery_error=$_.Exception.GetType().FullName;try{SaveReceipt}catch{}}
        }else{$script:R.phase='FAILED_BEFORE_NETWORK_MUTATION';try{SaveReceipt}catch{}}
    }
    [Console]::Error.WriteLine('R51_BOOTSTRAP_FAILED_OR_UNKNOWN_INSPECT_RECEIPT_NO_BLIND_RETRY')
    $global:R51BootstrapExitCode=2
    return
}finally{
    if($null -ne $script:Lock){$script:Lock.Dispose()}
    if($null -ne $script:DirHandle){$script:DirHandle.Dispose()}
}
