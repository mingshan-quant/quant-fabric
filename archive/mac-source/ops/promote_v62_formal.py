import hashlib
import json
import os
import shutil
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
PKG = ROOT / "11_packages"
LEDGER = ROOT / "14_ledgers"
ROOT_SEED = ROOT / "00_root_seed"
MANIFEST = PKG / "local-worker-client_windows_v1_manifest.json"
PACKAGE = PKG / "local-worker-client_windows_v1.zip"
SOURCE = PKG / "local-worker-client_windows_v1/local_worker_client.py"
V62_MANIFEST = PKG / "local-worker-client_windows_v1_v62_manifest.json"
V62_PACKAGE = PKG / "local-worker-client_windows_v1_v62.zip"
NODE_STATE = LEDGER / "latest_node_state.json"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_manifest_hash(manifest: dict) -> str:
    return hashlib.sha256(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def atomic_copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.v62.{os.getpid()}.tmp")
    shutil.copy2(source, temporary)
    os.replace(temporary, target)


def atomic_text(target: Path, content: str) -> None:
    temporary = target.with_name(f".{target.name}.v62.{os.getpid()}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, target)


manifest = json.loads(V62_MANIFEST.read_text(encoding="utf-8"))
package_hash = sha(V62_PACKAGE)
manifest_hash = canonical_manifest_hash(manifest)
if package_hash != manifest.get("package_hash"):
    raise SystemExit("v62_package_hash_mismatch")
if manifest_hash != "2d260262ed060f67341fc50fddf4a4a8aa8ee0ec3eedec4fce33123295e1c53b":
    raise SystemExit("v62_manifest_identity_unexpected")

stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup = ROOT / "08_backups" / f"V8-V62-PROMOTION-{stamp}"
backup.mkdir(parents=True, exist_ok=False)
backup_files = [
    PKG / "local-worker-client_windows_v1.zip",
    PKG / "local-worker-client_windows_v1_manifest.json",
    SOURCE,
    ROOT_SEED / "current_root_package.json",
    ROOT_SEED / "distributed_quant_self_operating_root_v8.txt",
    LEDGER / "worker_security_cutover_state.json",
    LEDGER / "durable_worker_autonomy_state.json",
    LEDGER / "worker_upgrade_intervention_state.json",
    LEDGER / "worker_capability_ledger.json",
    ROOT / "04_reports/worker_capability_contract_latest.json",
]
preimage = {}
for path in backup_files:
    if path.exists():
        relative = path.relative_to(ROOT)
        destination = backup / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        preimage[str(relative)] = sha(path)

atomic_copy(V62_PACKAGE, PACKAGE)
atomic_copy(V62_MANIFEST, MANIFEST)
with zipfile.ZipFile(V62_PACKAGE) as archive:
    payload = archive.read("local_worker_client.py")
atomic_text(SOURCE, payload.decode("utf-8"))
if sha(SOURCE) != str(manifest.get("source_hash")):
    raise SystemExit("v62_source_hash_mismatch_after_publish")

record = {
    "schema_version": "v8_worker_release_promotion_v1",
    "event": "v8_worker_release_promoted",
    "delivery_id": "v8_deepseek_nonfixture_v62_promotion_20260821",
    "applied_at": datetime.now(timezone.utc).isoformat(),
    "source": {
        "version": manifest.get("worker_version"),
        "package_hash": package_hash,
        "source_hash": manifest.get("source_hash"),
        "manifest_identity": manifest_hash,
        "manifest_file_sha256": sha(MANIFEST),
        "capability_count": len(manifest.get("capabilities", [])),
    },
    "fixed_paths": {"package": str(PACKAGE), "manifest": str(MANIFEST), "source": str(SOURCE)},
    "backup_path": str(backup),
    "preimage": preimage,
    "trading_boundary": "no forward dry-run, no live_small, no live trading, no funds or API key changes",
    "rollback": "restore backup_path files atomically, validate all preimage hashes, rerun formal projections",
}
report = ROOT / "04_reports/v8_v62_promotion_applied_20260821.json"
atomic_text(report, json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": "PUBLISHED_FIXED_ENDPOINT", "backup": str(backup), "report": str(report), "record_sha256": sha(report), "source": record["source"]}, ensure_ascii=False))
