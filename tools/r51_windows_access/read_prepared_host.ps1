# Ordinary original-key context only. Public data, no private key or mutation.
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
$env:PSModulePath=$PSHOME+'\Modules'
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
foreach($module in @('Microsoft.PowerShell.Utility')){
 Microsoft.PowerShell.Core\Import-Module (Resolve-R51SystemModuleManifest $module) -Force
}
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function Need([bool]$ok,[string]$why){if(-not $ok){throw $why}}
$caller=[Security.Principal.WindowsIdentity]::GetCurrent()
Need (-not ([Security.Principal.WindowsPrincipal]::new($caller)).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)) 'ELEVATED_OR_ADMIN_CONTEXT_FORBIDDEN'
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices; using System.ComponentModel;
public static class R51OrdinaryToken {
 [DllImport("advapi32.dll", SetLastError=true)] static extern bool OpenProcessToken(IntPtr p,uint a,out IntPtr t);
 [DllImport("advapi32.dll", SetLastError=true)] static extern bool GetTokenInformation(IntPtr t,int c,out int x,int n,out int needed);
 [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
 [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
 public static bool Elevated() {
  IntPtr t; if(!OpenProcessToken(GetCurrentProcess(),8,out t))throw new Win32Exception();
  try {int x,n;if(!GetTokenInformation(t,20,out x,4,out n))throw new Win32Exception();return x!=0;}
  finally {CloseHandle(t);}
 }
}
'@
Need (-not [R51OrdinaryToken]::Elevated()) 'ELEVATED_TOKEN_FORBIDDEN'
function Hash([byte[]]$b){$h=[Security.Cryptography.SHA256]::Create();try{
    return ([BitConverter]::ToString($h.ComputeHash($b))).Replace('-','').ToLowerInvariant()
}finally{$h.Dispose()}}
function Plain([string]$path){
    if([IO.Directory]::Exists($path)){$p=[IO.FileSystemInfo]([IO.DirectoryInfo]::new($path))}
    else{$p=[IO.FileSystemInfo]([IO.FileInfo]::new($path))}
    while($null -ne $p){
        Need ($p.Exists -and (($p.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0)) 'PUBLIC_PATH_UNKNOWN'
        if($p -is [IO.DirectoryInfo]){$p=$p.Parent}else{$p=$p.Directory}
    }
}
function Trusted([string]$path,[bool]$dir){
    Plain $path
    if($dir){$acl=[IO.Directory]::GetAccessControl($path)}else{$acl=[IO.File]::GetAccessControl($path)}
    $ids=@('S-1-5-18','S-1-5-32-544')
    Need ($ids -contains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value) 'PUBLIC_OWNER_UNKNOWN'
    $write=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor
        [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
        [Security.AccessControl.FileSystemRights]::TakeOwnership
    foreach($a in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if($a.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            (($a.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) -and
            (($a.FileSystemRights -band $write) -ne 0)){
            Need ($ids -contains $a.IdentityReference.Value) 'PUBLIC_WRITABLE_BY_OTHER'
        }
    }
}
function Read([string]$path,[int]$cap){
    Trusted $path $false
    $s=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{Need ($s.Length -le $cap) 'PUBLIC_READ_BOUND';$b=New-Object byte[] ([int]$s.Length);$o=0
        while($o -lt $b.Length){$n=$s.Read($b,$o,$b.Length-$o);Need ($n -gt 0) 'PUBLIC_SHORT';$o+=$n}
        Trusted $path $false
        return ,$b
    }finally{$s.Dispose()}
}
function PrivateOriginal([string]$path){
    Plain $path
    $a=[IO.Directory]::GetAccessControl($path)
    $ids=@('S-1-5-18','S-1-5-32-544','S-1-5-21-1699619911-1929483567-3757661427-1001')
    Need ($ids -contains $a.GetOwner([Security.Principal.SecurityIdentifier]).Value) 'NONCE_OWNER_UNKNOWN'
    $write=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor
        [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
        [Security.AccessControl.FileSystemRights]::TakeOwnership
    foreach($ace in $a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){
        if($ace.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            (($ace.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) -and
            (($ace.FileSystemRights -band $write) -ne 0)){
            Need ($ids -contains $ace.IdentityReference.Value) 'NONCE_PARENT_WRITABLE_BY_OTHER'
        }
    }
}
$root='C:\ProgramData\QuantFabricR51'
Trusted $root $true
$raw=Read ($root+'\state.json') 16384
$v=[Text.Encoding]::UTF8.GetString($raw)|ConvertFrom-Json
Need ($v.schema -ceq 'qf.r51.windows-access-installed.v1' -and
    $v.phase -in @('WAITING_ORIGINAL_PROOF','READY_RESTRICTED')) 'PREPARED_STATE_UNKNOWN'
Need ($v.original_user_sid -ceq 'S-1-5-21-1699619911-1929483567-3757661427-1001' -and
    [Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ceq $v.original_user_sid) 'ORIGINAL_CONTEXT_REQUIRED'
Need ((Hash (Read ($root+'\read_only.ps1') 32768)) -ceq $v.wrapper_sha256) 'WRAPPER_CHANGED'
Need ((Hash (Read 'C:\ProgramData\ssh\sshd_config' 32768)) -ceq $v.config_sha256) 'SSHD_CONFIG_CHANGED'
$hostRaw=Read ($root+'\host-public.pub') 1024
$text=[Text.Encoding]::ASCII.GetString($hostRaw).Trim()
Need ($text -notmatch '[\r\n]') 'HOST_PUBLIC_LINES'
$parts=$text -split '\s+'
Need ($parts.Count -ge 2 -and $parts.Count -le 3 -and $parts[0] -ceq 'ssh-ed25519') 'HOST_ED25519_REQUIRED'
$public=$parts[0]+' '+$parts[1]
Need ($public -ceq $v.host_public -and $v.mini_fingerprint -ceq 'SHA256:So8U6mn/FbvXHdjHu2ixkXhdNXtAzQ0y5LVv4GRNsDI') 'HOST_OR_MINI_CHANGED'
$local=[Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
Need ([IO.Directory]::Exists($local)) 'LOCAL_APPDATA_UNKNOWN'
PrivateOriginal $local
$nonceDir=$local+'\QuantFabricR51HostProof'
if([IO.Directory]::Exists($nonceDir)){PrivateOriginal $nonceDir}
@{schema='qf.r51.windows-prepared-public-host.v1';attempt=$v.attempt;host_public=$public;
    wrapper_sha256=$v.wrapper_sha256;config_sha256=$v.config_sha256;state_sha256=(Hash $raw);
    original_user_sid=$v.original_user_sid;nonce_directory=$nonceDir;private_key_read=$false} | ConvertTo-Json -Compress
