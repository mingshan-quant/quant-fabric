# Run only as the fixed -NoProfile -NonInteractive PowerShell child of Owner's
# fresh system cmd.exe /D /K console; that cmd keeps all output after child exits.
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
$PSModuleAutoLoadingPreference='None';$env:PSModulePath=$PSHOME+'\Modules'
$env:PATH='C:\Windows\System32';$env:ComSpec='C:\Windows\System32\cmd.exe'
[Environment]::CurrentDirectory='C:\Windows\System32'
if(-not (@([Environment]::GetCommandLineArgs()) -icontains '-NoProfile') -or
 -not (@([Environment]::GetCommandLineArgs()) -icontains '-NonInteractive')){throw 'CLEAN_CHILD_FLAGS_REQUIRED'}
$mode='Apply' # Change only to Recover after Main inspects the retained receipt.
$path='D:\qf_thin\handoff\r51-windows-access-r2m3\bootstrap.ps1'
try{
 $s=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
 try{
  if($s.Length -le 0 -or $s.Length -gt 100000){throw 'INSTALLER_BOUND'}
  $raw=[Array]::CreateInstance([byte],[int]$s.Length);$o=0
  while($o -lt $raw.Length){$n=$s.Read($raw,$o,$raw.Length-$o);if($n -le 0){throw 'INSTALLER_SHORT'};$o+=$n}
 }finally{$s.Dispose()}
 $h=[Security.Cryptography.SHA256]::Create()
 try{$digest=([BitConverter]::ToString($h.ComputeHash($raw))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}
 if($digest -cne 'e006b073b5b7dbbf7bd2883cca865011b85e6e4b666bcc1abe74c8cc3a286362'){throw 'REVIEWED_SOURCE_CHANGED'}
 & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($raw))) -Mode $mode -InstallerBytes $raw
 if($null -eq (Microsoft.PowerShell.Utility\Get-Variable -Name R51BootstrapExitCode -Scope Global -ErrorAction SilentlyContinue)){throw 'BOOTSTRAP_RESULT_UNKNOWN'}
 exit ([int]$global:R51BootstrapExitCode)
}catch{
 [Console]::Error.WriteLine('R51_CHILD_FAILED_OR_UNKNOWN_KEEP_CONSOLE_AND_RECEIPT_NO_REPLAY')
 exit 2
}
