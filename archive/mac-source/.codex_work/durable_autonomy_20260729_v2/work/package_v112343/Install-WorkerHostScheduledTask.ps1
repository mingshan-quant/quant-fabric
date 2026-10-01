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
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$InstallLog = Join-Path $LogDir "worker_host_task_install.log"

$LegacyTasks = Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
    $_.TaskName -ne $TaskName -and
    $_.TaskName -match "QuantFabric" -and
    $_.TaskName -match [regex]::Escape($NodeId) -and
    $_.TaskName -match "Worker|Restart|Watchdog"
}
foreach ($Legacy in $LegacyTasks) {
    Unregister-ScheduledTask -TaskName $Legacy.TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) retired_legacy_task=$($Legacy.TaskName)"
}

$Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$WorkerHost`" -NodeId `"$NodeId`" -ConfigPath `"$ConfigPath`""
$Existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
$ExistingXml = if ($Existing) { Export-ScheduledTask -TaskName $TaskName } else { "" }
$ExistingAction = if ($Existing) { $Existing.Actions | Select-Object -First 1 } else { $null }
$Compliant = $Existing -and
    $ExistingAction.Execute -eq "powershell.exe" -and
    $ExistingAction.Arguments -eq $Arguments -and
    $Existing.Settings.MultipleInstances -eq "IgnoreNew" -and
    $ExistingXml -notmatch "<Repetition>" -and
    $ExistingXml -match "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>"

if ($Compliant -and $LegacyTasks.Count -eq 0) {
    $XmlHash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($ExistingXml))).Replace("-", "").ToLowerInvariant()
    Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) already_compliant task=$TaskName xml_sha256=$XmlHash"
    if ($StartNow -and $Existing.State -ne "Running") { Start-ScheduledTask -TaskName $TaskName }
    Write-Output "task=$TaskName xml_sha256=$XmlHash legacy_retired=0 already_compliant=true start_now=$StartNow"
    exit 0
}

$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $Arguments -WorkingDirectory $ScriptDir
$BootTrigger = New-ScheduledTaskTrigger -AtStartup
$LogonTrigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
$Description = "Quant Fabric persistent WorkerHost. One owner; no repetition trigger; no detached worker."
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($BootTrigger, $LogonTrigger) -Settings $Settings -Description $Description -Force | Out-Null

$Xml = Export-ScheduledTask -TaskName $TaskName
$XmlHash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($Xml))).Replace("-", "").ToLowerInvariant()
Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) installed task=$TaskName xml_sha256=$XmlHash legacy_retired=$($LegacyTasks.Count)"
if ($StartNow) { Start-ScheduledTask -TaskName $TaskName }
Write-Output "task=$TaskName xml_sha256=$XmlHash legacy_retired=$($LegacyTasks.Count) start_now=$StartNow"
