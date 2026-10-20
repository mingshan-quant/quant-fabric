param(
  [Parameter(Mandatory=$true)]
  [ValidateSet("secure","snapshot","register","registration_status","selfproof","task_state","disable","restore","start","retire","process")]
  [string]$Operation,
  [ValidatePattern("^[0-9a-f]{32}$")][string]$IntentId,
  [int]$ProcessId = 0
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
$Root = "C:\quant-fabric\workers\local-01\work\host_handoff"
$TaskName = "QuantFabric WorkerHost local-01"
$TaskPath = "\"
$RecoveryName = "QuantFabric HostHandoff local-01 $IntentId"
$Sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
if ($Sid -ne "S-1-5-18") { throw "SYSTEM_required" }

function Plain([string]$Path) {
  $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
  while ($item) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "reparse_path" }
    if ($item -is [IO.FileInfo]) { $item = $item.Directory } else { $item = $item.Parent }
  }
}
function Emit($Value) { $Value | ConvertTo-Json -Depth 12 -Compress | Write-Output }
function Process([int]$Number) {
  if ($Number -le 0) { throw "process_id" }
  $row = Get-CimInstance Win32_Process -Filter "ProcessId=$Number" -ErrorAction Stop
  if (-not $row) { return $null }
  $p = Get-Process -Id $Number -ErrorAction Stop
  $owner = Invoke-CimMethod -InputObject $row -MethodName GetOwnerSid -ErrorAction Stop
  if ($owner.ReturnValue -ne 0) { throw "process_owner_unknown" }
  return [ordered]@{pid=$Number; created=[string]$p.StartTime.ToUniversalTime().ToFileTimeUtc();
    parent_pid=[int]$row.ParentProcessId; image=[string]$row.ExecutablePath;
    command_line=[string]$row.CommandLine; session_id=[int]$row.SessionId; sid=[string]$owner.Sid}
}
function ExistingTask {
  $t = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop
  if (@($t.Actions).Count -ne 1 -or $t.Principal.UserId -notin @("SYSTEM","S-1-5-18") -or
      $t.Settings.MultipleInstances -ne "IgnoreNew" -or
      $t.Settings.ExecutionTimeLimit -ne "PT0S") { throw "original_task_contract" }
  $xml = Export-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop
  return [ordered]@{xml=$xml; enabled=[bool]$t.Settings.Enabled; state=[string]$t.State;
    execute=[string]$t.Actions[0].Execute; arguments=[string]$t.Actions[0].Arguments;
    working_directory=[string]$t.Actions[0].WorkingDirectory}
}
function DefinitionHash([string]$Text) {
  $x = New-Object System.Xml.XmlDocument
  $x.PreserveWhitespace = $false
  $x.XmlResolver = $null
  $x.LoadXml($Text)
  $namespace = "http://schemas.microsoft.com/windows/2004/02/mit/task"
  $task = $x.DocumentElement
  if ($null -eq $task -or $null -ne $x.DocumentType -or
      $task.LocalName -cne "Task" -or $task.NamespaceURI -cne $namespace) {
    throw "original_task_contract"
  }
  $settings = @($task.SelectNodes("./*[local-name()='Settings']"))
  if ($settings.Count -ne 1 -or $settings[0].NamespaceURI -cne $namespace) {
    throw "original_task_contract"
  }
  $nodes = @($settings[0].SelectNodes("./*[local-name()='Enabled']"))
  if ($nodes.Count -gt 1) { throw "task_enabled_node" }
  if ($nodes.Count -eq 1) {
    $enabled = $nodes[0]
    if ($enabled.NamespaceURI -cne $namespace -or $enabled.SelectNodes("./*").Count -ne 0 -or
        @("true","false","1","0") -cnotcontains $enabled.InnerText.Trim()) {
      throw "task_enabled_node"
    }
    $null = $settings[0].RemoveChild($enabled)
  } else {
    $enabled = $x.CreateElement($settings[0].Prefix, "Enabled", $namespace)
  }
  # Settings is xs:all. Canonicalize only this approved mutable field and its
  # position; omitted/default true and either explicit boolean hash equally.
  $enabled.InnerText = "ENABLED_FIELD_EXCLUDED"
  $null = $settings[0].AppendChild($enabled)
  $raw = [Text.Encoding]::UTF8.GetBytes($x.OuterXml)
  $hash = [Security.Cryptography.SHA256]::Create()
  try { return ([BitConverter]::ToString($hash.ComputeHash($raw))).Replace("-","").ToLowerInvariant() }
  finally { $hash.Dispose() }
}

function Intent {
  if (-not $IntentId) { throw "intent_required" }
  $p = Join-Path (Join-Path $Root $IntentId) "intent.json"
  Plain $p
  $f = Get-Item -LiteralPath $p
  if ($f.Length -gt 65536) { throw "intent_bound" }
  $v = Get-Content -LiteralPath $p -Raw | ConvertFrom-Json
  if ($v.contract -ne "worker_host_handoff_local_v1" -or $v.intent_id -ne $IntentId -or
      $v.node_id -ne "local-01") { throw "intent_scope" }
  return $v
}
function CheckedTask($I) {
  $s = ExistingTask
  $s.definition_sha256 = DefinitionHash $s.xml
  if ($s.definition_sha256 -ne $I.binding.task.definition_sha256) { throw "task_definition_drift" }
  return $s
}
function Phase($I) {
  $dir = Join-Path $Root $IntentId
  $intentHash = (Get-FileHash -LiteralPath (Join-Path $dir "intent.json") -Algorithm SHA256).Hash.ToLowerInvariant()
  $previous = $null
  $state = $null
  $gap = $false
  for ($n = 1; $n -le 48; $n++) {
    $path = Join-Path $dir ("phase-{0:D2}.json" -f $n)
    if (-not (Test-Path -LiteralPath $path)) { $gap = $true; continue }
    if ($gap) { throw "journal_gap" }
    Plain $path
    if ((Get-Item -LiteralPath $path).Length -gt 65536) { throw "journal_bound" }
    $v = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    if ($v.previous_sha256 -ne $previous -or $v.state.seq -ne $n -or
        $v.state.intent_sha256 -ne $intentHash) { throw "journal_binding" }
    $state = $v.state
    $previous = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
  }
  return $state
}
function RecoveryExpected($I) {
  $python = [string]$I.binding.python
  $helper = Join-Path $PSScriptRoot "qf_host_handoff.py"
  Plain $helper
  Plain $python
  if ($python -notmatch '^C:\\quant-fabric\\[^"\r\n]+\\python(?:\.exe|3\.exe)$' -or
      $helper.Contains('"')) { throw "fixed_interpreter_path" }
  if ((Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash.ToLowerInvariant() -ne
      $I.binding.helper_sha256) { throw "helper_source_drift" }
  $before = Get-Item -LiteralPath $python
  if ($before.Length -gt 134217728 -or $before.Length -ne $I.binding.python_identity.object.size) {
    throw "interpreter_bound"
  }
  $digest = (Get-FileHash -LiteralPath $python -Algorithm SHA256).Hash.ToLowerInvariant()
  $after = Get-Item -LiteralPath $python
  if ($digest -ne $I.binding.python_identity.sha256 -or $before.Length -ne $after.Length -or
      $before.LastWriteTimeUtc -ne $after.LastWriteTimeUtc) { throw "interpreter_drift" }
  return @{Execute=$python; Arguments=('-I -S -B "{0}" --intent {1}' -f $helper,$IntentId)}
}
function CheckedRecovery($I) {
  $e = RecoveryExpected $I
  $t = Get-ScheduledTask -TaskPath "\" -TaskName $RecoveryName -ErrorAction Stop
  if (@($t.Actions).Count -ne 1 -or $t.Actions[0].Execute -ne $e.Execute -or
      $t.Actions[0].Arguments -ne $e.Arguments -or
      $t.Principal.UserId -notin @("SYSTEM","S-1-5-18") -or
      $t.Settings.MultipleInstances -ne "IgnoreNew" -or
      $t.Settings.ExecutionTimeLimit -ne "PT20M" -or $t.Settings.RestartCount -ne 3 -or
      $t.Settings.RestartInterval -ne "PT1M" -or @($t.Triggers).Count -ne 1 -or
      $t.Triggers[0].CimClass.CimClassName -ne "MSFT_TaskBootTrigger" -or
      $t.Triggers[0].Repetition.Interval -or $t.Actions[0].WorkingDirectory -ne $PSScriptRoot -or
      $t.Description -ne "Finite original maintenance intent $IntentId; no new business task") {
    throw "recovery_activation_drift"
  }
  return $t
}
function RegisteredRecovery {
  $service = New-Object -ComObject "Schedule.Service"
  $service.Connect()
  $folder = $service.GetFolder("\")
  try { return $folder.GetTask($RecoveryName) }
  catch {
    $errorObject = $_.Exception
    while ($errorObject.InnerException) { $errorObject = $errorObject.InnerException }
    # Only FILE_NOT_FOUND from this exact GetTask is evidence of absence.
    if ($errorObject.HResult -eq -2147024894) { return $null }
    throw
  }
}
function RegistrationStatus($I) {
  $registered = RegisteredRecovery
  $count = 0
  $verified = $false
  $status = "ABSENT"
  if ($null -ne $registered) {
    $null = CheckedRecovery $I
    $count = @($registered.GetInstances(0)).Count
    if ($count -gt 8) { throw "registration_instance_bound" }
    $verified = $true
    $status = "PRESENT_STOPPED"
    if ($count -gt 0) { $status = "PRESENT_RUNNING" }
  }
  $intentPath = Join-Path (Join-Path $Root $IntentId) "intent.json"
  $intentHash = (Get-FileHash -LiteralPath $intentPath -Algorithm SHA256).Hash.ToLowerInvariant()
  return [ordered]@{schema="host_handoff_registration_observation_v1";intent_id=$IntentId;
    intent_sha256=$intentHash;status=$status;instance_count=$count;definition_verified=$verified}
}
if ($Operation -eq "secure") {
  if (-not (Test-Path -LiteralPath $Root)) {
    New-Item -ItemType Directory -Path $Root -ErrorAction Stop | Out-Null
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetSecurityDescriptorSddlForm("O:SYG:SYD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)")
    Set-Acl -LiteralPath $Root -AclObject $acl
  }
  Plain $Root
  $acl = Get-Acl -LiteralPath $Root
  if (-not $acl.AreAccessRulesProtected -or
      $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne "S-1-5-18") {
    throw "private_control_ACL_required"
  }
  $systemFull = $false
  foreach ($rule in $acl.Access) {
    $id = $rule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
    if ($id -notin @("S-1-5-18","S-1-5-32-544")) { throw "unexpected_control_ACL" }
    if ($rule.AccessControlType -ne "Allow") { throw "unexpected_control_deny" }
    if ($id -eq "S-1-5-18" -and
        ($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq
        [Security.AccessControl.FileSystemRights]::FullControl) { $systemFull = $true }
  }
  if (-not $systemFull) { throw "SYSTEM_control_access_required" }
  Emit @{ok=$true; owner_sid=$Sid}; exit 0
}
if ($Operation -eq "process") { Emit (Process $ProcessId); exit 0 }
if ($Operation -eq "snapshot") {
  $s = ExistingTask
  $s.definition_sha256 = DefinitionHash $s.xml
  Emit @{task=$s; process=(Process $ProcessId); owner_sid=$Sid}; exit 0
}
$i = Intent
if ($Operation -eq "register") {
  # Serialize the only registration attempt with Python reconciliation and helper ticks.
  $mutex = New-Object Threading.Mutex($false,"Global\QuantFabric.HostHandoff.local-01")
  $held = $false
  try {
  try { $held = $mutex.WaitOne(30000) }
  catch [Threading.AbandonedMutexException] { $held = $true }
  if (-not $held) { throw "registration_mutex_timeout" }
  $phase = Phase $i
  if ($phase -or [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge $i.admit_until) {
    throw "register_not_fresh"
  }
  $existing = RegisteredRecovery
  if ($null -ne $existing) { throw "existing_activation_requires_reconciliation" }
  $e = RecoveryExpected $i
  $action = New-ScheduledTaskAction -Execute $e.Execute -Argument $e.Arguments -WorkingDirectory $PSScriptRoot
  # Dormant per-intent recovery persists beyond admission expiry, until safe cleanup.
  # No repetition trigger, no permanent supervisor; each process invocation is finite.
  $trigger = New-ScheduledTaskTrigger -AtStartup
  $options = @{MultipleInstances="IgnoreNew"; StartWhenAvailable=$true;
    ExecutionTimeLimit=(New-TimeSpan -Minutes 20); RestartCount=3;
    RestartInterval=(New-TimeSpan -Minutes 1); AllowStartIfOnBatteries=$true;
    DontStopIfGoingOnBatteries=$true}
  $settings = New-ScheduledTaskSettingsSet @options
  $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
  $registration = @{TaskPath="\";TaskName=$RecoveryName;Action=$action;Trigger=$trigger;
    Settings=$settings;Principal=$principal;ErrorAction="Stop";
    Description="Finite original maintenance intent $IntentId; no new business task"}
  $launcher = [ordered]@{pid=$PID; created=[string](Get-Process -Id $PID).StartTime.ToUniversalTime().ToFileTimeUtc()}
  $bytes = [Text.Encoding]::UTF8.GetBytes(($launcher | ConvertTo-Json -Compress))
  $p = Join-Path (Join-Path $Root $IntentId) "launcher.json"
  $f = [IO.File]::Open($p,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
  try { $f.Write($bytes,0,$bytes.Length); $f.Flush($true) } finally { $f.Dispose() }
  Register-ScheduledTask @registration | Out-Null
  $null = CheckedRecovery $i
  Start-ScheduledTask -TaskPath "\" -TaskName $RecoveryName -ErrorAction Stop
  Emit @{registered=$true; task_name=$RecoveryName; launcher=$launcher}
  } finally {
    if ($held) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
  }
  exit 0
}
if ($Operation -eq "registration_status") { Emit (RegistrationStatus $i); exit 0 }
if ($Operation -eq "selfproof") {
  $null = CheckedRecovery $i
  $service = New-Object -ComObject "Schedule.Service"
  $service.Connect()
  $registered = $service.GetFolder("\").GetTask($RecoveryName)
  $instances = @($registered.GetInstances(0))
  if ($instances.Count -ne 1) { throw "one_recovery_instance_required" }
  $own = Process $ProcessId
  if (-not $own -or $own.sid -ne "S-1-5-18" -or
      $own.image -ne $i.binding.interpreter_mapping.process_image.path) {
    throw "helper_process_binding"
  }
  $lineage = @($own)
  for ($n = 0; $n -lt 5 -and $lineage[-1].pid -ne [int]$instances[0].EnginePID; $n++) {
    $parent = Process $lineage[-1].parent_pid
    if (-not $parent -or $parent.pid -in @($lineage | ForEach-Object {$_.pid})) {
      throw "scheduler_lineage_unknown"
    }
    $lineage += $parent
  }
  $launcherPath = Join-Path (Join-Path $Root $IntentId) "launcher.json"
  Plain $launcherPath
  if ((Get-Item -LiteralPath $launcherPath).Length -gt 1024) { throw "launcher_bound" }
  $launcher = Get-Content -LiteralPath $launcherPath -Raw | ConvertFrom-Json
  $liveLauncher = Process $launcher.pid
  $exited = -not $liveLauncher -or $liveLauncher.created -ne $launcher.created
  Emit @{engine_pid=[int]$instances[0].EnginePID; task_instance=[string]$instances[0].InstanceGuid;
    process=$own; lineage=$lineage; launcher_exited=$exited; owner_sid=$Sid; recovery_registered=$true}
  exit 0
}
if ($Operation -eq "retire") {
  $phase = Phase $i
  if ($phase.phase -notin @("ADOPTED","ABORTED_OLD_HEALTHY","ABORTED_BEFORE_ACTIVATION")) { throw "retire_phase" }
  $status = RegistrationStatus $i
  if ($status.status -ne "ABSENT") {
    Unregister-ScheduledTask -TaskPath "\" -TaskName $RecoveryName -Confirm:$false -ErrorAction Stop
  }
  if ((RegistrationStatus $i).status -ne "ABSENT") { throw "retirement_unconfirmed" }
  Emit @{retired=$true}; exit 0
}
$s = CheckedTask $i
if ($Operation -ne "task_state") {
  $phase = Phase $i
  if (-not $phase) { throw "phase_required_before_effect" }
  if ($Operation -eq "disable" -and ($phase.phase -ne "DISABLE_INTENT" -or
      $phase.scheduler_owned -ne $true -or
      [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge $i.admit_until)) { throw "disable_phase" }
  if ($Operation -eq "restore" -and ($phase.phase -notin @("RECOVERING","START_UNKNOWN","WAIT_NEW") -or
      $phase.scheduler_owned -ne $true)) { throw "restore_phase" }
  if ($Operation -eq "start" -and ($phase.phase -ne "START_UNKNOWN" -or
      $phase.start_attempted -ne $true -or
      (Test-Path -LiteralPath "C:\quant-fabric\workers\local-01\work\worker_host_stop_requested.json"))) {
    throw "start_phase"
  }
}
if ($Operation -eq "disable" -and $s.enabled) {
  Disable-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop | Out-Null
}
elseif ($Operation -eq "restore" -and -not $s.enabled) {
  if ($i.binding.task.enabled -ne $true) { throw "original_enabled_required" }
  Enable-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop | Out-Null
}
elseif ($Operation -eq "start") {
  if (-not $s.enabled) { throw "task_disabled" }
  if ($s.state -notin @("Running","Queued")) {
    Start-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop
  }
}
$after = CheckedTask $i
Emit $after
