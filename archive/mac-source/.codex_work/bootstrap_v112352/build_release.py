import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

root = Path("/opt/quant-fabric")
pkg = root / "11_packages/local-worker-client_windows_v1"
old_zip = root / "11_packages/local-worker-client_windows_v1.zip"
old_manifest_path = root / "11_packages/local-worker-client_windows_v1_manifest.json"
new_dir = root / "11_packages/local-worker-client_windows_v1_v112352"
new_zip = root / "11_packages/local-worker-client_windows_v1_v112352.zip"
new_manifest_path = root / "11_packages/local-worker-client_windows_v1_v112352_manifest.json"
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup = root / "08_backups" / f"CODEX-BOOTSTRAP-V112352-{stamp}"
dry_run = root / "04_reports" / f"codex_bootstrap_v112352_dry_run_{stamp}.json"
source = Path(os.environ["QF_PATCH_SOURCE"])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


if not source.exists():
    raise SystemExit("patched source missing")
if new_dir.exists():
    shutil.rmtree(new_dir)
if new_zip.exists():
    new_zip.unlink()
if new_manifest_path.exists():
    new_manifest_path.unlink()

backup.mkdir(parents=True)
(backup / "preimage").mkdir()
for path in [pkg, old_zip, old_manifest_path]:
    target = backup / "preimage" / path.name
    if path.is_dir():
        shutil.copytree(path, target)
    else:
        shutil.copy2(path, target)

shutil.copytree(pkg, new_dir)
shutil.copy2(source, new_dir / "local_worker_client.py")
python = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
compile_proc = subprocess.run(
    [python, "-m", "py_compile", str(new_dir / "local_worker_client.py")],
    capture_output=True,
    text=True,
)
if compile_proc.returncode:
    raise SystemExit(f"py_compile failed: {compile_proc.stderr[:1000]}")

zip_tmp = Path(tempfile.mkstemp(prefix="qf-v112352-", suffix=".zip", dir="/tmp")[1])
with zipfile.ZipFile(zip_tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for path in sorted(new_dir.iterdir()):
        if path.is_file():
            archive.write(path, arcname=path.name)
package_hash = sha(zip_tmp)

manifest = json.loads(old_manifest_path.read_text(encoding="utf-8"))
manifest["schema_version"] = "quant_fabric_worker_package_manifest_v2"
manifest["worker_version"] = "V1.1.23.52"
manifest["source_hash"] = sha(new_dir / "local_worker_client.py")
manifest["package_hash"] = package_hash
capabilities = list(manifest.get("capabilities") or [])
new_capability = "worker_topology_aware_startup_governance_v1123_52"
if new_capability not in capabilities:
    capabilities.append(new_capability)
manifest["capabilities"] = capabilities
manifest["files"] = [
    {"path": path.name, "sha256": sha(path), "size_bytes": path.stat().st_size}
    for path in sorted(new_dir.iterdir())
    if path.is_file()
]
manifest_identity = hashlib.sha256(
    json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()
new_manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
shutil.copy2(zip_tmp, new_zip)
zip_tmp.unlink()

validation = {
    "zip_sha256": sha(new_zip),
    "source_sha256": sha(new_dir / "local_worker_client.py"),
    "manifest_identity_hash": manifest_identity,
    "worker_version": manifest["worker_version"],
    "capability_count": len(capabilities),
    "file_count": len(manifest["files"]),
    "active_topology": ["local-01"],
    "retired_topology": ["local-02"],
    "code_change": "governance gate derives required launchers from active worker topology; retired-node launchers are audit-only",
    "py_compile": "PASS",
}
if validation["zip_sha256"] != package_hash:
    raise SystemExit("zip hash drift")

dry = {
    "schema_version": "codex_bootstrap_v112352_dry_run_v1",
    "status": "DRY_RUN_PASS",
    "created_at": datetime.now(timezone.utc).isoformat(),
    "operation": "publish_worker_package_and_manifest",
    "target": {
        "package_zip": str(old_zip),
        "manifest": str(old_manifest_path),
        "release_dir": str(pkg),
        "desired_worker_version": "V1.1.23.52",
        "active_topology": ["local-01"],
        "retired_topology_audit_only": ["local-02"],
    },
    "preimage": {
        "backup_dir": str(backup),
        "zip_sha256": sha(old_zip),
        "manifest_sha256": sha(old_manifest_path),
        "source_sha256": sha(pkg / "local_worker_client.py"),
    },
    "candidate": validation | {
        "candidate_package_zip": str(new_zip),
        "candidate_manifest": str(new_manifest_path),
        "candidate_release_dir": str(new_dir),
    },
    "impact": "one controlled local-01 worker restart through existing pinned package chain; no credentials, API scope, trading, forward or live-small changes",
    "rollback": "restore preimage package directory, ZIP and manifest; restore desired identity only through the existing formal package/pointer chain if activation begins",
    "failure_abort": [
        "candidate hash mismatch",
        "manifest file proof mismatch",
        "py_compile failure",
        "worker not idle or current identity drift",
        "any trade/forward/live process observed",
        "formal task ingestion rejects exact pinned identities",
    ],
}
dry_run.write_text(json.dumps(dry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"backup": str(backup), "dry_run": str(dry_run), "new_dir": str(new_dir), "new_zip": str(new_zip), "new_manifest": str(new_manifest_path), "validation": validation}, ensure_ascii=False, indent=2))
