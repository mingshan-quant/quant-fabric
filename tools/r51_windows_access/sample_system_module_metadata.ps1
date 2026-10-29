# Existing SYSTEM module layout only; no account/DISM/service/FW operation.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
if($PSVersionTable.PSVersion.Major -ne 5 -or -not [Environment]::Is64BitProcess){throw 'PS51_X64_REQUIRED'}
$env:PSModulePath=$PSHOME+'\Modules';$PSModuleAutoLoadingPreference='None'
$path=$PSScriptRoot+'\system_module_resolver.ps1'
$f=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
try{
 if($f.Length -le 0 -or $f.Length -gt 20000){throw 'RESOLVER_SOURCE_BOUND'}
 $raw=[Array]::CreateInstance([byte],[int]$f.Length);$o=0
 while($o -lt $raw.Length){$n=$f.Read($raw,$o,$raw.Length-$o);if($n -le 0){throw 'RESOLVER_SHORT'};$o+=$n}
}finally{$f.Dispose()}
$hash=[Security.Cryptography.SHA256]::Create()
try{$digest=([BitConverter]::ToString($hash.ComputeHash($raw))).Replace('-','').ToLowerInvariant()}finally{$hash.Dispose()}
if($digest -cne '2f4d2fbf53398919f0e8c0eca4dc6c9f7388346dcb35cb68085a2f489e8e3cdc'){throw 'FIXED_RESOLVER_SOURCE_CHANGED'}
. ([scriptblock]::Create(([Text.UTF8Encoding]::new($false,$true)).GetString($raw)))
# Bootstrap JSON formatting from an actual available system Utility path, not a
# guessed flat manifest. This discovery never imports LocalAccounts or invokes it.
$utility=$null
foreach($m in @(Microsoft.PowerShell.Core\Get-Module -ListAvailable -Name Microsoft.PowerShell.Utility)){
 Assert-R51SystemSourcePath $m.Path
 if($null -eq $utility -or $m.Version -gt $utility.Version){$utility=$m}
}
if($null -eq $utility){throw 'SYSTEM_UTILITY_NOT_AVAILABLE'}
Microsoft.PowerShell.Core\Import-Module $utility.Path -Force
$result=@{schema='qf.r51.system-module-layout-readonly.v1';utc=[datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ');
 ps_version=$PSVersionTable.PSVersion.ToString();os_version=[Environment]::OSVersion.Version.ToString();
 pshome=$PSHOME;process64=[Environment]::Is64BitProcess;declared_scope='READONLY_SYSTEM_LAYOUT_NOT_INSTRUMENTED';modules=@()}
$roots=@($PSHOME+'\Modules','C:\Program Files\WindowsPowerShell\Modules')
foreach($name in @('Microsoft.PowerShell.LocalAccounts','Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management',
 'Microsoft.PowerShell.Security','CimCmdlets','NetConnection','NetTCPIP','NetSecurity','Dism')){
 $row=@{name=$name;list_available=@();system_directories=@()}
 foreach($m in @(Microsoft.PowerShell.Core\Get-Module -ListAvailable -Name $name)){
  $row.list_available+=@{path=$m.Path;version=$m.Version.ToString();module_base=$m.ModuleBase;module_type=[string]$m.ModuleType}
 }
 foreach($root in $roots){
  $base=$root+'\'+$name;$d=@{path=$base;exists=[IO.Directory]::Exists($base);entries=@();candidates=@()}
  if($d.exists){
   $a=[IO.Directory]::GetAccessControl($base)
   $d.owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value
   $d.sddl=$a.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access)
   $entries=@([IO.Directory]::GetFileSystemEntries($base));if($entries.Count -gt 128){throw 'DIRECTORY_ENTRY_BOUND'}
   foreach($entry in $entries){
    $attr=[IO.File]::GetAttributes($entry)
    $d.entries+=@{name=[IO.Path]::GetFileName($entry);directory=[IO.Directory]::Exists($entry);attributes=[int]$attr}
    if(($attr -band [IO.FileAttributes]::ReparsePoint) -ne 0){continue}
    if([IO.Directory]::Exists($entry)){
     [version]$version=$null
     if([version]::TryParse([IO.Path]::GetFileName($entry),[ref]$version)){
      $files=@([IO.Directory]::GetFiles($entry));if($files.Count -gt 128){throw 'VERSION_FILE_BOUND'}
      foreach($file in $files){$d.candidates+=@{path=$file;attributes=[int][IO.File]::GetAttributes($file)}}
     }
    }elseif([IO.Path]::GetExtension($entry) -in @('.psd1','.dll','.psm1')){
     $d.candidates+=@{path=$entry;attributes=[int]$attr}
    }
   }
  }
  $row.system_directories+=,$d
 }
 $result.modules+=,$row
}
$text=$result|Microsoft.PowerShell.Utility\ConvertTo-Json -Depth 10 -Compress
if([Text.Encoding]::UTF8.GetByteCount($text) -gt 50000){throw 'LAYOUT_OUTPUT_BOUND_NO_TRUNCATION'}
[Console]::Out.WriteLine($text)
