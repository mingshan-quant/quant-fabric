import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
SEED = ROOT / "00_root_seed"
LEDGER = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
POINTER = SEED / "current_root_package.json"
ROOT_FILE = SEED / "distributed_quant_self_operating_root_v8.txt"
MANIFEST = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
BACKUP = Path("/opt/quant-fabric/08_backups/V8-V62-PROMOTION-20260820T194522Z")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_text(path: Path, content: str) -> None:
    temporary = path.with_name(f".{path.name}.sync-v62.{os.getpid()}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
manifest_identity = hashlib.sha256(
    json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
assert manifest_identity == "2d260262ed060f67341fc50fddf4a4a8aa8ee0ec3eedec4fce33123295e1c53b"
assert manifest.get("worker_version") == "V1.1.23.62"
assert sha(ROOT / "11_packages/local-worker-client_windows_v1.zip") == manifest["package_hash"]

root_before = ROOT_FILE.read_text(encoding="utf-8")
replacements = {
    "[CURRENT_NON_NORMATIVE_STATE_20260820]": "[CURRENT_NON_NORMATIVE_STATE_20260821]",
    "local_01_worker=1.1.23.59": "local_01_worker=1.1.23.62",
    "local_01_package_sha256=b58e86d1414b988504d090f2b5da3ab99431cb2986dd3f0e1dbc9bbf4bd7921a": "local_01_package_sha256=a4e75f05d742421de1d64119c20f985ab24556b7dabb925ef5cb7091c40eb185",
    "local_01_source_runtime_sha256=f2214251ce2b2155249e17241f46aa401d610027bb88a86ae4074c56bff07e58": "local_01_source_runtime_sha256=82b6e46b24ef142a805dac1799048df5e32e6750b1817efbfab1ae50967b2ed7",
    "local_01_manifest_identity=8bf790dbd42e0de419e34d03bb72931dc2a4774e3685b974fdcf955d1884d96d": "local_01_manifest_identity=2d260262ed060f67341fc50fddf4a4a8aa8ee0ec3eedec4fce33123295e1c53b",
    "local_01_durable_supervisor=SUPERVISOR_PROOF_PENDING": "local_01_durable_supervisor=DURABLE_AUTONOMY_PROVEN",
}
root_after = root_before
for old, new in replacements.items():
    assert old in root_after, old
    root_after = root_after.replace(old, new, 1)

atomic_text(ROOT_FILE, root_after)
root_sha = sha(ROOT_FILE)
pointer_before = json.loads(POINTER.read_text(encoding="utf-8"))
pointer_after = dict(pointer_before)
pointer_after["revision"] = "V8.0-20260821"
pointer_after["sha256"] = root_sha
pointer_after["worker_identity"] = {
    **(pointer_before.get("worker_identity") or {}),
    "worker_version": "1.1.23.62",
    "package_hash": manifest["package_hash"],
    "runtime_source_hash": manifest["source_hash"],
    "manifest_identity_hash": manifest_identity,
    "durable_supervisor_status": "DURABLE_AUTONOMY_PROVEN",
}
pointer_after["worker_release_promotion"] = {
    "delivery_id": "v8_deepseek_nonfixture_v62_promotion_20260821",
    "release_version": "V1.1.23.62",
    "package_hash": manifest["package_hash"],
    "source_hash": manifest["source_hash"],
    "manifest_identity": manifest_identity,
    "durable_state": str(LEDGER / "durable_worker_autonomy_state.json"),
    "durable_state_sha256": sha(LEDGER / "durable_worker_autonomy_state.json"),
    "lease_canary_task_id": "durable-autonomy-2d260262ed060f67-fc79c296e9dc4950-phase-a-lease-local-01",
    "lease_canary_result_details_sha256": "3c4ec82f1df77230721f87795767960aca9db14c4f1067adea03d60ae4b473d2",
    "promoted_at": datetime.now(timezone.utc).isoformat(),
}
atomic_text(POINTER, json.dumps(pointer_after, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

report = {
    "schema_version": "v8_root_worker_identity_promotion_manifest_v1",
    "event": "v8_root_worker_identity_promoted",
    "delivery_id": "v8_deepseek_nonfixture_v62_promotion_20260821",
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "active_root_version": "V8.0",
    "active_root_revision": pointer_after["revision"],
    "root_path": str(ROOT_FILE),
    "root_sha256": root_sha,
    "pointer_path": str(POINTER),
    "pointer_sha256": sha(POINTER),
    "worker_identity": pointer_after["worker_identity"],
    "manifest_path": str(MANIFEST),
    "manifest_file_sha256": sha(MANIFEST),
    "manifest_identity": manifest_identity,
    "package_path": str(ROOT / "11_packages/local-worker-client_windows_v1.zip"),
    "durable_state_path": str(LEDGER / "durable_worker_autonomy_state.json"),
    "durable_state_sha256": sha(LEDGER / "durable_worker_autonomy_state.json"),
    "backup_path": str(BACKUP),
    "trading_boundary": "engineering-only; L axis and all trading gates unchanged",
    "prior_root_sha256": pointer_before.get("sha256"),
    "prior_pointer_worker_identity": pointer_before.get("worker_identity"),
}
report_path = REPORTS / "v8_root_worker_identity_promotion_manifest_20260821.json"
atomic_text(report_path, json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": "ROOT_IDENTITY_SYNCED", "report": str(report_path), "report_sha256": sha(report_path), "root_sha256": root_sha, "pointer_sha256": sha(POINTER), "worker_identity": pointer_after["worker_identity"]}, ensure_ascii=False))
