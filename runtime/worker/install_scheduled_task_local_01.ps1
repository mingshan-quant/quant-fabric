param([switch]$StartNow, [switch]$VerifyOnly)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $ScriptDir "worker_config.local-01.json"
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    $ConfigPath = "C:\quant-fabric\workers\local-01\worker_config.local-01.json"
}
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    # spec #4/#5: emit structured JSON, non-zero exit — never empty stdout
    $err = @{
        schema_version = "worker_supervisor_install_result_v2"
        node_id = "local-01"
        status = "CONFIG_MISSING"
        stage = "preflight"
        reason = "local-01 persistent worker config was not found in release or node root"
        exit_code = 2
        timestamp = (Get-Date -Format o)
    } | ConvertTo-Json -Compress
    Write-Output $err
    exit 2
}

$Inner = Join-Path $ScriptDir "Install-WorkerHostScheduledTask.ps1"
if (-not (Test-Path -LiteralPath $Inner)) {
    $err = @{
        schema_version = "worker_supervisor_install_result_v2"
        node_id = "local-01"
        status = "INNER_INSTALLER_MISSING"
        stage = "preflight"
        reason = "Install-WorkerHostScheduledTask.ps1 not found in release dir"
        exit_code = 2
        timestamp = (Get-Date -Format o)
    } | ConvertTo-Json -Compress
    Write-Output $err
    exit 2
}

# ── Strict error propagation (spec #3): run inner installer, capture its exit code ──
$Output = & $Inner -NodeId "local-01" -ConfigPath $ConfigPath -StartNow:$StartNow -VerifyOnly:$VerifyOnly 2>&1
$InnerExit = $LASTEXITCODE

# Echo inner structured output verbatim (spec #4)
if ($Output) {
    $Output | ForEach-Object { Write-Output $_ }
}

# Propagate inner exit code exactly — never mask a failure as success (spec #3/#5)
if ($InnerExit -ne 0) {
    exit $InnerExit
}
exit 0
