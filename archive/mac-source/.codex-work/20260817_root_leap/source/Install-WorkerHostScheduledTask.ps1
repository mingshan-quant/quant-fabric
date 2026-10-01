param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId,

    [Parameter(Mandatory=$true)]
    [string]$ConfigPath,

    [switch]$StartNow
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$TaskName = "QuantFabric WorkerHost $NodeId"
$WorkerHost = Join-Path $ScriptDir "WorkerHost.ps1"
$LogDir = "C:\quant-fabric\workers\$NodeId\logs"
$StartupDir = [Environment]::GetFolderPath("Startup")
$StartupCmd = if ([string]::IsNullOrWhiteSpace($StartupDir)) { "" } else { Join-Path $StartupDir "QuantFabric-WorkerHost-$NodeId.cmd" }
$RunningAsSystem = ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -eq "S-1-5-18")
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$InstallLog = Join-Path $LogDir "worker_host_task_install.log"

function Write-InstallResult {
    param(
        [string]$Status,
        [string]$TaskXmlSha256 = "",
        [int]$LegacyRetired = 0,
        [string]$Reason = ""
    )
    [ordered]@{
        schema_version = "worker_supervisor_install_result_v1"
        node_id = $NodeId
        status = $Status
        task_name = $TaskName
        task_xml_sha256 = $TaskXmlSha256
        legacy_retired = $LegacyRetired
        startup_fallback = $StartupCmd
        reason = $Reason
        timestamp = (Get-Date -Format o)
    } | ConvertTo-Json -Compress | Write-Output
}

function Install-UserStartupFallback {
    param([string]$Reason)
    if ($RunningAsSystem -or [string]::IsNullOrWhiteSpace($StartupDir)) {
        $SystemReason = "$Reason; user Startup fallback unavailable under SYSTEM"
        Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) system_install_failed=$SystemReason"
        Write-InstallResult -Status "SYSTEM_INSTALL_FAILED" -Reason $SystemReason
        return
    }
    New-Item -ItemType Directory -Force -Path $StartupDir | Out-Null
    $Command = "@echo off`r`nstart `"QuantFabric WorkerHost $NodeId`" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$WorkerHost`" -NodeId `"$NodeId`" -ConfigPath `"$ConfigPath`"`r`n"
    [IO.File]::WriteAllText($StartupCmd, $Command, [Text.Encoding]::ASCII)
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) user_startup_fallback=$StartupCmd reason=$Reason"
    Write-InstallResult -Status "USER_STARTUP_FALLBACK" -Reason $Reason
}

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

if ($Compliant) {
    $XmlHash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($ExistingXml))).Replace("-", "").ToLowerInvariant()
    $Retired = 0
    foreach ($Legacy in $LegacyTasks) {
        Unregister-ScheduledTask -TaskName $Legacy.TaskName -Confirm:$false -ErrorAction Stop
        $Retired += 1
        Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) retired_legacy_task=$($Legacy.TaskName)"
    }
    if ($StartNow -and $Existing.State -ne "Running") { Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop }
    if (Test-Path $StartupCmd) { Remove-Item -Path $StartupCmd -Force -ErrorAction SilentlyContinue }
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) already_compliant task=$TaskName xml_sha256=$XmlHash retired=$Retired"
    Write-InstallResult -Status "SCHEDULED_TASK_FULL" -TaskXmlSha256 $XmlHash -LegacyRetired $Retired
    exit 0
}

$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $Arguments -WorkingDirectory $ScriptDir
$BootTrigger = New-ScheduledTaskTrigger -AtStartup
$LogonTrigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
$Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$Description = "Quant Fabric persistent WorkerHost. One owner; no repetition trigger; no detached worker."

try {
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
        Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) retired_legacy_task=$($Legacy.TaskName)"
    }
    if (Test-Path $StartupCmd) { Remove-Item -Path $StartupCmd -Force -ErrorAction SilentlyContinue }
    if ($StartNow) { Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop }
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) installed task=$TaskName xml_sha256=$XmlHash legacy_retired=$Retired"
    Write-InstallResult -Status "SCHEDULED_TASK_FULL" -TaskXmlSha256 $XmlHash -LegacyRetired $Retired
    exit 0
} catch {
    $Reason = $_.Exception.Message
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) scheduled_task_install_failed=$Reason legacy_preserved=$($LegacyTasks.Count)"
    Install-UserStartupFallback -Reason $Reason
    exit 0
}
