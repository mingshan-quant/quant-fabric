param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId,

    [Parameter(Mandatory=$true)]
    [string]$ConfigPath
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Config = Get-Content -Raw -Path $ConfigPath | ConvertFrom-Json
$WorkDir = [string]$Config.work_dir
if (-not $WorkDir) { $WorkDir = "C:\quant-fabric\workers\$NodeId\work" }
$LogDir = [string]$Config.log_dir
if (-not $LogDir) { $LogDir = "C:\quant-fabric\workers\$NodeId\logs" }
New-Item -ItemType Directory -Force -Path $WorkDir, $LogDir | Out-Null
$HostLog = Join-Path $LogDir "worker_host_$NodeId.log"
$WorkerProcessLog = Join-Path $LogDir "worker_process_$NodeId.log"
$StopMarker = Join-Path $WorkDir "worker_host_stop_requested.json"
$ActivePointer = Join-Path $WorkDir "active_worker_release.json"

function Write-HostLog {
    param([string]$Message)
    Add-Content -Path $HostLog -Encoding UTF8 -Value "$(Get-Date -Format o) $Message"
}

function Resolve-WorkerPython {
    $Candidates = @(
        @{Path=$env:QUANT_FABRIC_WORKER_PYTHON; Args=@()},
        @{Path="C:\quant-fabric\freqtrade\freqtrade.venv\Scripts\python.exe"; Args=@()},
        @{Path="C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe"; Args=@()},
        @{Path="python"; Args=@()},
        @{Path="py"; Args=@("-3")}
    )
    foreach ($Candidate in $Candidates) {
        if (-not $Candidate.Path) { continue }
        $Resolved = $Candidate.Path
        if (-not (Test-Path $Resolved)) {
            $Command = Get-Command $Resolved -ErrorAction SilentlyContinue
            if (-not $Command) { continue }
            $Resolved = $Command.Source
        }
        try {
            & $Resolved @($Candidate.Args + @("--version")) *> $null
            if ($LASTEXITCODE -eq 0 -or $null -eq $LASTEXITCODE) {
                return @{Path=$Resolved; Args=$Candidate.Args}
            }
        } catch { continue }
    }
    throw "No usable Python runtime for $NodeId"
}

$Created = $false
try {
    $Mutex = New-Object System.Threading.Mutex($true, "Global\QuantFabric.WorkerHost.$NodeId", [ref]$Created)
} catch {
    $Mutex = New-Object System.Threading.Mutex($true, "QuantFabric.WorkerHost.$NodeId", [ref]$Created)
}
if (-not $Created) {
    Write-HostLog "duplicate_host_noop"
    exit 0
}

$Backoff = 2
try {
    Write-HostLog "host_started pid=$PID config=$ConfigPath"
    while (-not (Test-Path $StopMarker)) {
        $ReleaseDir = $ScriptDir
        $ActivationNonce = ""
        if (Test-Path $ActivePointer) {
            try {
                $Pointer = Get-Content -Raw -Path $ActivePointer | ConvertFrom-Json
                if ($Pointer.release_dir -and (Test-Path (Join-Path $Pointer.release_dir "local_worker_client.py"))) {
                    $ReleaseDir = [string]$Pointer.release_dir
                    $ActivationNonce = [string]$Pointer.activation_nonce
                }
            } catch {
                Write-HostLog "active_pointer_error=$($_.Exception.Message)"
            }
        }
        $WorkerSource = Join-Path $ReleaseDir "local_worker_client.py"
        if (-not (Test-Path $WorkerSource)) {
            Write-HostLog "worker_source_missing=$WorkerSource"
            Start-Sleep -Seconds $Backoff
            $Backoff = [Math]::Min(60, $Backoff * 2)
            continue
        }
        $Python = Resolve-WorkerPython
        $env:QUANT_FABRIC_STARTUP_OWNER = "task_scheduler_worker_host"
        $env:QUANT_FABRIC_ACTIVATION_NONCE = $ActivationNonce
        Write-HostLog "worker_start source=$WorkerSource python=$($Python.Path) activation=$ActivationNonce"
        $StartedAt = Get-Date
        & $Python.Path @($Python.Args + @($WorkerSource, "-c", $ConfigPath)) 2>&1 | Tee-Object -FilePath $WorkerProcessLog -Append
        $ExitCode = $LASTEXITCODE
        $RuntimeSeconds = ((Get-Date) - $StartedAt).TotalSeconds
        Write-HostLog "worker_exit code=$ExitCode runtime_seconds=$([Math]::Round($RuntimeSeconds, 3))"
        if ($RuntimeSeconds -ge 300) { $Backoff = 2 }
        if (Test-Path $StopMarker) { break }
        Start-Sleep -Seconds $Backoff
        $Backoff = [Math]::Min(60, $Backoff * 2)
    }
} finally {
    Write-HostLog "host_stopped"
    if ($Mutex) { $Mutex.ReleaseMutex(); $Mutex.Dispose() }
}
