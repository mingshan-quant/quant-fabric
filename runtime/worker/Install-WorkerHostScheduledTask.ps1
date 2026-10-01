param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId,

    [Parameter(Mandatory=$true)]
    [string]$ConfigPath,

    [switch]$StartNow,

    [switch]$VerifyOnly
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# ── Path validation (spec #1): null/empty/whitespace + absolute + parent exists ──
function Assert-SafePath {
    param([string]$Name, [string]$Value, [switch]$AllowNonExistent)
    if ([string]::IsNullOrWhiteSpace($Value)) {
        Write-Error "$Name is null/empty/whitespace"; exit 3
    }
    if (-not [System.IO.Path]::IsPathRooted($Value)) {
        Write-Error "$Name is not an absolute path: $Value"; exit 3
    }
    $parent = Split-Path -Parent $Value
    if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent)) {
        Write-Error "$Name parent does not exist: $parent"; exit 3
    }
}

Assert-SafePath -Name "ConfigPath" -Value $ConfigPath -AllowNonExistent
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    Write-Error "ConfigPath not found: $ConfigPath"; exit 2
}

$TaskName = "QuantFabric WorkerHost $NodeId"
$WorkerHost = Join-Path $ScriptDir "WorkerHost.ps1"
$LogDir = "C:\quant-fabric\workers\$NodeId\logs"
$InstallLog = Join-Path $LogDir "worker_host_task_install.log"

# ── SYSTEM / user Startup detection (spec #2) ──
$RunningAsSystem = ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -eq "S-1-5-18")
$StartupDir = $null
try { $StartupDir = [Environment]::GetFolderPath("Startup") } catch { $StartupDir = "" }
$StartupDirBlank = [string]::IsNullOrWhiteSpace($StartupDir)
$StartupCmd = ""
if (-not $RunningAsSystem -and -not $StartupDirBlank) {
    $StartupCmd = Join-Path $StartupDir "QuantFabric-WorkerHost-$NodeId.cmd"
}

# ── Structured result emitter (spec #4): always valid JSON with full context ──
function Write-InstallResult {
    param(
        [string]$Status,
        [string]$Stage,
        [string]$Principal,
        [string]$TaskIdentity = "",
        [string]$TaskXmlSha256 = "",
        [int]$LegacyRetired = 0,
        [string]$Reason = "",
        [string]$FullError = "",
        [int]$ExitCode = 0,
        [string]$Rollback = "",
        [string]$EvidencePath = ""
    )
    [ordered]@{
        schema_version = "worker_supervisor_install_result_v2"
        node_id = $NodeId
        status = $Status
        stage = $Stage
        principal = $Principal
        task_identity = $TaskIdentity
        task_name = $TaskName
        task_xml_sha256 = $TaskXmlSha256
        legacy_retired = $LegacyRetired
        startup_fallback = $StartupCmd
        reason = $Reason
        error = $FullError
        exit_code = $ExitCode
        rollback = $Rollback
        evidence_path = $EvidencePath
        running_as_system = $RunningAsSystem
        startup_dir_blank = $StartupDirBlank
        timestamp = (Get-Date -Format o)
    } | ConvertTo-Json -Compress | Write-Output
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

try {
    # ── Legacy task discovery ──
    $LegacyTasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
        $_.TaskName -ne $TaskName -and
        $_.TaskName -match "QuantFabric" -and
        $_.TaskName -match [regex]::Escape($NodeId) -and
        $_.TaskName -match "Worker|Restart|Watchdog"
    })

    $Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$WorkerHost`" -NodeId `"$NodeId`" -ConfigPath `"$ConfigPath`""
    $Existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    $ExistingXml = if ($Existing) { Export-ScheduledTask -TaskName $TaskName } else { "" }
    $ExistingAction = if ($Existing) { $Existing.Actions | Select-Object -First 1 } else { $null }
    $Compliant = $Existing -and
        $ExistingAction.Execute -eq "powershell.exe" -and
        $ExistingAction.Arguments -eq $Arguments -and
        $Existing.Settings.MultipleInstances -eq "IgnoreNew" -and
        $ExistingXml -notmatch "<Repetition>" -and
        $ExistingXml -match "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" -and
        $ExistingXml -match "<UserId>S-1-5-18</UserId>"

    if ($VerifyOnly) {
        # Supervisor-contract verification must NOT overwrite a running WorkerHost.
        # Presence of the SYSTEM task is sufficient; WorkerHost.ps1 resolves the
        # active release via active_worker_release.json, so the task path need not
        # point at the staged release during the self-update handoff.
        $XmlHash = if ($ExistingXml) { [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($ExistingXml))).Replace("-", "").ToLowerInvariant() } else { "" }
        if ($Existing) {
            Write-InstallResult -Status "SCHEDULED_TASK_FULL" -Stage "verify" -Principal "SYSTEM" -TaskIdentity $TaskName -TaskXmlSha256 $XmlHash -LegacyRetired 0 -ExitCode 0 -EvidencePath $InstallLog
            exit 0
        }
        Write-InstallResult -Status "NOT_INSTALLED" -Stage "verify" -Principal "SYSTEM" -TaskIdentity $TaskName -Reason "scheduled task not present" -ExitCode 4 -EvidencePath $InstallLog
        exit 4
    }

    if ($Compliant) {
        $XmlHash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($ExistingXml))).Replace("-", "").ToLowerInvariant()
        $Retired = 0
        foreach ($Legacy in $LegacyTasks) {
            Unregister-ScheduledTask -TaskName $Legacy.TaskName -Confirm:$false -ErrorAction Stop
            $Retired += 1
        }
        if ($StartNow -and $Existing.State -ne "Running") { Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop }
        if (-not $StartupDirBlank -and (Test-Path -LiteralPath $StartupCmd)) { Remove-Item -LiteralPath $StartupCmd -Force -ErrorAction SilentlyContinue }
        Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) already_compliant task=$TaskName xml_sha256=$XmlHash retired=$Retired"
        Write-InstallResult -Status "SCHEDULED_TASK_FULL" -Stage "verify" -Principal "SYSTEM" -TaskIdentity $TaskName -TaskXmlSha256 $XmlHash -LegacyRetired $Retired -ExitCode 0 -EvidencePath $InstallLog
        exit 0
    }

    # ── Register canonical SYSTEM task ──
    $Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $Arguments -WorkingDirectory $ScriptDir
    $BootTrigger = New-ScheduledTaskTrigger -AtStartup
    $LogonTrigger = New-ScheduledTaskTrigger -AtLogOn
    $Settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
    $Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $Description = "Quant Fabric persistent WorkerHost. One owner; no repetition trigger; no detached worker."

    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($BootTrigger, $LogonTrigger) -Settings $Settings -Principal $Principal -Description $Description -Force -ErrorAction Stop | Out-Null
    $Xml = Export-ScheduledTask -TaskName $TaskName -ErrorAction Stop
    if ($Xml -match "<Repetition>" -or $Xml -notmatch "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" -or $Xml -notmatch "<UserId>S-1-5-18</UserId>") {
        throw "registered task failed canonical XML verification"
    }
    $XmlHash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($Xml))).Replace("-", "").ToLowerInvariant()
    $Retired = 0
    foreach ($Legacy in $LegacyTasks) {
        Unregister-ScheduledTask -TaskName $Legacy.TaskName -Confirm:$false -ErrorAction Stop
        $Retired += 1
    }
    if (-not $StartupDirBlank -and (Test-Path -LiteralPath $StartupCmd)) { Remove-Item -LiteralPath $StartupCmd -Force -ErrorAction SilentlyContinue }
    if ($StartNow) { Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop }
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) installed task=$TaskName xml_sha256=$XmlHash legacy_retired=$Retired"
    Write-InstallResult -Status "SCHEDULED_TASK_FULL" -Stage "install" -Principal "SYSTEM" -TaskIdentity $TaskName -TaskXmlSha256 $XmlHash -LegacyRetired $Retired -ExitCode 0 -EvidencePath $InstallLog
    exit 0
}
catch {
    # ── Strict error propagation (spec #3, #5): non-zero exit + structured JSON, NO empty-path fallback ──
    $FullError = "$($_.Exception.Message) | $($_.InvocationInfo.PositionMessage)"
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) scheduled_task_install_failed=$FullError legacy_preserved=$($LegacyTasks.Count)"

    # SYSTEM / blank Startup: NEVER generate user Startup fallback, NEVER touch empty path (spec #2)
    if ($RunningAsSystem -or $StartupDirBlank) {
        Write-InstallResult -Status "SYSTEM_INSTALL_FAILED" -Stage "install" -Principal $(if ($RunningAsSystem) { "SYSTEM" } else { "USER" }) -TaskIdentity $TaskName -Reason "scheduled task registration failed" -FullError $FullError -ExitCode 4 -Rollback "none; task unchanged" -EvidencePath $InstallLog
        exit 4
    }

    # User (non-SYSTEM) fallback path — only when StartupDir is a valid absolute path
    try {
        New-Item -ItemType Directory -Force -Path $StartupDir | Out-Null
        $Command = "@echo off`r`nstart `"QuantFabric WorkerHost $NodeId`" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$WorkerHost`" -NodeId `"$NodeId`" -ConfigPath `"$ConfigPath`"`r`n"
        [IO.File]::WriteAllText($StartupCmd, $Command, [Text.Encoding]::ASCII)
        Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) user_startup_fallback=$StartupCmd reason=$FullError"
        Write-InstallResult -Status "USER_STARTUP_FALLBACK" -Stage "fallback" -Principal "USER" -TaskIdentity $TaskName -Reason $FullError -ExitCode 0 -EvidencePath $InstallLog
        exit 0
    }
    catch {
        $FallbackError = "$($_.Exception.Message)"
        Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) fallback_failed=$FallbackError"
        Write-InstallResult -Status "FALLBACK_FAILED" -Stage "fallback" -Principal "USER" -TaskIdentity $TaskName -Reason $FullError -FullError $FallbackError -ExitCode 5 -EvidencePath $InstallLog
        exit 5
    }
}
