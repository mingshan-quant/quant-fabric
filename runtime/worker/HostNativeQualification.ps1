param(
  [Parameter(Mandatory=$true)]
  [ValidateSet('secure','parse','snapshot','pre_register_fault','register','parent_start','inspect','inspect_child','retire')]
  [string]$Operation,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$Nonce,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$ManifestSHA,
  [int]$ProcessId=0
)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$Root='C:\quant-fabric-native-qualification'
$Dir=Join-Path $Root $Nonce
$Name="QuantFabric NativeQualification local-01 $Nonce"
$MutexName='Global\QuantFabric.NativeQualification.local-01'
if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne 'S-1-5-18') { throw 'SYSTEM_required' }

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
  return Get-Content -LiteralPath $Path -Encoding UTF8 -Raw | ConvertFrom-Json
}
function Emit($Value) { $Value | ConvertTo-Json -Depth 15 -Compress | Write-Output }
function Put([string]$Leaf,$Value) {
  if ($Leaf -notmatch '^[A-Za-z0-9_.-]{1,64}\.json$') { throw 'receipt_name' }
  Plain $Dir
  $bytes=[Text.Encoding]::UTF8.GetBytes(($Value | ConvertTo-Json -Depth 12 -Compress))
  if ($bytes.Length -gt 65536) { throw 'receipt_bound' }
  $f=[IO.File]::Open((Join-Path $Dir $Leaf),[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
  try { $f.Write($bytes,0,$bytes.Length); $f.Flush($true) } finally { $f.Dispose() }
}
function AssertClosure {
  $path=Join-Path $PSScriptRoot 'host_native_qualification_manifest.json'
  if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $ManifestSHA) {
    throw 'qualification_manifest_changed'
  }
  $m=ReadJson $path
  if ($m.contract -ne 'host177_native_qualification_v1') { throw 'qualification_contract' }
  $names=@('qf_host_native_qualification.py','HostNativeQualification.ps1','qf_host_nq_subject.py',
    'qf_host_nq_core_subject.py','HostHandoffSubject.ps1','qf_host_nq_terminal.py',
    'qf_host_nq_custody.py','HostCustodyProbe.ps1','qf_host_nq_parent.py')
  if (@($m.files.PSObject.Properties).Count -ne $names.Count) { throw 'closure_members' }
  foreach ($n in $names) {
    $p=Join-Path $PSScriptRoot $n; Plain $p
    $pin=$m.files.$n
    if (-not $pin -or (Get-Item -LiteralPath $p).Length -ne $pin.bytes -or
        (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLowerInvariant() -ne $pin.sha256) {
      throw 'closure_member_changed'
    }
  }
}
function Process([int]$Id,[bool]$IncludeCommand=$false) {
  if ($Id -le 0) { throw 'process_id' }
  $row=Get-CimInstance Win32_Process -Filter "ProcessId=$Id" -ErrorAction Stop
  if (-not $row) { return $null }
  $p=Get-Process -Id $Id -ErrorAction Stop
  $owner=Invoke-CimMethod -InputObject $row -MethodName GetOwnerSid -ErrorAction Stop
  if ($owner.ReturnValue -ne 0) { throw 'process_owner_unknown' }
  $value=[ordered]@{pid=$Id;created=[string]$p.StartTime.ToUniversalTime().ToFileTimeUtc();
    parent_pid=[int]$row.ParentProcessId;image=[string]$row.ExecutablePath;sid=[string]$owner.Sid;session=[int]$row.SessionId}
  if ($IncludeCommand) { $value.command_line=[string]$row.CommandLine }
  return $value
}
function Chain($Own) {
  $items=@($Own)
  for ($n=0;$n -lt 5;$n++) {
    if ($items[-1].parent_pid -le 0) { break }
    $p=Process $items[-1].parent_pid
    if (-not $p) { break }
    if ($p.pid -in @($items | ForEach-Object {$_.pid})) { throw 'lineage_cycle' }
    $items+=$p
  }
  return ,$items
}
function Plan {
  $p=ReadJson (Join-Path $Dir 'plan.json')
  if ($p.nonce -ne $Nonce -or $p.contract -ne 'host177_native_qualification_v1' -or
      $p.qualification_manifest_sha256 -ne $ManifestSHA -or $p.expires_at - $p.created_at -gt 150) {
    throw 'plan_binding'
  }
  return $p
}
function Fresh($P) {
  if ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge $P.expires_at -or
      (Test-Path -LiteralPath (Join-Path $Dir 'terminal.json'))) { throw 'expired_or_terminal' }
}
function Registered {
  $svc=New-Object -ComObject 'Schedule.Service'; $svc.Connect()
  $folder=$svc.GetFolder('\')
  try { return $folder.GetTask($Name) }
  catch {
    $e=$_.Exception
    while ($e.InnerException) { $e=$e.InnerException }
    if ($e.HResult -eq -2147024894) { return $null }
    throw
  }
}
function Expected($P) {
  $py=[string]$P.python; Plain $py
  if ($py -notmatch '^[A-Za-z]:\\[^"\r\n]+\.exe$' -or
      (Get-Item -LiteralPath $py).Length -ne $P.python_identity.object.size -or
      (Get-Item -LiteralPath $py).Length -gt 134217728 -or
      (Get-FileHash -LiteralPath $py -Algorithm SHA256).Hash.ToLowerInvariant() -ne $P.python_identity.sha256) {
    throw 'interpreter_identity'
  }
  $helper=Join-Path $PSScriptRoot 'qf_host_native_qualification.py'
  return @{Execute=$py;Args=('-I -S -B "{0}" --role inert --nonce {1} --manifest {2}' -f $helper,$Nonce,$ManifestSHA)}
}
function Checked($P) {
  $e=Expected $P
  $t=Get-ScheduledTask -TaskPath '\' -TaskName $Name -ErrorAction Stop
  $end=[DateTimeOffset]::FromUnixTimeSeconds([long]$P.expires_at)
  if (@($t.Actions).Count -ne 1 -or $t.Actions[0].Execute -ne $e.Execute -or
      $t.Actions[0].Arguments -ne $e.Args -or $t.Actions[0].WorkingDirectory -ne $PSScriptRoot -or
      $t.Principal.UserId -notin @('SYSTEM','S-1-5-18') -or
      $t.Settings.MultipleInstances -ne 'IgnoreNew' -or $t.Settings.ExecutionTimeLimit -ne 'PT3M' -or
      $t.Settings.RestartCount -ne 0 -or
      $t.Settings.DeleteExpiredTaskAfter -ne 'PT1M' -or @($t.Triggers).Count -ne 1 -or
      $t.Triggers[0].CimClass.CimClassName -ne 'MSFT_TaskBootTrigger' -or
      $t.Triggers[0].Repetition.Interval -or [DateTimeOffset]::Parse($t.Triggers[0].EndBoundary) -ne $end -or
      $t.Description -ne "Inert native qualification $Nonce $ManifestSHA") { throw 'synthetic_definition_drift' }
  return $t
}
function Status($P) {
  $task=Registered
  if ($null -eq $task) { return @{status='ABSENT';count=0;definition_verified=$false} }
  $null=Checked $P
  $count=@($task.GetInstances(0)).Count
  if ($count -gt 1) { throw 'synthetic_instance_bound' }
  $state='PRESENT_STOPPED'; if ($count -gt 0) { $state='PRESENT_RUNNING' }
  return @{status=$state;count=$count;definition_verified=$true}
}
AssertClosure
if ($Operation -eq 'secure') {
  if (-not (Test-Path -LiteralPath $Root)) {
    New-Item -ItemType Directory -Path $Root -ErrorAction Stop | Out-Null
    $acl=New-Object Security.AccessControl.DirectorySecurity
    $acl.SetSecurityDescriptorSddlForm('O:SYG:SYD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')
    Set-Acl -LiteralPath $Root -AclObject $acl
  }
  Plain $Root; $acl=Get-Acl -LiteralPath $Root
  if (-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne 'S-1-5-18') {
    throw 'scratch_ACL_required'
  }
  $allowedSids=@()
  foreach ($rule in $acl.Access) {
    if ($rule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin @('S-1-5-18','S-1-5-32-544') -or
        $rule.AccessControlType -ne 'Allow' -or
        ($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -ne
        [Security.AccessControl.FileSystemRights]::FullControl) { throw 'scratch_ACL_broad_or_insufficient' }
    $allowedSids+=$rule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
  }
  if ('S-1-5-18' -notin $allowedSids -or 'S-1-5-32-544' -notin $allowedSids) { throw 'scratch_ACL_missing_owner' }
  Emit @{secure=$true}; exit 0
}
$plan=Plan
if ($Operation -eq 'parse') {
  foreach ($name in @('HostHandoffSubject.ps1','HostNativeQualification.ps1','HostCustodyProbe.ps1')) {
    $tokens=$null; $errors=$null
    $null=[System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot $name),[ref]$tokens,[ref]$errors)
    if (@($errors).Count -ne 0) { throw 'native_parser_error' }
  }
  Emit @{parse_ok=$true;PSVersion=[string]$PSVersionTable.PSVersion;pointer_size=[IntPtr]::Size}; exit 0
}
if ($Operation -eq 'snapshot') {
  if ($ProcessId -ne $plan.worker_pid) { throw 'fixed_original_pid' }
  $worker=Process $ProcessId $true
  if (-not $worker -or $worker.sid -ne 'S-1-5-18') { throw 'original_worker_missing' }
  # Stop at the original PowerShell Host, not shared service/system ancestors.
  $chain=@(Process $ProcessId)
  $hostFound=$false
  for ($n=0;$n -lt 5;$n++) {
    $p=Process $chain[-1].parent_pid $true
    if (-not $p) { throw 'original_host_ancestry_missing' }
    $isHost=([IO.Path]::GetFileName($p.image) -eq 'powershell.exe' -and $p.command_line -match 'WorkerHost\.ps1')
    $p.Remove('command_line'); $chain+=$p
    if ($isHost) { $hostFound=$true; break }
  }
  if (-not $hostFound) { throw 'original_host_not_found_in_bound' }
  Emit @{worker=$worker;chain=$chain}; exit 0
}
if ($Operation -eq 'inspect') { Emit (Status $plan); exit 0 }
if ($Operation -eq 'inspect_child') {
  $record=ReadJson (Join-Path $Dir 'child-started.json')
  $own=Process $record.pid $true
  if (-not $own -or $own.created -ne $record.created -or $own.sid -ne 'S-1-5-18' -or $own.session -ne 0) {
    throw 'child_identity_unknown'
  }
  $null=Checked $plan; $task=Registered; $instances=@($task.GetInstances(0))
  if ($instances.Count -ne 1) { throw 'one_synthetic_instance_required' }
  $chain=Chain (Process $record.pid)
  if ([int]$instances[0].EnginePID -notin @($chain | ForEach-Object {$_.pid})) { throw 'scheduler_ancestry_unproven' }
  $old=ReadJson (Join-Path $Dir 'parent-chain.json')
  foreach ($p in $chain) {
    foreach ($prior in $old.chain) {
      if ($p.pid -eq $prior.pid -and $p.created -eq $prior.created) { throw 'not_outside_original_chain' }
    }
  }
  $launcher=ReadJson (Join-Path $Dir 'launcher.json')
  $live=Process $launcher.pid
  if ($live -and $live.created -eq $launcher.created) { throw 'representative_parent_still_alive' }
  Emit @{proof_ok=$true;child=$own;chain=$chain;engine_pid=[int]$instances[0].EnginePID;
    instance_guid=[string]$instances[0].InstanceGuid;launcher_exited=$true}; exit 0
}
$mutex=New-Object Threading.Mutex($false,$MutexName)
$held=$false
try {
  try { $held=$mutex.WaitOne(5000) }
  catch [Threading.AbandonedMutexException] { $held=$true }
  if (-not $held) { throw 'synthetic_mutex_busy' }
  if ($Operation -eq 'retire') {
    $status=Status $plan
    if ($status.status -eq 'PRESENT_RUNNING') { throw 'active_synthetic_instance_preserved' }
    if (-not (Test-Path -LiteralPath (Join-Path $Dir 'terminal.json'))) {
      Put 'terminal.json' @{nonce=$Nonce;manifest=$ManifestSHA;phase='NO_MORE_EXECUTION'}
    }
    $terminal=ReadJson (Join-Path $Dir 'terminal.json')
    if ($terminal.nonce -ne $Nonce -or $terminal.manifest -ne $ManifestSHA -or
        $terminal.phase -ne 'NO_MORE_EXECUTION') { throw 'terminal_owner_required' }
    if ($status.status -eq 'PRESENT_STOPPED') {
      Unregister-ScheduledTask -TaskName $Name -TaskPath '\' -Confirm:$false -ErrorAction Stop
    }
    if ((Status $plan).status -ne 'ABSENT') { throw 'retirement_unknown' }
    Emit @{retired=$true}; exit 0
  }
  Fresh $plan
  if ($Operation -eq 'pre_register_fault') {
    if ((Status $plan).status -ne 'ABSENT') { throw 'pre_fault_requires_absence' }
    Emit @{injected='BEFORE_REGISTER';registered=$false}; exit 23
  }
  if ($Operation -eq 'register') {
    if ((Status $plan).status -ne 'ABSENT') { throw 'existing_object_reconcile_only' }
    $intent=ReadJson (Join-Path $Dir 'registration-intent.json')
    if ($intent.nonce -ne $Nonce -or $intent.max_attempts -ne 1) { throw 'registration_intent' }
    Put 'registration-native-spent.json' @{nonce=$Nonce;registration_attempt=1}
    $e=Expected $plan
    $action=New-ScheduledTaskAction -Execute $e.Execute -Argument $e.Args -WorkingDirectory $PSScriptRoot
    $trigger=New-ScheduledTaskTrigger -AtStartup
    $trigger.EndBoundary=[DateTimeOffset]::FromUnixTimeSeconds([long]$plan.expires_at).UtcDateTime.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 3) `
      -DeleteExpiredTaskAfter (New-TimeSpan -Minutes 1) `
      -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $principal=New-ScheduledTaskPrincipal -UserId SYSTEM -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName $Name -TaskPath '\' -Action $action -Trigger $trigger -Settings $settings `
      -Principal $principal -Description "Inert native qualification $Nonce $ManifestSHA" -ErrorAction Stop | Out-Null
    $null=Checked $plan
    Emit @{registered=$true;task_name=$Name}; exit 0
  }
  if ($Operation -eq 'parent_start') {
    if ((Status $plan).status -ne 'PRESENT_STOPPED') { throw 'single_start_requires_stopped' }
    Put 'start-native-spent.json' @{nonce=$Nonce;start_attempt=1}
    Put 'launcher.json' @{pid=$PID;created=[string](Get-Process -Id $PID).StartTime.ToUniversalTime().ToFileTimeUtc()}
    Start-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction Stop
    # Intentional loss AFTER the single API call, never interpreted as no physical start.
    exit 23
  }
  throw 'fixed_operation_required'
} finally {
  if ($held) { $mutex.ReleaseMutex() }
  $mutex.Dispose()
}
