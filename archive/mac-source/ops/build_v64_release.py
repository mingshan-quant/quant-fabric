import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
WORK = ROOT / "v63_package_work_20260821"
BASE_MANIFEST = ROOT / "local-worker-client_windows_v1_v63_manifest.json"
OUT_PACKAGE = ROOT / "local-worker-client_windows_v1_v64.zip"
OUT_MANIFEST = ROOT / "local-worker-client_windows_v1_v64_manifest.json"


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def canonical_hash(value: dict) -> str:
    return sha_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


manifest = json.loads(BASE_MANIFEST.read_text(encoding="utf-8"))
manifest["worker_version"] = "V1.1.23.64"
manifest["current_worker_version"] = "V1.1.23.64"
manifest["manifest_id"] = "local-worker-client_windows_v1_V1.1.23.64"
manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
manifest["notes"] = str(manifest.get("notes", "")) + "\nV1.1.23.64: align runtime capability report with the v63 DeepSeek resolver and research capabilities; no trading semantics."

files = []
for path in sorted(WORK.iterdir(), key=lambda p: p.name.lower()):
    if path.is_file() and not path.name.startswith("worker_release_manifest"):
        files.append({"path": path.name, "sha256": sha_file(path)})
manifest["files"] = files
manifest["source_hash"] = sha_file(WORK / "local_worker_client.py")

with zipfile.ZipFile(OUT_PACKAGE, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for item in files:
        path = WORK / item["path"]
        info = zipfile.ZipInfo(item["path"])
        info.date_time = (2026, 8, 21, 0, 0, 0)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, path.read_bytes())

manifest["package_hash"] = sha_file(OUT_PACKAGE)
manifest["zip_sha256"] = manifest["package_hash"]
manifest["package_size_bytes"] = OUT_PACKAGE.stat().st_size
OUT_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

print(json.dumps({
    "package": str(OUT_PACKAGE),
    "package_hash": manifest["package_hash"],
    "package_size_bytes": manifest["package_size_bytes"],
    "manifest": str(OUT_MANIFEST),
    "manifest_file_sha256": sha_file(OUT_MANIFEST),
    "manifest_identity_hash": canonical_hash(manifest),
    "source_hash": manifest["source_hash"],
    "capability_count": len(manifest.get("capabilities", [])),
}, ensure_ascii=False, indent=2))
