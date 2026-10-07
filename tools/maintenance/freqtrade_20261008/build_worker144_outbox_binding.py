"""Build a distinct immutable 144 maintenance successor from exact published 142."""
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

BASE = Path(__file__).resolve().parent
REPO = Path(sys.argv[1]).resolve()
sha = lambda raw: hashlib.sha256(raw).hexdigest()
package = (BASE / "local-worker-client_windows_v1.1.23.142.zip").read_bytes()
manifest_raw = (BASE / "local-worker-client_windows_v1.1.23.142_manifest.json").read_bytes()
assert sha(package) == "53dece84e39f4bc60d359b7b9f03f4b60f7b629b66b643b5e3139136e8024c12"
assert sha(manifest_raw) == "d5428fdc5b5cd6c206ac6d0363e506a5991bdfb9dc6be2ad13c35adb8b28819b"
manifest = json.loads(manifest_raw)
with zipfile.ZipFile(io.BytesIO(package)) as archive:
    infos = archive.infolist()
    old = {info.filename: archive.read(info.filename) for info in infos}
assert len(old) == len(infos) == len(manifest["files"]) == 42
assert {row["path"] for row in manifest["files"]} == set(old)
for row in manifest["files"]:
    assert sha(old[row["path"]]) == row["sha256"] and len(old[row["path"]]) == row["size_bytes"]
files = dict(old)
client = old["local_worker_client.py"]
assert sha(client) == "ba9c26225c5e5d683d4b294d19c4f49e03d0c5378435dc59229510be13d1040e"
assert client.count(b'VERSION = "1.1.23.142"') == 1
files["local_worker_client.py"] = client.replace(b'VERSION = "1.1.23.142"', b'VERSION = "1.1.23.144"', 1)
module = REPO / "runtime/worker/qf_worker_lifecycle_maintenance.py"
assert module.is_file() and not module.is_symlink() and module.stat().st_size < 65536
files[module.name] = module.read_bytes()
assert sha(files[module.name]) == "00f9f9137ec94c8da912fb0908ae0c69e6644d2ee383ce0ad1d3b4cb891774c0"
assert {name for name in old if old[name] != files[name]} == {module.name, "local_worker_client.py"}
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w") as archive:
    for info in infos:
        archive.writestr(copy.copy(info), files[info.filename])
body = buffer.getvalue()
original_manifest = copy.deepcopy(manifest)
manifest.update(worker_version="V1.1.23.144", current_worker_version="V1.1.23.144",
    generated_at=datetime.now(timezone.utc).isoformat(), package_hash=sha(body), package_size_bytes=len(body),
    source_hash=sha(files["local_worker_client.py"]),
    download_url="https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.1.23.144.zip")
for row in manifest["files"]:
    if row["path"] in {module.name, "local_worker_client.py"}:
        raw = files[row["path"]]
        row.update(sha256=sha(raw), size_bytes=len(raw))
allowed = {"worker_version", "current_worker_version", "generated_at", "package_hash",
           "package_size_bytes", "source_hash", "download_url", "files"}
assert all(manifest[key] == value for key, value in original_manifest.items() if key not in allowed)
manifest_body = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
receipt = {"schema": "qf_worker_diagnostic_successor_build_v1", "version": "1.1.23.144",
    "baseline_package_sha256": sha(package), "baseline_manifest_sha256": sha(manifest_raw),
    "baseline_source_hash": sha(client), "package_sha256": sha(body), "manifest_sha256": sha(manifest_body),
    "source_hash": manifest["source_hash"], "diagnostic_module_sha256": sha(files[module.name]),
    "manifest_identity_hash": sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                             separators=(",", ":")).encode()),
    "changed_members": ["local_worker_client.py", module.name], "added_members": [], "removed_members": [],
    "unchanged_members": 40, "files": len(files), "bytes": len(body),
    "manifest_policy_unchanged": True, "client_change": "exact142_VERSION_only",
    "freqtrade_reinstalled": False, "new_economic_results": 0, "published": False,
    "independent_qualification": "SEPARATE_EXACT_DIAGNOSTIC_SOURCE_AND_PACKAGE_REVIEW_REQUIRED"}
outputs = {"local-worker-client_windows_v1.1.23.144.zip": body,
           "local-worker-client_windows_v1.1.23.144_manifest.json": manifest_body,
           "worker144-candidate-build.json": (json.dumps(receipt, indent=2) + "\n").encode()}
assert not any((BASE / name).exists() for name in outputs)
for name, raw in outputs.items():
    with (BASE / name).open("xb") as stream:
        stream.write(raw)
print(json.dumps(receipt, indent=2))
