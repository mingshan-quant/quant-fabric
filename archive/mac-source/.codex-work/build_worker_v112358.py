from __future__ import annotations

import hashlib
import json
import os
import stat
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent / "worker_v112358"
BASE = ROOT / "base_manifest.json"
ZIP_PATH = ROOT / "local-worker-client_windows_v1_v112358.zip"
FILES = [
    "Install-WorkerHostScheduledTask.ps1",
    "JOIN_LOCAL_01.txt",
    "README_LOCAL_WINDOWS.txt",
    "Recover-QuantFabricWorker.ps1",
    "Start-QuantFabricWorker.ps1",
    "WorkerHost.ps1",
    "cloud_hub_worker_ca.pem",
    "install_scheduled_task_local_01.ps1",
    "local_worker_client.py",
    "start_local_01.ps1",
    "start_local_01_background.ps1",
    "worker_config.local-01.example.json",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for name in FILES:
        path = ROOT / name
        info = zipfile.ZipInfo(name)
        info.date_time = (2026, 8, 18, 23, 5, 0)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(info, path.read_bytes())

manifest = json.loads(BASE.read_text(encoding="utf-8"))
source_hash = sha256_file(ROOT / "local_worker_client.py")
package_hash = sha256_file(ZIP_PATH)
manifest["current_worker_version"] = "V1.1.23.58"
manifest["worker_version"] = "V1.1.23.58"
manifest["source_hash"] = source_hash
manifest["package_hash"] = package_hash
manifest["zip_sha256"] = package_hash
manifest["package_size_bytes"] = ZIP_PATH.stat().st_size
manifest["zip_path"] = "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip"
manifest["updated_at"] = "2026-08-18T15:18:00Z"
manifest["generated_at"] = "2026-08-18T15:18:00Z"
manifest["download_url"] = "https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip"
manifest["manifest_url"] = "https://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json"
manifest["files"] = [
    {
        "path": name,
        "size_bytes": (ROOT / name).stat().st_size,
        "sha256": sha256_file(ROOT / name),
    }
    for name in FILES
]
for field in ("capabilities", "required_capabilities", "routing_capabilities", "runtime_capabilities"):
    values = manifest.get(field) or []
    marker = "freqtrade_venv_preservation_and_process_gate_v1123_58"
    if marker not in values:
        values.append(marker)
    manifest[field] = values
manifest["release_notes"] = list(manifest.get("release_notes") or []) + [
    "V1.1.23.57 makes Freqtrade install idempotency target-aware: when expected_official_version is supplied, both freqtrade and freqtrade-client must match it before the handler may skip reconciliation; post-install success is fail-closed on version drift. V1.1.23.58 preserves or recreates the .venv when replacing the official source tree and classifies only actual freqtrade trade commands as trading processes. No trading, API-key, forward, or live semantics changed."
]
manifest["codex_patch"] = {
    "id": "codex_official_baseline_freqtrade_alignment_v112358_20260818T151800Z",
    "summary": "Target-aware official Freqtrade/freqtrade-client alignment gate; closes the prior false already-satisfied result where the client executable remained on 2026.5 while the engine was 2026.7.",
    "backup": "/opt/quant-fabric/08_backups/CODEX-OFFICIAL-CLEANUP-20260818T143217Z/worker_v112358_preimage",
    "trading_boundary": "engineering-only; no exchange API, no trade, no forward, no live-small, no capital",
}
manifest["rollback"] = {
    "note": "Restore the v1.1.23.56 ZIP, loose source and manifest atomically, then restart the SYSTEM WorkerHost through the normal update contract.",
    "path": "/opt/quant-fabric/08_backups/CODEX-OFFICIAL-CLEANUP-20260818T143217Z/rollback_worker_v112358.sh",
    "preimage": "/opt/quant-fabric/08_backups/CODEX-OFFICIAL-CLEANUP-20260818T143217Z/worker_v112358_preimage",
    "restores_worker_version": "V1.1.23.57",
}
manifest["hash_semantics"]["source_hash"] = "sha256 of the actually executing local_worker_client.py"
out = ROOT / "local-worker-client_windows_v1_v112358_manifest.json"
out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"zip": str(ZIP_PATH), "package_hash": package_hash, "source_hash": source_hash, "size": ZIP_PATH.stat().st_size, "manifest": str(out)}, indent=2))
