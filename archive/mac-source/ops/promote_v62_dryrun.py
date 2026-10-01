import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

root = Path("/opt/quant-fabric")
files = [
    root / "11_packages/local-worker-client_windows_v1.zip",
    root / "11_packages/local-worker-client_windows_v1_manifest.json",
    root / "11_packages/local-worker-client_windows_v1_v62.zip",
    root / "11_packages/local-worker-client_windows_v1_v62_manifest.json",
    root / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    root / "00_root_seed/current_root_package.json",
    root / "00_root_seed/distributed_quant_self_operating_root_v8.txt",
    root / "14_ledgers/worker_security_cutover_state.json",
    root / "14_ledgers/durable_worker_autonomy_state.json",
    root / "14_ledgers/worker_upgrade_intervention_state.json",
]


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


manifest_path = root / "11_packages/local-worker-client_windows_v1_v62_manifest.json"
package_path = root / "11_packages/local-worker-client_windows_v1_v62.zip"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
manifest_identity = hashlib.sha256(
    json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
plan = {
    "schema_version": "v8_worker_release_promotion_dry_run_v1",
    "event": "DRY_RUN",
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "delivery_id": "v8_deepseek_nonfixture_v62_promotion_20260821",
    "scope": "publish v62 worker identity into fixed Hub release endpoint and V8.0 worker identity; no trading or credential changes",
    "preimage": {str(path): sha(path) if path.exists() else None for path in files},
    "source": {
        "version": manifest.get("worker_version"),
        "package_hash": sha(package_path),
        "manifest_file_sha256": sha(manifest_path),
        "manifest_identity": manifest_identity,
        "source_hash": manifest.get("source_hash"),
        "capabilities": len(manifest.get("capabilities", [])),
    },
    "actions": [
        "create immutable preimage backup of fixed release, root pointer, root file and governance ledgers",
        "atomically replace fixed package and manifest with v62 release copies",
        "update active V8.0 root worker_identity to v62 and recompute root sha/pointer sha",
        "recompute worker capability, durable autonomy, security cutover and dispatch projections using formal scripts",
        "restart only Hub API services if required by package cache; do not restart local-01",
    ],
    "risk_classes": ["PACKAGE_ATTESTATION", "RECOVERY_SAFE", "RESEARCH_EXECUTION"],
    "rollback": "restore preimage files atomically, validate hashes, recompute projections, restart Hub API only if required",
    "trading_boundary": "no forward dry-run, no live_small, no live trading, no funds or API key changes",
}
output = root / "04_reports/v8_v62_promotion_dry_run_20260821.json"
temporary = output.with_suffix(output.suffix + ".tmp")
temporary.write_text(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
os.replace(temporary, output)
print(json.dumps({"dry_run_path": str(output), "dry_run_sha256": sha(output), "source": plan["source"], "preimage_count": len(plan["preimage"])}, ensure_ascii=False))
