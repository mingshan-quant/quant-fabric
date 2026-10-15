param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId,

    [Parameter(Mandatory=$true)]
    [string]$ConfigPath,

    [ValidateSet("background", "foreground")]
    [string]$Mode = "background"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

if (-not (Test-Path $ConfigPath)) {
    throw "Worker config not found: $ConfigPath"
}

if ($Mode -eq "background") {
    & (Join-Path $ScriptDir "Install-WorkerHostScheduledTask.ps1") `
        -NodeId $NodeId `
        -ConfigPath $ConfigPath `
        -StartNow
    exit $LASTEXITCODE
}

function Resolve-WorkerPython {
    $Candidates = @(
        @{Path=$env:QUANT_FABRIC_WORKER_PYTHON; Args=@()},
        @{Path="C:\quant-fabric\freqtrade\freqtrade.venv\Scripts\python.exe"; Args=@()},
        @{Path="C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe"; Args=@()},
        @{Path="python"; Args=@()},
        @{Path="py"; Args=@("-3")}
    )
    foreach ($Candidate in $Candidates) {
        if (-not $Candidate.Path) { continue }
        $Resolved = $Candidate.Path
        if (-not (Test-Path $Resolved)) {
            $Command = Get-Command $Resolved -ErrorAction SilentlyContinue
            if (-not $Command) { continue }
            $Resolved = $Command.Source
        }
        try {
            & $Resolved @($Candidate.Args + @("--version")) *> $null
            if ($LASTEXITCODE -eq 0 -or $null -eq $LASTEXITCODE) {
                return @{Path=$Resolved; Args=$Candidate.Args}
            }
        } catch { continue }
    }
    throw "No usable Python runtime for $NodeId"
}

$Python = Resolve-WorkerPython
$env:QUANT_FABRIC_STARTUP_OWNER = "foreground_debug"
& $Python.Path @($Python.Args + @((Join-Path $ScriptDir "local_worker_client.py"), "-c", $ConfigPath))
exit $LASTEXITCODE
