param([switch]$StartNow)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $ScriptDir "Install-WorkerHostScheduledTask.ps1") -NodeId "local-02" -ConfigPath (Join-Path $ScriptDir "worker_config.local-02.json") -StartNow:$StartNow
exit $LASTEXITCODE
