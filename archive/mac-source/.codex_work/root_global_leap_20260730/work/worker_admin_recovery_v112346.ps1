param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId
)

$ErrorActionPreference = "Stop"
$PackageSha256 = "a4b28c213f64df092380ccafa5ed1b4a0c976a728c370053457cfb1d49b77552"
$ManifestSha256 = "90148b4bde739834c6e116e83e8efbedac810f86676992bd9b87f5dad16102c7"
$SourceSha256 = "c2de67a64f188866dd15032486e2d2efa16e54e9f204ef77f6cbcad5642884e4"
$WorkerVersion = "1.1.23.46"
$BaseUrl = "http://47.239.19.85:18080/api/package"
$PackageUrl = "$BaseUrl/local-worker-client_windows_v1.zip"
$ManifestUrl = "$BaseUrl/local-worker-client_windows_v1_manifest.json"
$BaseDir = "C:\quant-fabric\workers\$NodeId"
$ConfigPath = Join-Path $BaseDir "worker_config.$NodeId.json"
$WorkDir = Join-Path $BaseDir "work"
$ActiveTaskStatePath = Join-Path $WorkDir "active_task_state.json"
$PendingReleasePath = Join-Path $WorkDir "pending_worker_release.json"
$RuntimeIdentityPath = Join-Path $WorkDir "worker_runtime_identity.json"
$HandoffStamp = Get-Date -Format "yyyyMMddTHHmmssZ"
$HandoffArchive = "C:\quant-fabric\rollback\worker-admin-handoff-$NodeId-$HandoffStamp"
$TempRoot = Join-Path $env:TEMP "quant-fabric-admin-recovery-$NodeId-$([Guid]::NewGuid().ToString('N'))"
$ZipPath = Join-Path $TempRoot "worker.zip"
$ManifestPath = Join-Path $TempRoot "manifest.json"
$ExtractDir = Join-Path $TempRoot "package"

function Assert-Administrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = New-Object Security.Principal.WindowsPrincipal($Identity)
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Administrator PowerShell is required"
    }
}

function Assert-SafeWorkerHandoff {
    if (-not (Test-Path $ActiveTaskStatePath)) { return }
    $Item = Get-Item -Path $ActiveTaskStatePath -ErrorAction Stop
    $FileAgeSeconds = ((Get-Date).ToUniversalTime() - $Item.LastWriteTimeUtc).TotalSeconds
    try {
        $State = Get-Content -Raw -Path $ActiveTaskStatePath | ConvertFrom-Json
    } catch {
        if ($FileAgeSeconds -le 600) {
            throw "fresh active task state is unreadable; refusing worker handoff"
        }
        return
    }
    $Phase = [string]$State.phase
    $UpdatedAt = [string]$State.updated_at
    $StateAgeSeconds = $FileAgeSeconds
    if ($UpdatedAt) {
        try {
            $StateAgeSeconds = ((Get-Date).ToUniversalTime() - ([DateTimeOffset]::Parse($UpdatedAt).UtcDateTime)).TotalSeconds
        } catch { }
    }
    $ActivePhases = @(
        "CLAIMED", "RUNNING", "RUNNING_CHECKPOINT", "COMMITTING",
        "RESULT_QUEUED", "WAITING_HANDOFF", "HANDOFF_LAUNCHED",
        "WAITING_SUPERVISOR_RESTART"
    )
    if ($ActivePhases -contains $Phase -and $StateAgeSeconds -le 600) {
        throw "fresh active task prevents supervisor handoff phase=$Phase age_seconds=$([Math]::Round($StateAgeSeconds, 1))"
    }
}

function Stop-StandaloneWorkerProcesses {
    $ConfigNeedle = $ConfigPath.ToLowerInvariant()
    $Processes = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
        $CommandLine = ([string]$_.CommandLine).ToLowerInvariant()
        $CommandLine.Contains("local_worker_client.py") -and $CommandLine.Contains($ConfigNeedle)
    })
    $Stopped = 0
    foreach ($Process in $Processes) {
        $Result = Invoke-CimMethod -InputObject $Process -MethodName Terminate -ErrorAction Stop
        if ([int]$Result.ReturnValue -ne 0) {
            throw "failed to terminate prior worker pid=$($Process.ProcessId) code=$($Result.ReturnValue)"
        }
        $Stopped += 1
    }
    if ($Stopped -gt 0) { Start-Sleep -Seconds 2 }
    return $Stopped
}

function Quarantine-StaleSelfUpdateHandoff {
    if (-not (Test-Path $ActiveTaskStatePath)) { return $false }
    try {
        $State = Get-Content -Raw -Path $ActiveTaskStatePath | ConvertFrom-Json
    } catch {
        return $false
    }
    $TaskId = [string]$State.task_id
    if (-not $TaskId -and $State.task) { $TaskId = [string]$State.task.task_id }
    $TaskType = [string]$State.task_type
    if (-not $TaskType -and $State.task) { $TaskType = [string]$State.task.task_type }
    $Phase = [string]$State.phase
    $UpdatedAt = [string]$State.updated_at
    $AgeSeconds = ((Get-Date).ToUniversalTime() - (Get-Item $ActiveTaskStatePath).LastWriteTimeUtc).TotalSeconds
    if ($UpdatedAt) {
        try {
            $AgeSeconds = ((Get-Date).ToUniversalTime() - ([DateTimeOffset]::Parse($UpdatedAt).UtcDateTime)).TotalSeconds
        } catch { }
    }
    $SelfUpdateIdentity = $TaskId -match '(?i)(self[-_]?update|selfupdate|manifest-check-selfupdate)' -or $TaskType -match '(?i)self[-_]?update'
    $HandoffPhase = @("WAITING_HANDOFF", "HANDOFF_LAUNCHED", "WAITING_SUPERVISOR_RESTART") -contains $Phase
    if (-not $SelfUpdateIdentity -or -not $HandoffPhase -or $AgeSeconds -le 600) {
        return $false
    }
    New-Item -ItemType Directory -Force -Path $HandoffArchive | Out-Null
    Copy-Item -Path $ActiveTaskStatePath -Destination (Join-Path $HandoffArchive "active_task_state.json") -Force
    if (Test-Path $PendingReleasePath) {
        Copy-Item -Path $PendingReleasePath -Destination (Join-Path $HandoffArchive "pending_worker_release.json") -Force
    }
    [ordered]@{
        schema_version = "worker_stale_self_update_handoff_quarantine_v1"
        node_id = $NodeId
        task_id = $TaskId
        task_type = $TaskType
        phase = $Phase
        age_seconds = [Math]::Round($AgeSeconds, 3)
        reason = "superseded stale self-update handoff must not re-enter canonical runtime"
        active_control_plane = false
        quarantined_at = (Get-Date -Format o)
    } | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $HandoffArchive "quarantine_manifest.json") -Encoding UTF8
    Remove-Item -Path $ActiveTaskStatePath -Force
    Remove-Item -Path $PendingReleasePath -Force -ErrorAction SilentlyContinue
    return $true
}

function Wait-ForCanonicalRuntime {
    param(
        [Parameter(Mandatory=$true)]
        [string]$ActivationNonce
    )
    $Deadline = (Get-Date).AddSeconds(120)
    while ((Get-Date) -lt $Deadline) {
        if (Test-Path $RuntimeIdentityPath) {
            try {
                $Identity = Get-Content -Raw -Path $RuntimeIdentityPath | ConvertFrom-Json
                $HeartbeatAge = ((Get-Date).ToUniversalTime() - ([DateTimeOffset]::Parse([string]$Identity.heartbeat_at).UtcDateTime)).TotalSeconds
                if (
                    [string]$Identity.worker_version -eq $WorkerVersion -and
                    [string]$Identity.package_hash -eq $PackageSha256 -and
                    [string]$Identity.runtime_source_hash -eq $SourceSha256 -and
                    [string]$Identity.activation_nonce -eq $ActivationNonce -and
                    [string]$Identity.startup_owner -eq "task_scheduler_worker_host" -and
                    [string]$Identity.runtime_state -eq "running" -and
                    $HeartbeatAge -ge -30 -and $HeartbeatAge -le 90
                ) {
                    return $Identity
                }
            } catch { }
        }
        Start-Sleep -Seconds 2
    }
    throw "canonical V46 runtime proof timeout after 120 seconds"
}

Assert-Administrator
if (-not (Test-Path $ConfigPath)) { throw "node-local credential config missing: $ConfigPath" }
New-Item -ItemType Directory -Force -Path $TempRoot, $ExtractDir | Out-Null
try {
    Invoke-WebRequest -UseBasicParsing -Uri $PackageUrl -OutFile $ZipPath
    $Actual = (Get-FileHash -Algorithm SHA256 -Path $ZipPath).Hash.ToLowerInvariant()
    if ($Actual -ne $PackageSha256) {
        throw "package SHA256 mismatch expected=$PackageSha256 actual=$Actual"
    }
    Invoke-WebRequest -UseBasicParsing -Uri $ManifestUrl -OutFile $ManifestPath
    $ActualManifest = (Get-FileHash -Algorithm SHA256 -Path $ManifestPath).Hash.ToLowerInvariant()
    if ($ActualManifest -ne $ManifestSha256) {
        throw "manifest SHA256 mismatch expected=$ManifestSha256 actual=$ActualManifest"
    }
    $Manifest = Get-Content -Raw -Path $ManifestPath | ConvertFrom-Json
    if ([string]$Manifest.package_hash -ne $PackageSha256) {
        throw "manifest package_hash does not match verified ZIP"
    }
    Expand-Archive -Path $ZipPath -DestinationPath $ExtractDir -Force
    $SourcePath = Join-Path $ExtractDir "local_worker_client.py"
    if (-not (Test-Path $SourcePath) -or (Get-FileHash -Algorithm SHA256 -Path $SourcePath).Hash.ToLowerInvariant() -ne $SourceSha256) {
        throw "worker source hash mismatch"
    }
    foreach ($File in @($Manifest.files)) {
        $Candidate = Join-Path $ExtractDir ([string]$File.path)
        if (-not (Test-Path $Candidate) -or (Get-FileHash -Algorithm SHA256 -Path $Candidate).Hash.ToLowerInvariant() -ne [string]$File.sha256) {
            throw "manifest file proof failed: $($File.path)"
        }
    }
    $Recovery = Join-Path $ExtractDir "Recover-QuantFabricWorker.ps1"
    if (-not (Test-Path $Recovery)) {
        throw "recovery entry missing from verified package"
    }
    Assert-SafeWorkerHandoff
    $StaleSelfUpdateQuarantined = Quarantine-StaleSelfUpdateHandoff
    $StoppedProcessCount = Stop-StandaloneWorkerProcesses
    $RecoveryOutput = @(& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Recovery `
        -NodeId $NodeId `
        -ExpectedPackageSha256 $PackageSha256 `
        -ExpectedManifestSha256 $ManifestSha256 `
        -PackageUrl $PackageUrl `
        -ManifestUrl $ManifestUrl)
    if ($LASTEXITCODE -ne 0) {
        throw "verified recovery entry exited $LASTEXITCODE"
    }
    $RecoveryResult = $RecoveryOutput | Select-Object -Last 1 | ConvertFrom-Json
    if ([string]$RecoveryResult.status -ne "RECOVERY_STARTED") {
        throw "verified recovery entry did not return RECOVERY_STARTED"
    }
    $RuntimeIdentity = Wait-ForCanonicalRuntime -ActivationNonce ([string]$RecoveryResult.activation_nonce)
    $Task = Get-ScheduledTask -TaskName "QuantFabric WorkerHost $NodeId" -ErrorAction Stop
    if ([string]$Task.State -ne "Running") {
        throw "canonical WorkerHost task is not running: $($Task.State)"
    }
    $HandoffArchivePath = ""
    if ($StaleSelfUpdateQuarantined) { $HandoffArchivePath = $HandoffArchive }
    [ordered]@{
        schema_version = "worker_admin_recovery_handoff_proof_v1"
        node_id = $NodeId
        status = "CANONICAL_RUNTIME_PROVED"
        worker_version = [string]$RuntimeIdentity.worker_version
        package_sha256 = [string]$RuntimeIdentity.package_hash
        source_sha256 = [string]$RuntimeIdentity.runtime_source_hash
        activation_nonce = [string]$RuntimeIdentity.activation_nonce
        runtime_instance_id = [string]$RuntimeIdentity.runtime_instance_id
        runtime_pid = [int]$RuntimeIdentity.runtime_pid
        startup_owner = [string]$RuntimeIdentity.startup_owner
        scheduled_task_state = [string]$Task.State
        replaced_worker_process_count = $StoppedProcessCount
        stale_self_update_handoff_quarantined = $StaleSelfUpdateQuarantined
        stale_self_update_handoff_archive = $HandoffArchivePath
        backup_path = [string]$RecoveryResult.backup_path
        timestamp = (Get-Date -Format o)
    } | ConvertTo-Json -Compress | Write-Output
} finally {
    Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
}
