# Read-only local evidence collection. No service control, credentials, or engine calls.
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows local-01 only' }
$Target = 'root-ascent-20260909-v10-calendar-control-001'
$Probe = 'root-ascent-20260909-v10-claim-transport-canary-001'
$Base = 'C:\quant-fabric\workers\local-01'
if (!(Test-Path -LiteralPath $Base -PathType Container)) { throw 'Expected Worker root absent; do not substitute another machine' }
$Errors = [System.Collections.Generic.List[object]]::new()
$Files = [System.Collections.Generic.List[object]]::new()
$Lines = [System.Collections.Generic.List[object]]::new()
$States = [System.Collections.Generic.List[object]]::new()
function SafeText([string]$Text) {
  if ($Text -match '(?i)token|secret|password|authorization|api[_-]?key|bearer|https?://') { return '[REDACTED_SENSITIVE_LINE]' }
  if ($Text.Length -gt 2000) { $Text = $Text.Substring(0,2000) + '[TRUNCATED]' }
  return ($Text -replace '[\x00-\x08\x0b\x0c\x0e-\x1f]', ' ')
}
function Meta($File, [string]$Role) {
  if ($File.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'File reparse point not read' }
  if ($File.Length -gt 67108864) { throw 'File exceeds 64MiB bound' }
  $Hash = (Get-FileHash -LiteralPath $File.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
  $Files.Add([ordered]@{role=$Role;path=$File.FullName;bytes=$File.Length;last_write_utc=$File.LastWriteTimeUtc.ToString('o');sha256=$Hash})
}
foreach ($Dir in @('work','logs','evidence','outbox\results','outbox\evidence')) {
  $Path = Join-Path $Base $Dir
  try {
    $Items = @(Get-ChildItem -LiteralPath $Path -File -ErrorAction Stop | Select-Object -First 5000)
    foreach ($File in $Items) {
      $IsLog = $File.Name -like 'worker_local-01.log*'
      $IsState = $File.Name -in @('active_task_state.json','worker_runtime_identity.json')
      $IsTarget = $File.Name.Contains($Target) -or $File.Name.Contains($Probe)
      if (!($IsLog -or $IsState -or $IsTarget)) { continue }
      try {
        Meta $File $Dir
        if ($IsState) {
          $Obj = Get-Content -LiteralPath $File.FullName -Raw | ConvertFrom-Json
          $Safe = [ordered]@{path=$File.FullName}
          foreach ($Key in @('schema_version','node_id','task_id','task_type','phase','runtime_instance_id','runtime_pid','updated_at','result_status')) {
            if ($null -ne $Obj.$Key) { $Safe[$Key] = SafeText ([string]$Obj.$Key) }
          }
          $States.Add($Safe)
        }
        if ($IsLog) {
          $InputStream = [IO.File]::Open($File.FullName,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::ReadWrite)
          $Gzip = $null; $Reader = $null
          try {
            if ($File.Extension -eq '.gz') {
              $Gzip = [IO.Compression.GzipStream]::new($InputStream,[IO.Compression.CompressionMode]::Decompress)
              $Reader = [IO.StreamReader]::new($Gzip)
            } else { $Reader = [IO.StreamReader]::new($InputStream) }
            $Number=0; $Chars=0
            while (!$Reader.EndOfStream -and $Chars -lt 67108864 -and $Lines.Count -lt 1200) {
              $Line=$Reader.ReadLine();$Number++;$Chars += $Line.Length
              # Include both UTC and local BJT window; preserve reported timezone ambiguity.
              if ($Line.Contains($Target) -or $Line.Contains($Probe) -or $Line -match '^2026-09-(10T1[67]|11T0[01]):') {
                $Lines.Add([ordered]@{path=$File.FullName;line=$Number;text=(SafeText $Line)})
              }
            }
            if (!$Reader.EndOfStream) { $Errors.Add(@{path=$File.FullName;kind='READ_BOUND_REACHED_NOT_COMPLETE'}) }
          } finally { if ($Reader) { $Reader.Dispose() }; if ($Gzip) { $Gzip.Dispose() }; $InputStream.Dispose() }
        }
      } catch { $Errors.Add(@{path=$File.FullName;kind=$_.Exception.GetType().Name;message=(SafeText $_.Exception.Message)}) }
    }
    if ($Items.Count -eq 5000) { $Errors.Add(@{path=$Path;kind='DIRECTORY_BOUND_REACHED_NOT_COMPLETE'}) }
  } catch { $Errors.Add(@{path=$Path;kind=$_.Exception.GetType().Name;message=(SafeText $_.Exception.Message)}) }
}
$RunDir = Join-Path 'C:\quant-fabric\freqtrade\user_data\backtest_results\quant_fabric_structured' $Target
try {
  foreach ($File in @(Get-ChildItem -LiteralPath $RunDir -File -ErrorAction Stop | Select-Object -First 100)) { Meta $File 'original_engine_run_inventory_no_raw_export' }
} catch { $Errors.Add(@{path=$RunDir;kind=$_.Exception.GetType().Name;message=(SafeText $_.Exception.Message)}) }
$Result = [ordered]@{
  schema='claim_custody_local_readonly_v1';task_id=$Target;probe_task_id=$Probe;
  collected_at=[DateTime]::UtcNow.ToString('o');hostname=$env:COMPUTERNAME;
  identity=[Security.Principal.WindowsIdentity]::GetCurrent().Name;
  original_economic_task_reexecuted=$false;services_changed=$false;credentials_read=$false;
  raw_logs_retained_locally=$true;output_contains_redacted_excerpts_only=$true;
  coverage='bounded known Worker roots; missing/denied/limit is not proof of non-execution';
  files=$Files.ToArray();states=$States.ToArray();log_lines=$Lines.ToArray();gaps=$Errors.ToArray()
}
$Out = Join-Path ([Environment]::GetFolderPath('Desktop')) ('claim-custody-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ') + '.json')
if (Test-Path -LiteralPath $Out) { throw 'Output collision; do not overwrite' }
$Utf8 = [Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText($Out,($Result | ConvertTo-Json -Depth 10),$Utf8)
Write-Output ('READ_ONLY_EVIDENCE=' + $Out)
Write-Output ('SHA256=' + (Get-FileHash -LiteralPath $Out -Algorithm SHA256).Hash.ToLowerInvariant())
