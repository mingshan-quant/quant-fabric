# Forced command candidate for Windows PowerShell 5.1; no interactive parameters.
# Not installed or native-tested. Install directory/state must be Administrators/SYSTEM-owned.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
$base='C:\ProgramData\QuantFabricR51'
$env:PATH=$env:SystemRoot+'\System32'
$env:PSModulePath=$PSHOME+'\Modules'
$env:ComSpec=$env:SystemRoot+'\System32\cmd.exe'
$PSModuleAutoLoadingPreference='None'
$resolverPath='C:\ProgramData\QuantFabricR51\system_module_resolver.ps1'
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
foreach($module in @('Microsoft.PowerShell.Utility','CimCmdlets','NetSecurity','NetConnection')){
 Microsoft.PowerShell.Core\Import-Module (Resolve-R51SystemModuleManifest $module) -Force
}
Add-Type -TypeDefinition @'
using System;using System.Runtime.InteropServices;using System.ComponentModel;using System.Threading;
public static class R51ReadClock {
 [DllImport("kernel32.dll")]public static extern ulong GetTickCount64();
 [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern IntPtr OpenSCManagerW(string m,string d,uint a);
 [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern IntPtr OpenServiceW(IntPtr m,string n,uint a);
 [DllImport("advapi32.dll")]static extern bool CloseServiceHandle(IntPtr h);
 [StructLayout(LayoutKind.Sequential)]struct Status {public uint Type,State,Controls,Win32,Specific,Checkpoint,Wait;}
 [DllImport("advapi32.dll",SetLastError=true)]static extern bool ControlService(IntPtr s,uint c,out Status x);
 [DllImport("advapi32.dll",SetLastError=true)]static extern bool QueryServiceStatus(IntPtr s,out Status x);
 public static void StopFixedSshd(){
  var m=OpenSCManagerW(null,null,1);if(m==IntPtr.Zero)throw new Win32Exception();
  IntPtr s=IntPtr.Zero;
  try{s=OpenServiceW(m,"sshd",0x24);if(s==IntPtr.Zero)throw new Win32Exception();
   Status x;if(!QueryServiceStatus(s,out x))throw new Win32Exception();
   if(x.State==1)return;
   if(!ControlService(s,1,out x))throw new Win32Exception();
   ulong start=GetTickCount64();
   while(true){if(!QueryServiceStatus(s,out x))throw new Win32Exception();
    if(x.State==1)return;if(GetTickCount64()-start>=10000)throw new Exception("STOP_UNKNOWN");
    Thread.Sleep(100);}
  }finally{if(s!=IntPtr.Zero)CloseServiceHandle(s);CloseServiceHandle(m);}
 }
}
'@
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function Need([bool]$ok,[string]$why){if(-not $ok){throw $why}}
function Sha([byte[]]$raw){$h=[Security.Cryptography.SHA256]::Create();try{
    return ([BitConverter]::ToString($h.ComputeHash($raw))).Replace('-','').ToLowerInvariant()
}finally{$h.Dispose()}}
function Plain([string]$path){
    if([IO.Directory]::Exists($path)){$p=[IO.FileSystemInfo]([IO.DirectoryInfo]::new($path))}
    else{$p=[IO.FileSystemInfo]([IO.FileInfo]::new($path))}
    while($null -ne $p){
        Need ($p.Exists -and (($p.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0)) 'FIXED_PATH_UNKNOWN'
        if($p -is [IO.DirectoryInfo]){$p=$p.Parent}else{$p=$p.Directory}
    }
}
function TrustedAcl([string]$path,[bool]$directory){
    if($directory){$acl=[IO.Directory]::GetAccessControl($path)}else{$acl=[IO.File]::GetAccessControl($path)}
    $trusted=@('S-1-5-18','S-1-5-32-544')
    Need ($trusted -contains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value) 'CONTROL_OWNER_UNKNOWN'
    $write=[Security.AccessControl.FileSystemRights]::WriteData -bor [Security.AccessControl.FileSystemRights]::AppendData -bor
        [Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor [Security.AccessControl.FileSystemRights]::WriteAttributes -bor
        [Security.AccessControl.FileSystemRights]::Delete -bor [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor
        [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership
    foreach($ace in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if($ace.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            (($ace.FileSystemRights -band $write) -ne 0)){
            Need ($trusted -contains $ace.IdentityReference.Value) 'CONTROL_WRITABLE_BY_OTHER'
        }
    }
}
function ReadBounded([string]$path,[int]$cap){
    Plain $path
    $f=[IO.FileInfo]::new($path);Need ($f.Length -le $cap) 'READ_BOUND'
    $s=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{
        Need ($s.Length -le $cap) 'READ_BOUND'
        $raw=New-Object byte[] ([int]$s.Length);$offset=0
        while($offset -lt $raw.Length){$n=$s.Read($raw,$offset,$raw.Length-$offset);Need ($n -gt 0) 'READ_SHORT';$offset+=$n}
        Need ($s.Length -eq $raw.Length) 'READ_SIZE_CHANGED'
        Plain $path
        return ,$raw
    }finally{$s.Dispose()}
}
function ReadFixed([string]$path,[int]$cap,[string]$pin){
    $raw=ReadBounded $path $cap
    Need ((Sha $raw) -ceq $pin) 'FIXED_BYTES_CHANGED'
    return ,$raw
}
function SelectFixedRead([string]$command,[string]$proofPin){
    Need ($command -cmatch '^migration (stat|read) (preflight|host-proof)$') 'COMMAND_NOT_ALLOWED'
    switch -CaseSensitive -Exact ($command){
        'migration stat preflight' {return @{path='D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json';pin='82596209d03b77f3e5e4a569ded156800dd81083d225eff70cf61cc604108152';cap=3065;kind='stat'}}
        'migration read preflight' {return @{path='D:\qf_thin\handoff\R46_PREFLIGHT_20261028.json';pin='82596209d03b77f3e5e4a569ded156800dd81083d225eff70cf61cc604108152';cap=3065;kind='read'}}
        'migration stat host-proof' {Need ($proofPin -cmatch '^[0-9a-f]{64}$') 'FIXED_PIN_UNKNOWN';return @{path='C:\ProgramData\QuantFabricR51\host-proof.json';pin=$proofPin;cap=8192;kind='stat'}}
        'migration read host-proof' {Need ($proofPin -cmatch '^[0-9a-f]{64}$') 'FIXED_PIN_UNKNOWN';return @{path='C:\ProgramData\QuantFabricR51\host-proof.json';pin=$proofPin;cap=8192;kind='read'}}
        default {throw 'COMMAND_NOT_ALLOWED'}
    }
}
function SelectProjectCommand([string]$command){
    if($command -ceq 'migration close'){return @{kind='close'}}
    if($command -cmatch '\Amigration stage5-pin-approved ([0-9a-f]{64}) (0|[1-9][0-9]{0,7})\z'){
        $size=[long]$Matches[2];Need ($size -le 67108864) 'EXPORT_SIZE_BOUND'
        return @{kind='pin';hash=$Matches[1];size=$size}
    }
    if($command -cmatch '\Amigration stage5-unpin ([0-9a-f]{64})\z'){return @{kind='unpin';hash=$Matches[1]}}
    if($command -cmatch '\Amigration read-export ([0-9a-f]{64}) (0|[1-9][0-9]{0,7}) ([1-9][0-9]{0,6})\z'){
        $offset=[long]$Matches[2];$length=[long]$Matches[3]
        Need ($offset -le 67108864 -and $length -le 1048576) 'EXPORT_CHUNK_BOUND'
        return @{kind='chunk';hash=$Matches[1];offset=$offset;length=$length}
    }
    return $null
}
function GateAcl([string]$path,[bool]$directory,[string]$sid){
    Plain $path
    if($directory){$a=[IO.Directory]::GetAccessControl($path)}else{$a=[IO.File]::GetAccessControl($path)}
    $ids=@('S-1-5-18','S-1-5-32-544',$sid)
    Need ($ids -contains $a.GetOwner([Security.Principal.SecurityIdentifier]).Value) 'GATE_OWNER'
    $w=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor
        [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership
    foreach($ace in $a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if($ace.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            (($ace.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) -and
            (($ace.FileSystemRights -band $w) -ne 0)){
            Need ($ids -contains $ace.IdentityReference.Value) 'GATE_WRITABLE_BY_OTHER'
        }
    }
}
function WriteOwnGate([string]$path,[byte[]]$raw){
    Need ($raw.Length -le 1024 -and [IO.Path]::GetDirectoryName($path) -ceq ($base+'\export-gates')) 'GATE_WRITE_PATH'
    $f=[IO.File]::Open($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try{$f.Write($raw,0,$raw.Length);$f.Flush($true)}finally{$f.Dispose()}
}
function CurrentScope {
    $n=@(Get-NetConnectionProfile -InterfaceIndex 3)
    $f=@(Get-NetFirewallProfile -PolicyStore ActiveStore -Name Public)
    Need ($n.Count -eq 1 -and $n[0].InterfaceAlias -ceq 'WLAN' -and [string]$n[0].NetworkCategory -ceq 'Public' -and
        $f.Count -eq 1 -and [string]$f[0].Enabled -ceq 'True') 'CURRENT_NETWORK_SCOPE_UNKNOWN'
}
function CheckAccessWindow($state,[datetime]$now,[string]$boot,[uint64]$counter){
    $format='yyyy-MM-ddTHH:mm:ssZ'
    $culture=[Globalization.CultureInfo]::InvariantCulture
    $style=[Globalization.DateTimeStyles]::AssumeUniversal -bor [Globalization.DateTimeStyles]::AdjustToUniversal
    $start=[datetime]::ParseExact([string]$state.access_started_at,$format,$culture,$style)
    $end=[datetime]::ParseExact([string]$state.access_expires_at,$format,$culture,$style)
    $hard=[datetime]::ParseExact('2026-11-01T12:00:00Z',$format,$culture,$style)
    Need ($end -le $hard -and $end -gt $start -and
        ($end-$start).TotalHours -le 72 -and $now -ge $start -and $now -lt $end) 'ACCESS_UTC_EXPIRED_OR_CLOCK_UNKNOWN'
    Need ($boot -ceq $state.boot_identity -and [uint64]$state.counter_end -gt [uint64]$state.counter_start -and
        ([uint64]$state.counter_end-[uint64]$state.counter_start) -le 259200000 -and
        $counter -ge [uint64]$state.counter_start -and $counter -lt [uint64]$state.counter_end) 'ACCESS_BOOT_OR_MONOTONIC_EXPIRED'
}
function ReadExport($choice,[string]$sid){
    $gates=$base+'\export-gates';GateAcl $gates $true $sid
    $gate=$gates+'\pin-'+$choice.hash+'.json';GateAcl $gate $false $sid
    $b=ReadBounded $gate 1024
    $g=[Text.Encoding]::UTF8.GetString($b)|ConvertFrom-Json
    Need ($g.schema -ceq 'qf.r51.phase5-approved-hash-read.v1' -and $g.sha256 -ceq $choice.hash -and
        [long]$g.bytes -ge 0 -and [long]$g.bytes -le 67108864) 'PHASE5_HASH_NOT_PINNED'
    $path='D:\qf_thin\handoff\R51_EXPORT\objects\'+$choice.hash+'.bin'
    Plain $path
    $s=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    $hash=[Security.Cryptography.SHA256]::Create()
    try{
        Need ($s.Length -eq [long]$g.bytes -and $choice.offset+$choice.length -le $s.Length) 'EXPORT_SIZE_OR_RANGE'
        $clock=[Diagnostics.Stopwatch]::StartNew();$block=New-Object byte[] 65536;$total=0L
        while(($n=$s.Read($block,0,$block.Length)) -gt 0){
            Need ($clock.Elapsed.TotalSeconds -lt 12) 'EXPORT_HASH_DEADLINE'
            [void]$hash.TransformBlock($block,0,$n,$block,0);$total+=$n
            Need ($total -le 67108864) 'EXPORT_BOUND'
        };[void]$hash.TransformFinalBlock([byte[]]@(),0,0)
        $digest=([BitConverter]::ToString($hash.Hash)).Replace('-','').ToLowerInvariant()
        Need ($digest -ceq $choice.hash -and $total -eq [long]$g.bytes) 'EXPORT_CONTENT_HASH_CHANGED'
        [void]$s.Seek($choice.offset,[IO.SeekOrigin]::Begin)
        $raw=New-Object byte[] ([int]$choice.length);$o=0
        while($o -lt $raw.Length){$n=$s.Read($raw,$o,$raw.Length-$o);Need ($n -gt 0) 'EXPORT_SHORT';$o+=$n}
        Plain $path
        $out=[Console]::OpenStandardOutput();$out.Write($raw,0,$raw.Length);$out.Flush()
    }finally{$hash.Dispose();$s.Dispose()}
}
try{
    Need ($PSVersionTable.PSVersion.Major -eq 5 -and [Environment]::Is64BitProcess) 'NATIVE_RUNTIME_NOT_REVIEWED'
    Need ([string]::Equals([IO.Path]::GetFullPath($PSCommandPath),($base+'\read_only.ps1'),[StringComparison]::OrdinalIgnoreCase)) 'WRAPPER_PATH'
    Plain $PSCommandPath;TrustedAcl $base $true;TrustedAcl ($base+'\state.json') $false;TrustedAcl $PSCommandPath $false
    $stateRaw=ReadBounded ($base+'\state.json') 16384
    $state=[Text.Encoding]::UTF8.GetString($stateRaw)|ConvertFrom-Json
    Need ($state.schema -ceq 'qf.r51.windows-access-installed.v1' -and $state.phase -ceq 'READY_RESTRICTED') 'INSTALL_STATE_UNKNOWN'
    Need ($state.mini_fingerprint -ceq 'SHA256:So8U6mn/FbvXHdjHu2ixkXhdNXtAzQ0y5LVv4GRNsDI') 'MINI_IDENTITY'
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    Need ($identity.User.Value -ceq $state.account_sid -and $state.account_sid -match '^S-1-5-21-[0-9-]+$') 'ACCOUNT_IDENTITY'
    Need (-not ([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) 'ACCOUNT_MUST_NOT_ADMIN'
    [void](ReadFixed $PSCommandPath 32768 $state.wrapper_sha256)
    $connection=([string]$env:SSH_CONNECTION) -split ' '
    Need ($connection.Count -eq 4 -and $connection[0] -ceq '192.168.1.42' -and
        $connection[2] -ceq '192.168.1.4' -and $connection[3] -ceq '22') 'AUTHENTICATED_MINI_SSH_REQUIRED'
    $command=[string]$env:SSH_ORIGINAL_COMMAND
    $project=SelectProjectCommand $command
    $gates=$base+'\export-gates';GateAcl $gates $true $identity.User.Value
    $closed=$gates+'\closed.json'
    if($null -ne $project -and $project.kind -ceq 'close'){
        if(-not [IO.File]::Exists($closed)){
            WriteOwnGate $closed ([Text.Encoding]::UTF8.GetBytes('{"state":"CLOSED_BY_AUTHENTICATED_MAIN"}'))
        }
        [R51ReadClock]::StopFixedSshd()
        exit 0
    }
    Need (-not [IO.File]::Exists($closed)) 'CLOSED_REQUIRES_OWNER_INSPECTION'
    $os=@(Get-CimInstance Win32_OperatingSystem -OperationTimeoutSec 5)
    Need ($os.Count -eq 1) 'BOOT_IDENTITY_UNKNOWN'
    $boot=$os[0].LastBootUpTime.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffffffZ')
    CheckAccessWindow $state ([datetime]::UtcNow) $boot ([R51ReadClock]::GetTickCount64())
    CurrentScope
    if($null -ne $project){
        if($project.kind -ceq 'pin'){
            $path=$gates+'\pin-'+$project.hash+'.json'
            if([IO.File]::Exists($path)){
                GateAcl $path $false $identity.User.Value
                $old=[Text.Encoding]::UTF8.GetString((ReadBounded $path 1024))|ConvertFrom-Json
                Need ($old.schema -ceq 'qf.r51.phase5-approved-hash-read.v1' -and $old.sha256 -ceq $project.hash -and
                    [long]$old.bytes -eq $project.size) 'EXISTING_GATE_CHANGED'
            }else{
                Need (@([IO.Directory]::GetFiles($gates,'pin-*.json')).Count -lt 64) 'EXPORT_GATE_SLOT_BOUND'
                $gate=@{schema='qf.r51.phase5-approved-hash-read.v1';sha256=$project.hash;bytes=$project.size;
                    authority='AUTHENTICATED_UNIQUE_MINI_MAIN';phase='5_APPROVED_BY_MAIN';attempt=$state.attempt}
                WriteOwnGate $path ([Text.Encoding]::UTF8.GetBytes(($gate|ConvertTo-Json -Compress)))
            }
            [Console]::Out.WriteLine('PHASE5_HASH_PINNED_NO_BUSINESS_WRITE');exit 0
        }
        if($project.kind -ceq 'unpin'){
            $path=$gates+'\pin-'+$project.hash+'.json'
            if([IO.File]::Exists($path)){GateAcl $path $false $identity.User.Value;[IO.File]::Delete($path)}
            [Console]::Out.WriteLine('PHASE5_HASH_UNPINNED');exit 0
        }
        if($project.kind -ceq 'chunk'){ReadExport $project $identity.User.Value;exit 0}
        throw 'COMMAND_NOT_ALLOWED'
    }
    $selected=SelectFixedRead ([string]$env:SSH_ORIGINAL_COMMAND) ([string]$state.proof_sha256)
    $path=$selected.path;$pin=$selected.pin;$cap=$selected.cap;$kind=$selected.kind
    Need ($pin -cmatch '^[0-9a-f]{64}$') 'FIXED_PIN_UNKNOWN'
    if($path.StartsWith($base,[StringComparison]::Ordinal)){TrustedAcl $path $false}
    $raw=ReadFixed $path $cap $pin
    if($kind -ceq 'read'){
        $stdout=[Console]::OpenStandardOutput();$stdout.Write($raw,0,$raw.Length);$stdout.Flush()
    }else{[Console]::Out.WriteLine((@{schema='qf.r51.windows-fixed-stat.v1';bytes=$raw.Length;sha256=$pin}|ConvertTo-Json -Compress))}
    exit 0
}catch{[Console]::Error.WriteLine('R51_FIXED_READ_DENIED_OR_UNKNOWN');exit 2}
