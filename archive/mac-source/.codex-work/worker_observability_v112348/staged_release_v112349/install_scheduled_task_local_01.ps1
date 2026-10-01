param([switch]$StartNow)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $ScriptDir "worker_config.local-01.json"
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    $ConfigPath = "C:\quant-fabric\workers\local-01\worker_config.local-01.json"
}
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    Write-Error "local-01 persistent worker config was not found in release or node root"
    exit 2
}
& (Join-Path $ScriptDir "Install-WorkerHostScheduledTask.ps1") -NodeId "local-01" -ConfigPath $ConfigPath -StartNow:$StartNow
exit $LASTEXITCODE
