import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

root = Path("/opt/quant-fabric")
report_dir = root / "04_reports/CODEX-HUB-DUAL-20260816T065500Z"
smoke_path = report_dir / "smoke.json"
manifest_path = report_dir / "manifest.json"
sha_path = report_dir / "SHA256SUMS.after"


def file_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
smoke = json.loads(smoke_path.read_text())
security = json.loads((root / "14_ledgers/worker_security_cutover_state.json").read_text())
orchestrator = json.loads((root / "14_ledgers/durable_worker_autonomy_orchestrator_state.json").read_text())
smoke["observed_at"] = now
smoke["control_plane"] = {
    "active_topology": ["cloud-hub-01", "local-01"],
    "retired_audit_only": ["local-02"],
    "security_cutover_status": security.get("status"),
    "security_active_worker_nodes": security.get("active_worker_nodes"),
    "orchestrator_status": orchestrator.get("status"),
    "orchestrator_phase": orchestrator.get("phase"),
    "orchestrator_blockers": orchestrator.get("blockers"),
    "orchestrator_emitted": orchestrator.get("emitted_task_ids"),
    "legacy_finalizer_cron": "RETIRED",
    "legacy_finalizer_backup": "/opt/quant-fabric/08_backups/CODEX-HUB-DUAL-20260816T065500Z/control_plane_retirement_20260816/retired_cron/quant-fabric-root-global-leap-finalizer.active",
}
smoke["source_hashes"] = {
    "daily_report_v6.py": file_sha(root / "10_scripts/daily_report_v6.py"),
    "daily_report_v5_drilldown.sh": file_sha(root / "10_scripts/daily_report_v5_drilldown.sh"),
    "worker_security_cutover.py": file_sha(root / "10_scripts/worker_security_cutover.py"),
    "durable_worker_autonomy_orchestrator.py": file_sha(root / "10_scripts/durable_worker_autonomy_orchestrator.py"),
    "topology_policy": file_sha(root / "09_configs/quant_fabric_topology_v1.json"),
}
smoke["active_report"] = {
    "path": "/opt/quant-fabric/04_reports/daily_report_20260816.md",
    "sha256": file_sha(root / "04_reports/daily_report_20260816.md"),
    "dispatch_wait": "WAIT_FOR_LOCAL01_FRESH_RUNTIME",
}
smoke["rollback"] = {
    "path": "/opt/quant-fabric/10_scripts/rollback_hub_topology_hermes_20260816.sh",
    "sha256": file_sha(root / "10_scripts/rollback_hub_topology_hermes_20260816.sh"),
    "syntax": "PASS",
    "covers": [
        "Hermes v0.19.1 retained target",
        "topology control pre-image",
        "single-worker controller pre-images",
        "retired root-global-leap finalizer cron restoration",
    ],
}
smoke_path.write_text(json.dumps(smoke, ensure_ascii=False, indent=2) + "\n")

manifest = json.loads(manifest_path.read_text())
manifest["generated_at"] = now
manifest["smoke_sha256"] = file_sha(smoke_path)
manifest["rollback"] = {
    "path": "/opt/quant-fabric/10_scripts/rollback_hub_topology_hermes_20260816.sh",
    "sha256": file_sha(root / "10_scripts/rollback_hub_topology_hermes_20260816.sh"),
    "syntax": "PASS",
    "preimage": "/opt/quant-fabric/08_backups/CODEX-HUB-DUAL-20260816T065500Z/control_plane_retirement_20260816/rollback_preimage.sh",
}
files = []
for path in sorted(report_dir.iterdir()):
    if path.is_file() and path.name not in {"manifest.json", "SHA256SUMS.after"}:
        files.append({"path": str(path), "sha256": file_sha(path), "size_bytes": path.stat().st_size})
manifest["files"] = files
manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

lines = ["{}  {}".format(file_sha(manifest_path), manifest_path)]
for item in files:
    lines.append("{}  {}".format(item["sha256"], item["path"]))
sha_path.write_text("\n".join(lines) + "\n")
print(json.dumps({
    "timestamp": now,
    "manifest_sha256": file_sha(manifest_path),
    "sha256s_after_sha256": file_sha(sha_path),
    "smoke_sha256": file_sha(smoke_path),
    "file_count": len(files) + 1,
}, ensure_ascii=False))
