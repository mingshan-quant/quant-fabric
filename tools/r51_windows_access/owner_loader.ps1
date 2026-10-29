# Paste these reviewed bytes into a fresh elevated Windows PowerShell 5.1 console.
# Do not execute this loader by path from the user-writable D: stage.
$mode='Apply' # Only change to Recover after Main inspects the saved receipt.
$path='D:\qf_thin\handoff\r51-windows-access\bootstrap.ps1'
$s=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
try{
    if($s.Length -le 0 -or $s.Length -gt 100000){throw 'INSTALLER_BOUND'}
    $raw=New-Object byte[] ([int]$s.Length);$o=0
    while($o -lt $raw.Length){$n=$s.Read($raw,$o,$raw.Length-$o);if($n -le 0){throw 'INSTALLER_SHORT'};$o+=$n}
}finally{$s.Dispose()}
$h=[Security.Cryptography.SHA256]::Create()
try{$digest=([BitConverter]::ToString($h.ComputeHash($raw))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}
if($digest -cne '561946410dca9afc19aab2bf278f584022b0192f329226f20570cb5d8f4790db'){throw 'REVIEWED_SOURCE_CHANGED'}
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($raw))) -Mode $mode -InstallerBytes $raw
