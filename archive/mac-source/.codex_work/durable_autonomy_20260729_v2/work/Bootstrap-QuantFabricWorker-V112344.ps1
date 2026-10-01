#Requires -RunAsAdministrator
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("local-01", "local-02")]
    [string]$NodeId
)

$ErrorActionPreference = "Stop"
$ExpectedPackageSha256 = "a494695d560e616617d5522ad1ce100cdc2d36d2e0075e18ec6060de5ee8a143"
$PackageUrl = "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip"
$ManifestUrl = "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json"
$TempRoot = Join-Path $env:TEMP "quant-fabric-bootstrap-$NodeId-$([Guid]::NewGuid().ToString('N'))"
$ZipPath = Join-Path $TempRoot "worker.zip"
$ExtractDir = Join-Path $TempRoot "package"
New-Item -ItemType Directory -Force -Path $ExtractDir | Out-Null

try {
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
    Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
}
