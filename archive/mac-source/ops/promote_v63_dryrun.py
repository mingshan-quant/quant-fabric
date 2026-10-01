import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
PKG = ROOT / "11_packages"
V63_PACKAGE = PKG / "local-worker-client_windows_v1_v63.zip"
V63_MANIFEST = PKG / "local-worker-client_windows_v1_v63_manifest.json"
FIXED_PACKAGE = PKG / "local-worker-client_windows_v1.zip"
FIXED_MANIFEST = PKG / "local-worker-client_windows_v1_manifest.json"
FIXED_SOURCE = PKG / "local-worker-client_windows_v1/local_worker_client.py"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


manifest = json.loads(V63_MANIFEST.read_text(encoding="utf-8"))
identity = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
if manifest.get("worker_version") != "V1.1.23.63":
    raise SystemExit("unexpected_v63_version")
if sha(V63_PACKAGE) != manifest.get("package_hash"):
    raise SystemExit("v63_package_hash_mismatch")
if identity != "18ab3f4a613d210725dfdd5dfdeeb37b0bbba2ac61e9f464e805055ac41a7c53":
    raise SystemExit(f"v63_manifest_identity_unexpected:{identity}")
report = {
    "schema_version": "v8_worker_release_promotion_dry_run_v1",
    "event": "DRY_RUN",
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "delivery_id": "v8_deepseek_runtime_locator_v63_promotion_20260821",
    "scope": "publish v63 launcher resolution into the fixed worker release endpoint; no trading or credential changes",
    "preimage": {str(p): sha(p) if p.exists() else None for p in (FIXED_PACKAGE, FIXED_MANIFEST, FIXED_SOURCE)},
    "source": {
        "version": manifest.get("worker_version"),
        "package_hash": sha(V63_PACKAGE),
        "manifest_file_sha256": sha(V63_MANIFEST),
        "manifest_identity": identity,
        "source_hash": manifest.get("source_hash"),
        "capabilities": len(manifest.get("capabilities", [])),
    },
    "actions": [
        "backup fixed package, fixed manifest and fixed source",
        "atomically replace fixed package and fixed manifest with v63",
        "atomically replace Hub package source projection with v63 source",
        "dispatch one task-pinned v62-to-v63 self-update through the current SYSTEM WorkerHost",
        "restore the preimage if package, runtime identity or activation proof fails",
    ],
    "rollback": "restore the fixed endpoint and source from the recorded preimage; do not alter trading gates",
    "trading_boundary": "research-only engineering; no forward dry-run, live-small, live trading, funds or API key changes",
}
out = ROOT / "04_reports/v8_v63_promotion_dry_run_20260821.json"
out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps({"path": str(out), "sha256": sha(out), "preimage": report["preimage"], "source": report["source"]}, ensure_ascii=False))
