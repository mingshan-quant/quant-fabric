#!/usr/bin/env python3
"""Build the Hub-side V1.1.23.17 worker package without touching workers."""

import hashlib
import json
import os
import py_compile
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
PACKAGES = ROOT / "11_packages"
WINDOWS = PACKAGES / "local-worker-client_windows_v1"
SECONDARY = PACKAGES / "local-worker-client_v1_1"
SOURCE = Path("/tmp/local_worker_client_v1123_17.py")
ZIP = PACKAGES / "local-worker-client_windows_v1.zip"
MANIFEST = PACKAGES / "local-worker-client_windows_v1_manifest.json"
BACKUP = ROOT / "08_backups/exit_signal_parameter_effectiveness_20260627T2300CST"
VERSION = "V1.1.23.17"
CAPABILITIES = [
    "strategy_parameter_effectiveness_probe_v1123_17",
    "strategy_parameter_consumption_proof_v1123_17",
    "exit_signal_mode_matrix_v1123_17",
    "exit_signal_variance_evidence_v1123_17",
]


def digest(path):
    value = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


text = SOURCE.read_text(encoding="utf-8")
if 'VERSION = "1.1.23.17"' not in text:
    raise RuntimeError("source_version_mismatch")
for token in CAPABILITIES[:3]:
    if token not in text:
        raise RuntimeError("missing_capability_in_source:" + token)

py_compile.compile(str(SOURCE), doraise=True)
for target in (WINDOWS / "local_worker_client.py", SECONDARY / "local_worker_client.py"):
    temp = target.with_name(target.name + ".v1123_17.tmp")
    shutil.copy2(SOURCE, temp)
    py_compile.compile(str(temp), doraise=True)
    os.replace(temp, target)

with tempfile.NamedTemporaryFile(
    prefix="local-worker-client_windows_v1.",
    suffix=".zip",
    dir=str(PACKAGES),
    delete=False,
) as handle:
    temp_zip = Path(handle.name)
try:
    with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(WINDOWS.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            archive.write(path, path.relative_to(WINDOWS).as_posix())
    with zipfile.ZipFile(temp_zip) as archive:
        names = set(archive.namelist())
        if "local_worker_client.py" not in names:
            raise RuntimeError("zip_missing_worker_source")
        archived = archive.read("local_worker_client.py")
        if hashlib.sha256(archived).hexdigest() != digest(
            WINDOWS / "local_worker_client.py"
        ):
            raise RuntimeError("zip_source_hash_mismatch")
    os.replace(temp_zip, ZIP)
finally:
    if temp_zip.exists():
        temp_zip.unlink()

manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
capabilities = list(manifest.get("capabilities") or [])
required = list(manifest.get("required_capabilities") or [])
for item in CAPABILITIES:
    if item not in capabilities:
        capabilities.append(item)
    if item not in required:
        required.append(item)
timestamp = datetime.now(timezone.utc).isoformat()
manifest.update(
    {
        "worker_version": VERSION,
        "current_worker_version": VERSION,
        "package_hash": digest(ZIP),
        "source_hash": digest(WINDOWS / "local_worker_client.py"),
        "capabilities": capabilities,
        "required_capabilities": required,
        "codex_patch": "exit_signal_parameter_effectiveness_v1123_17",
        "updated_at": timestamp,
        "notes": str(manifest.get("notes") or "")
        + "\nV1.1.23.17: QFMatrix generated strategies consume buy_rsi/sell_rsi through auditable exit_signal_mode expressions; matrix evidence includes generated strategy hashes, parameter consumption proof, signal_exit variance, and an automatic invariance escalation.",
        "rollback": {
            "backup_path": str(BACKUP),
            "previous_package_hash": manifest.get("package_hash"),
            "previous_version": manifest.get("worker_version"),
            "restore_files": [
                "packages/local_worker_client_windows_v1.py.before",
                "packages/local_worker_client_v1_1.py.before",
                "packages/local-worker-client_windows_v1.zip.before",
                "packages/local-worker-client_windows_v1_manifest.json.before",
            ],
        },
    }
)
temp_manifest = MANIFEST.with_name(MANIFEST.name + ".tmp")
temp_manifest.write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
os.replace(temp_manifest, MANIFEST)
print(
    json.dumps(
        {
            "version": VERSION,
            "package_hash": manifest["package_hash"],
            "source_hash": manifest["source_hash"],
            "manifest": str(MANIFEST),
            "zip": str(ZIP),
            "zip_size": ZIP.stat().st_size,
            "capabilities": CAPABILITIES,
            "backup": str(BACKUP),
        },
        ensure_ascii=False,
        indent=2,
    )
)
