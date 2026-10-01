param([switch]$StartNow)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $ScriptDir "Install-WorkerHostScheduledTask.ps1") -NodeId "local-01" -ConfigPath (Join-Path $ScriptDir "worker_config.local-01.json") -StartNow:$StartNow
exit $LASTEXITCODE
