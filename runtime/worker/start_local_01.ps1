param(
    [ValidateSet("background", "foreground")]
    [string]$Mode = "background"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $ScriptDir "Start-QuantFabricWorker.ps1") -NodeId "local-01" -ConfigPath (Join-Path $ScriptDir "worker_config.local-01.json") -Mode $Mode
