#!/usr/bin/env python3
"""Build the immutable V1.1.23.56 worker release from the verified V55 tree."""
import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone

PKG_DIR = "/opt/quant-fabric/11_packages/worker_releases/V1.1.23.56"
MANIFEST = "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest_v56.json"
ZIP = "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_v56.zip"
PATCHED_SOURCE = "/tmp/local_worker_client_v56.py"
LOG = "/opt/quant-fabric/05_logs/codex/repackage_v56.log"


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


os.makedirs(os.path.dirname(LOG), exist_ok=True)
logs = []
if 'VERSION = "1.1.23.56"' not in open(PATCHED_SOURCE, encoding="utf-8").read():
    raise SystemExit("patched source VERSION is not 1.1.23.56")
shutil.copy2(PATCHED_SOURCE, os.path.join(PKG_DIR, "local_worker_client.py"))

manifest = json.load(open(MANIFEST, encoding="utf-8"))
exclude = {
    "JOIN_LOCAL_02.txt",
    "install_scheduled_task_local_02.ps1",
    "start_local_02.ps1",
    "start_local_02_background.ps1",
    "worker_config.local-02.example.json",
    "worker_config.local-02.json",
}
files = []
for root, dirs, names in os.walk(PKG_DIR):
    dirs[:] = [name for name in dirs if name != "__pycache__"]
    for name in names:
        full = os.path.join(root, name)
        relative = os.path.relpath(full, PKG_DIR).replace(os.sep, "/")
        if relative in exclude or relative.endswith(".pyc"):
            continue
        files.append({
            "path": relative,
            "sha256": sha256_file(full),
            "size_bytes": os.path.getsize(full),
        })
files.sort(key=lambda item: item["path"])

zip_tmp = ZIP + ".v55.tmp"
with zipfile.ZipFile(zip_tmp, "w", zipfile.ZIP_DEFLATED) as archive:
    for item in files:
        archive.write(os.path.join(PKG_DIR, item["path"]), arcname=item["path"])
package_hash = sha256_file(zip_tmp)
package_size = os.path.getsize(zip_tmp)
source_hash = next(item["sha256"] for item in files if item["path"] == "local_worker_client.py")

manifest["worker_version"] = "V1.1.23.56"
manifest["current_worker_version"] = "V1.1.23.56"
manifest["source_hash"] = source_hash
manifest["package_hash"] = package_hash
manifest["zip_sha256"] = package_hash
manifest["package_size_bytes"] = package_size
manifest["files"] = files
manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
manifest.pop("manifest_identity_hash", None)
manifest_identity = canonical_hash(manifest)

manifest_tmp = MANIFEST + ".v55.tmp"
with open(manifest_tmp, "w", encoding="utf-8") as handle:
    json.dump(manifest, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
os.replace(manifest_tmp, MANIFEST)
os.replace(zip_tmp, ZIP)

logs.extend([
    "VERSION=1.1.23.56",
    f"SOURCE_SHA256={source_hash}",
    f"PACKAGE_SHA256={sha256_file(ZIP)}",
    f"PACKAGE_SIZE_BYTES={os.path.getsize(ZIP)}",
    f"MANIFEST_SHA256={sha256_file(MANIFEST)}",
    f"MANIFEST_IDENTITY_SHA256={manifest_identity}",
    f"FILE_COUNT={len(files)}",
    "MANIFEST_IDENTITY_FIELD_PRESENT=False",
])
with open(LOG, "w", encoding="utf-8") as handle:
    handle.write("\n".join(logs) + "\n")
print("\n".join(logs))
