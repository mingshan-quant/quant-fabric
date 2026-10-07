param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId,

    [Parameter(Mandatory=$true)]
    [ValidatePattern("^[0-9a-fA-F]{64}$")]
    [string]$ExpectedPackageSha256,

    [string]$PackageUrl = "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip",
    [string]$ManifestUrl = "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json"
)

$ErrorActionPreference = "Stop"
$BaseDir = "C:\quant-fabric\workers\$NodeId"
$ConfigPath = Join-Path $BaseDir "worker_config.$NodeId.json"
$WorkDir = Join-Path $BaseDir "work"
$LogDir = Join-Path $BaseDir "logs"
$Stamp = Get-Date -Format "yyyyMMddTHHmmssZ"
$TempRoot = Join-Path $env:TEMP "quant-fabric-recovery-$NodeId-$Stamp"
$ExtractDir = Join-Path $TempRoot "package"
$ZipPath = Join-Path $TempRoot "worker.zip"
$ManifestPath = Join-Path $TempRoot "manifest.json"
$BackupDir = "C:\quant-fabric\rollback\worker-recovery-$NodeId-$Stamp"
$CreatedFiles = New-Object Collections.Generic.List[string]
$CopiedFiles = New-Object Collections.Generic.List[string]
$TokenRotated = $false

function Get-Sha256([string]$Path) {
    return (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLowerInvariant()
}

function Assert-Administrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = New-Object Security.Principal.WindowsPrincipal($Identity)
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Administrator PowerShell is required to establish the SYSTEM WorkerHost task"
    }
}

function Restore-Preimage {
    if (-not (Test-Path $BackupDir)) { return }
    foreach ($Path in $CreatedFiles) {
        Remove-Item -Path $Path -Force -ErrorAction SilentlyContinue
    }
    Get-ChildItem -Path $BackupDir -File -Recurse | ForEach-Object {
        $Relative = $_.FullName.Substring($BackupDir.Length).TrimStart("\")
        $Target = Join-Path $BaseDir $Relative
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Target) | Out-Null
        Copy-Item -Path $_.FullName -Destination $Target -Force
    }
}

function Copy-LifecyclePreimage([string]$Relative) {
    # Fixed node-local recovery set only. Never follow a junction into secrets
    # outside that set; copy bytes without parsing result payloads/credentials.
    $Source = Join-Path $BaseDir $Relative
    if (-not (Test-Path -LiteralPath $Source)) { return }
    $Ancestor = $BaseDir
    foreach ($Part in @(".") + $Relative.Split("\")) {
        $Ancestor = Join-Path $Ancestor $Part
        if ((Get-Item -LiteralPath $Ancestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "reparse point in lifecycle recovery set"
        }
    }
    $Pending = New-Object 'Collections.Generic.Stack[string]'
    $Pending.Push($Source)
    while ($Pending.Count -gt 0) {
        $Current = Get-Item -LiteralPath ($Pending.Pop()) -Force
        if ($Current.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "reparse point in lifecycle recovery set"
        }
        $Suffix = $Current.FullName.Substring($BaseDir.Length).TrimStart("\")
        $Target = Join-Path $BackupDir $Suffix
        if ($Current.PSIsContainer) {
            New-Item -ItemType Directory -Force -Path $Target | Out-Null
            foreach ($Child in Get-ChildItem -LiteralPath $Current.FullName -Force) {
                $Pending.Push($Child.FullName)
            }
        } else {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Target) | Out-Null
            Copy-Item -LiteralPath $Current.FullName -Destination $Target -Force
            if ((Get-Sha256 $Current.FullName) -ne (Get-Sha256 $Target)) {
                throw "lifecycle recovery copy hash mismatch"
            }
        }
    }
}

Assert-Administrator
if (-not (Test-Path $ConfigPath)) { throw "node-local credential config missing: $ConfigPath" }
New-Item -ItemType Directory -Force -Path $TempRoot, $ExtractDir, $BackupDir, $WorkDir, $LogDir | Out-Null

try {
    Invoke-WebRequest -UseBasicParsing -Uri $PackageUrl -OutFile $ZipPath
    Invoke-WebRequest -UseBasicParsing -Uri $ManifestUrl -OutFile $ManifestPath
    $ActualPackageSha = Get-Sha256 $ZipPath
    if ($ActualPackageSha -ne $ExpectedPackageSha256.ToLowerInvariant()) {
        throw "package SHA256 mismatch expected=$ExpectedPackageSha256 actual=$ActualPackageSha"
    }
    $Manifest = Get-Content -Raw -Path $ManifestPath | ConvertFrom-Json
    if ([string]$Manifest.package_hash -ne $ActualPackageSha) {
        throw "manifest package_hash does not match downloaded ZIP"
    }
    Expand-Archive -Path $ZipPath -DestinationPath $ExtractDir -Force
    $SourcePath = Join-Path $ExtractDir "local_worker_client.py"
    if ((Get-Sha256 $SourcePath) -ne [string]$Manifest.source_hash) {
        throw "worker source hash mismatch"
    }
    foreach ($File in @($Manifest.files)) {
        $Relative = [string]$File.path
        $Candidate = Join-Path $ExtractDir $Relative
        if (-not (Test-Path $Candidate) -or (Get-Sha256 $Candidate) -ne [string]$File.sha256) {
            throw "manifest file proof failed: $Relative"
        }
    }

    foreach ($Source in Get-ChildItem -Path $ExtractDir -File) {
        if ($Source.Name -match '^worker_config\..+\.json$' -and $Source.Name -notmatch '\.example\.json$') { continue }
        $Target = Join-Path $BaseDir $Source.Name
        if (Test-Path $Target) {
            Copy-Item -Path $Target -Destination (Join-Path $BackupDir $Source.Name) -Force
        } else {
            $CreatedFiles.Add($Target)
        }
        Copy-Item -Path $Source.FullName -Destination $Target -Force
        $CopiedFiles.Add($Target)
    }

    $ConfigBackup = Join-Path $BackupDir "worker_config.$NodeId.json"
    Copy-Item -Path $ConfigPath -Destination $ConfigBackup -Force
    $NewWorkerToken = [string]$env:QF_RECOVERY_WORKER_API_TOKEN
    if ($NewWorkerToken) {
        if ($NewWorkerToken.Length -lt 48) { throw "new worker token fails minimum length" }
        $Config = Get-Content -Raw -Path $ConfigPath | ConvertFrom-Json
        $Config.worker_api_token = $NewWorkerToken
        $ConfigJson = $Config | ConvertTo-Json -Depth 20
        $ConfigTemp = "$ConfigPath.new"
        [IO.File]::WriteAllText($ConfigTemp, $ConfigJson, (New-Object Text.UTF8Encoding($false)))
        Move-Item -Path $ConfigTemp -Destination $ConfigPath -Force
        $TokenRotated = $true
    }

    foreach ($Relative in @("work\worker_release_history", "work\pending_worker_release.json", "outbox\results")) {
        Copy-LifecyclePreimage $Relative
    }
    $PointerPath = Join-Path $WorkDir "active_worker_release.json"
    if (Test-Path $PointerPath) {
        New-Item -ItemType Directory -Force -Path (Join-Path $BackupDir "work") | Out-Null
        Copy-Item -Path $PointerPath -Destination (Join-Path $BackupDir "work\active_worker_release.json") -Force
    } else {
        $CreatedFiles.Add($PointerPath)
    }
    $ActivationNonce = [Guid]::NewGuid().ToString("N")
    $Pointer = [ordered]@{
        schema_version = "worker_active_release_pointer_v1"
        status = "RECOVERY_ACTIVATING"
        release_dir = $BaseDir
        worker_version = [string]$Manifest.worker_version
        package_hash = $ActualPackageSha
        source_hash = [string]$Manifest.source_hash
        activation_nonce = $ActivationNonce
        activated_at = (Get-Date -Format o)
        recovery_backup = $BackupDir
    } | ConvertTo-Json -Depth 5
    [IO.File]::WriteAllText($PointerPath, $Pointer, (New-Object Text.UTF8Encoding($false)))
    Remove-Item -Path (Join-Path $WorkDir "worker_host_stop_requested.json") -Force -ErrorAction SilentlyContinue

    $Installer = Join-Path $BaseDir "Install-WorkerHostScheduledTask.ps1"
    $InstallOutput = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Installer -NodeId $NodeId -ConfigPath $ConfigPath -StartNow
    if ($LASTEXITCODE -ne 0) { throw "WorkerHost installer exited $LASTEXITCODE" }
    $InstallResult = $InstallOutput | Select-Object -Last 1 | ConvertFrom-Json
    if ([string]$InstallResult.status -ne "SCHEDULED_TASK_FULL") {
        throw "full SYSTEM supervisor contract not established: $($InstallResult.status)"
    }
    $Task = Get-ScheduledTask -TaskName "QuantFabric WorkerHost $NodeId" -ErrorAction Stop
    $Result = [ordered]@{
        schema_version = "worker_admin_recovery_result_v1"
        node_id = $NodeId
        status = "RECOVERY_STARTED"
        worker_version = [string]$Manifest.worker_version
        package_sha256 = $ActualPackageSha
        source_sha256 = [string]$Manifest.source_hash
        activation_nonce = $ActivationNonce
        task_name = $Task.TaskName
        task_state = [string]$Task.State
        copied_file_count = $CopiedFiles.Count
        worker_api_token_rotated = $TokenRotated
        backup_path = $BackupDir
        timestamp = (Get-Date -Format o)
    }
    $ResultPath = Join-Path $LogDir "worker_admin_recovery_$Stamp.json"
    $Result | ConvertTo-Json -Depth 5 | Set-Content -Path $ResultPath -Encoding UTF8
    $Result | ConvertTo-Json -Compress | Write-Output
} catch {
    Restore-Preimage
    throw
} finally {
    Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
}
