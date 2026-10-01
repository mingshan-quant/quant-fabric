#Requires -RunAsAdministrator
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId
)

$ErrorActionPreference = "Stop"
$ExpectedPackageSha256 = "f03bd0bd872ffa177071ee546b661422ba3aac0c24d7747ffb2df115ad9b81ed"
$PackageUrl = "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip"
$ManifestUrl = "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json"
$TempRoot = Join-Path $env:TEMP "quant-fabric-bootstrap-$NodeId-$([Guid]::NewGuid().ToString('N'))"
$ZipPath = Join-Path $TempRoot "worker.zip"
$ExtractDir = Join-Path $TempRoot "package"
New-Item -ItemType Directory -Force -Path $ExtractDir | Out-Null

try {
    $SecretPath = Join-Path $PSScriptRoot "WORKER_API_TOKEN_ROTATION_SECRET.txt"
    if (Test-Path $SecretPath) {
        $WorkerToken = (Get-Content -Raw -Path $SecretPath).Trim()
    } else {
        $SecureToken = Read-Host "Paste the node-local worker token" -AsSecureString
        $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureToken)
        try { $WorkerToken = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer) }
    }
    if (-not $WorkerToken -or $WorkerToken.Length -lt 48) { throw "worker token missing or too short" }
    $env:QF_RECOVERY_WORKER_API_TOKEN = $WorkerToken
    Invoke-WebRequest -UseBasicParsing -Uri $PackageUrl -OutFile $ZipPath
    $Actual = (Get-FileHash -Algorithm SHA256 -Path $ZipPath).Hash.ToLowerInvariant()
    if ($Actual -ne $ExpectedPackageSha256) {
        throw "Pinned package SHA256 mismatch expected=$ExpectedPackageSha256 actual=$Actual"
    }
    Expand-Archive -Path $ZipPath -DestinationPath $ExtractDir -Force
    $Recovery = Join-Path $ExtractDir "Recover-QuantFabricWorker.ps1"
    if (-not (Test-Path $Recovery)) { throw "Recovery entrypoint missing from verified package" }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Recovery -NodeId $NodeId -ExpectedPackageSha256 $ExpectedPackageSha256 -PackageUrl $PackageUrl -ManifestUrl $ManifestUrl
    if ($LASTEXITCODE -ne 0) { throw "Recovery entrypoint failed with exit code $LASTEXITCODE" }
} finally {
    Remove-Item Env:QF_RECOVERY_WORKER_API_TOKEN -ErrorAction SilentlyContinue
    $WorkerToken = $null
    Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
}
