param()

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$TaskName = "QuantFabric local-01 Worker"
$StartScript = Join-Path $ScriptDir "start_local_01_background.ps1"
$LogDir = "C:\quant-fabric\workers\local-01\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$InstallLog = Join-Path $LogDir "scheduled_task_install_local-01.log"

Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) installing task $TaskName"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$StartScript`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Quant Fabric local-01 worker hidden background startup" -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Add-Content -Path $InstallLog -Encoding UTF8 -Value "$(Get-Date -Format o) installed and started task $TaskName"
Write-Host "Installed scheduled task: $TaskName"
