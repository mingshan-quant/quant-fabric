param(
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$Nonce,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$ManifestSHA,
  [Parameter(Mandatory=$true)][ValidateSet('inherit','control')][string]$Case
)
$ErrorActionPreference='Stop'
$Dir=Join-Path (Join-Path (Join-Path 'C:\quant-fabric-native-qualification' $Nonce) 'custody-lifetime') $Case
$Schema='qf_scratch_custody_lifetime_v1'
$stage='ENTRY'
function Plain([string]$Path) {
  $item=Get-Item -LiteralPath $Path -Force -ErrorAction Stop
  while ($item) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'reparse_refused' }
    if ($item -is [IO.FileInfo]) { $item=$item.Directory } else { $item=$item.Parent }
  }
}
function ReadJson([string]$Path) {
  Plain $Path
  if ((Get-Item -LiteralPath $Path).Length -gt 65536) { throw 'json_bound' }
  return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}
function Put([ValidateSet('ready.json','done.json','failure.json')][string]$Leaf,$Value) {
  Plain $Dir
  $bytes=[Text.Encoding]::UTF8.GetBytes(($Value | ConvertTo-Json -Depth 12 -Compress))
  if ($bytes.Length -gt 16384) { throw 'receipt_bound' }
  $stream=[IO.File]::Open((Join-Path $Dir $Leaf),[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
  try { $stream.Write($bytes,0,$bytes.Length); $stream.Flush($true) } finally { $stream.Dispose() }
}
function Same($Value) {
  if ($Value.schema -ne $Schema -or $Value.nonce -ne $Nonce -or
      $Value.manifest -ne $ManifestSHA -or $Value.case -ne $Case) { throw 'binding_changed' }
}
function SameIdentity($A,$B) {
  foreach ($key in @('volume','index_hi','index_lo','size','links','write_hi','write_lo','attributes')) {
    if ([uint64]$A.$key -ne [uint64]$B.$key) { throw 'handle_object_changed' }
  }
}
function Record {
  return @{schema=$Schema;nonce=$Nonce;manifest=$ManifestSHA;case=$Case;child=$own}
}
try {
  if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne 'S-1-5-18') { throw 'SYSTEM_required' }
  Plain $Dir
  $stage='CLOSURE'
  $manifestPath=Join-Path $PSScriptRoot 'host_native_qualification_manifest.json'
  Plain $manifestPath
  if ((Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $ManifestSHA) { throw 'manifest_changed' }
  $closure=ReadJson $manifestPath
  if ($closure.contract -ne 'host177_native_qualification_v1') { throw 'contract_changed' }
  foreach ($name in @('HostCustodyProbe.ps1','qf_host_nq_custody.py','qf_host_native_qualification.py')) {
    $file=Join-Path $PSScriptRoot $name; Plain $file; $pin=$closure.files.$name
    if (-not $pin -or (Get-Item -LiteralPath $file).Length -ne $pin.bytes -or
        (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $pin.sha256) { throw 'closure_changed' }
  }
  $stage='FIXED_SEED'
  $seed=ReadJson (Join-Path $Dir 'child-seed.json')
  Same $seed
  $count=0; if ($Case -eq 'inherit') { $count=1 }
  if (@($seed.handles).Count -ne $count) { throw 'handle_count' }
  $now=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
  if ($seed.expires_at -le $now -or $seed.expires_at - $now -gt 20) { throw 'deadline' }
  $own=@{pid=$PID;created=[string](Get-Process -Id $PID).StartTime.ToUniversalTime().ToFileTimeUtc()}
  $createdPath=Join-Path $Dir 'child-created.json'
  $watch=[Diagnostics.Stopwatch]::StartNew()
  while (-not (Test-Path -LiteralPath $createdPath)) {
    if ($watch.Elapsed.TotalSeconds -ge 5 -or [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge $seed.expires_at) { throw 'creation_receipt_UNKNOWN' }
    Start-Sleep -Milliseconds 50
  }
  $created=ReadJson $createdPath; Same $created
  if ($created.process.pid -ne $own.pid -or $created.process.created -ne $own.created) { throw 'child_identity' }
  $parent=(Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -OperationTimeoutSec 3).ParentProcessId
  if ($parent -ne $seed.driver.pid -or
      [string](Get-Process -Id $parent).StartTime.ToUniversalTime().ToFileTimeUtc() -ne $seed.driver.created) { throw 'driver_identity' }
  $nativeParent=ReadJson (Join-Path $Dir 'driver-created.json'); Same $nativeParent
  if ($nativeParent.process.pid -ne $parent -or $nativeParent.process.created -ne $seed.driver.created) { throw 'parent_record' }
  $stage='NATIVE_HANDLE_READ'
  Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class QfCustodyHandle {
  [StructLayout(LayoutKind.Sequential)] public struct FT { public uint lo,hi; }
  [StructLayout(LayoutKind.Sequential)] public struct Info {
    public uint attributes; public FT created,accessed,written;
    public uint volume,sizeHi,sizeLo,links,indexHi,indexLo;
  }
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool GetHandleInformation(IntPtr h,out uint flags);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool GetFileInformationByHandle(IntPtr h,out Info info);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool ReadFile(IntPtr h,byte[] data,uint count,out uint read,IntPtr overlapped);
  public static Info Facts(long value) {
    uint flags; Info info; IntPtr h=new IntPtr(value);
    if (!GetHandleInformation(h,out flags) || !GetFileInformationByHandle(h,out info)) throw new Win32Exception();
    if (info.links!=1 || (info.attributes & 0x410)!=0) throw new InvalidOperationException("not_plain_scratch");
    return info;
  }
  public static byte[] Read(long value) {
    byte[] data=new byte[4097]; uint count;
    if (!ReadFile(new IntPtr(value),data,4097,out count,IntPtr.Zero)) throw new Win32Exception();
    if (count>4096) throw new InvalidOperationException("scratch_body_bound");
    Array.Resize(ref data,(int)count); return data;
  }
}
'@
  function Identity([long]$Handle) {
    $v=[QfCustodyHandle]::Facts($Handle)
    return @{volume=[uint64]$v.volume;index_hi=[uint64]$v.indexHi;index_lo=[uint64]$v.indexLo;
      size=([uint64]$v.sizeHi * 4294967296 + [uint64]$v.sizeLo);links=[uint64]$v.links;
      write_hi=[uint64]$v.written.hi;write_lo=[uint64]$v.written.lo;attributes=[uint64]$v.attributes}
  }
  $proofs=@()
  foreach ($number in @($seed.handles)) {
    if ([long]$number -le 0) { throw 'invalid_handle' }
    $before=Identity ([long]$number); SameIdentity $before $seed.identity
    [byte[]]$bytes=[QfCustodyHandle]::Read([long]$number)
    $after=Identity ([long]$number); SameIdentity $after $before
    $hash=[Security.Cryptography.SHA256]::Create()
    try { $digest=([BitConverter]::ToString($hash.ComputeHash($bytes))).Replace('-','').ToLowerInvariant() }
    finally { $hash.Dispose() }
    if ($digest -ne $seed.sha256 -or $bytes.Length -ne $before.size) { throw 'same_handle_bytes_changed' }
    $proofs+=@{identity_before=$before;identity_after=$after;sha256=$digest;bytes=$bytes.Length;read_from_supplied_handle=$true}
  }
  # Raw inherited file handles deliberately stay open. No SafeHandle wrapper,
  # reopen-by-path, CloseHandle, delete, rename or file write is used for them.
  $ready=Record; $ready.proofs=@($proofs); $ready.supplied_handles_kept_open_until_process_exit=$true
  Put 'ready.json' $ready
  $stage='WAIT_FINITE_RELEASE'
  while ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -lt $seed.expires_at) {
    $releasePath=Join-Path $Dir 'release.json'
    if (Test-Path -LiteralPath $releasePath) {
      $release=ReadJson $releasePath; Same $release
      if ($release.child.pid -ne $own.pid -or $release.child.created -ne $own.created) { throw 'release_child_changed' }
      $done=Record; $done.normal_exit_requested=$true
      Put 'done.json' $done
      exit 0
    }
    Start-Sleep -Milliseconds 50
  }
  throw 'finite_deadline_UNKNOWN'
} catch {
  try { Put 'failure.json' @{schema=$Schema;nonce=$Nonce;manifest=$ManifestSHA;case=$Case;
    stage=$stage;status='UNKNOWN_NO_RETRY';error_type=$_.Exception.GetType().Name;native_pass=$false} } catch {}
  exit 23
}
