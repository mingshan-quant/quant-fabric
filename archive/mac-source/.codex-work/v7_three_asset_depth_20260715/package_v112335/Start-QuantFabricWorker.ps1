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

$WorkerRoot = Join-Path "C:\quant-fabric\workers" $NodeId
$LogDir = Join-Path $WorkerRoot "logs"
$EvidenceDir = Join-Path $WorkerRoot "evidence"
$WorkDir = Join-Path $WorkerRoot "work"
foreach ($Path in @($WorkerRoot, $LogDir, $EvidenceDir, $WorkDir)) {
    New-Item -ItemType Directory -Force -Path $Path | Out-Null
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$StartupLog = Join-Path $LogDir "worker_startup_${NodeId}_${Timestamp}.log"
$StdoutLog = Join-Path $LogDir "worker_stdout_${NodeId}_${Timestamp}.log"
$StderrLog = Join-Path $LogDir "worker_stderr_${NodeId}_${Timestamp}.log"

function Write-StartupLog {
    param([string]$Message)
    $Line = "$(Get-Date -Format o) $Message"
    Add-Content -Path $StartupLog -Value $Line -Encoding UTF8
    Write-Host $Line
}

function Resolve-WorkerPython {
    $Candidates = @(
        @{Type="env"; Path=$env:QUANT_FABRIC_WORKER_PYTHON; Args=@()},
        @{Type="command"; Path="python"; Args=@()},
        @{Type="file"; Path="C:\quant-fabric\freqtrade\freqtrade.venv\Scripts\python.exe"; Args=@()},
        @{Type="file"; Path="C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe"; Args=@()},
        @{Type="command"; Path="py"; Args=@("-3")}
    )

    foreach ($Candidate in $Candidates) {
        if (-not $Candidate.Path) {
            continue
        }

        if ($Candidate.Type -eq "file" -or $Candidate.Type -eq "env") {
            if (Test-Path $Candidate.Path) {
                try {
                    & $Candidate.Path @($Candidate.Args + @("--version")) *> $null
                    if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq $null) {
                        return $Candidate
                    }
                } catch {
                    continue
                }
                return $Candidate
            }
            continue
        }

        $Cmd = Get-Command $Candidate.Path -ErrorAction SilentlyContinue
        if ($Cmd) {
            $Candidate.Path = $Cmd.Source
            try {
                & $Candidate.Path @($Candidate.Args + @("--version")) *> $null
                if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq $null) {
                    return $Candidate
                }
            } catch {
                continue
            }
        }
    }

    throw "No usable Python found. Checked QUANT_FABRIC_WORKER_PYTHON, python, freqtrade venv python, then py -3 fallback."
}

function Get-RecentLogTail {
    $Files = Get-ChildItem -Path $LogDir -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 5
    $Output = @()
    foreach ($File in $Files) {
        $Output += "===== $($File.FullName) ====="
        try {
            $Output += Get-Content -Path $File.FullName -Tail 40 -ErrorAction Stop
        } catch {
            $Output += "Cannot read log: $($_.Exception.Message)"
        }
    }
    return ($Output -join [Environment]::NewLine)
}

if (-not (Test-Path $ConfigPath)) {
    throw "Worker config not found: $ConfigPath"
}
if (-not (Test-Path (Join-Path $ScriptDir "local_worker_client.py"))) {
    throw "local_worker_client.py not found in $ScriptDir"
}

$Python = Resolve-WorkerPython
$PythonPath = $Python.Path
$PythonArgsPrefix = @($Python.Args)
$WorkerArgs = @($PythonArgsPrefix) + @((Join-Path $ScriptDir "local_worker_client.py"), "-c", $ConfigPath)

Write-StartupLog "node_id=$NodeId"
Write-StartupLog "mode=$Mode"
Write-StartupLog "script_dir=$ScriptDir"
Write-StartupLog "config_path=$ConfigPath"
Write-StartupLog "selected_python_path=$PythonPath"
Write-StartupLog "selected_python_args=$($PythonArgsPrefix -join ' ')"
Write-StartupLog "stdout_log=$StdoutLog"
Write-StartupLog "stderr_log=$StderrLog"

if ($Mode -eq "foreground") {
    Write-StartupLog "Starting worker in foreground debug mode."
    & $PythonPath @WorkerArgs
    $ExitCode = $LASTEXITCODE
    if ($ExitCode -ne 0) {
        $Tail = Get-RecentLogTail
        throw "Worker foreground exited with code $ExitCode. Recent logs:`n$Tail"
    }
    exit $ExitCode
}

Write-StartupLog "Starting worker in hidden background mode."
$Process = Start-Process -FilePath $PythonPath -ArgumentList $WorkerArgs -WorkingDirectory $ScriptDir -WindowStyle Hidden -RedirectStandardOutput $StdoutLog -RedirectStandardError $StderrLog -PassThru
Write-StartupLog "started_pid=$($Process.Id)"
Start-Sleep -Seconds 3
$Alive = Get-Process -Id $Process.Id -ErrorAction SilentlyContinue
if (-not $Alive) {
    $ExitCode = $Process.ExitCode
    $Tail = Get-RecentLogTail
    Write-StartupLog "Worker exited within 3 seconds. exit_code=$ExitCode"
    throw "Worker exited within 3 seconds. exit_code=$ExitCode. Recent logs:`n$Tail"
}

Write-StartupLog "Worker still alive after 3 seconds. pid=$($Process.Id)"
Write-Host "Worker $NodeId started in background. pid=$($Process.Id). startup_log=$StartupLog"
