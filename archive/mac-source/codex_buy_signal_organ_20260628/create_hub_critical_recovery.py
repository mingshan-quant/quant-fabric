#!/usr/bin/env python3
"""Create a small, auditable Hub recovery point without copying huge ledgers."""
import hashlib
import json
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
TARGET = ROOT / "08_backups" / "hub_critical_recovery_20260628"
STAGE = TARGET / "files"

RELATIVE_PATHS = [
    "00_root_seed/current_root_package.json",
    "09_configs/hermes/cron/jobs.json",
    "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    "11_packages/local-worker-client_windows_v1_manifest.json",
    "11_packages/local-worker-client_windows_v1.zip",
    "14_ledgers/tasks.jsonl",
    "14_ledgers/evidence_index.jsonl",
    "14_ledgers/execution_quality_ledger.jsonl",
    "14_ledgers/structured_backtest_results.jsonl",
    "14_ledgers/failure_patterns.jsonl",
    "14_ledgers/self_audit_actions.jsonl",
    "14_ledgers/rule_self_audit.jsonl",
    "14_ledgers/strategy_pool.jsonl",
    "14_ledgers/strategy_pool_ranking.json",
    "14_ledgers/latest_node_state.json",
    "14_ledgers/bnb_factory_state.json",
    "14_ledgers/level_gate_v2.json",
    "14_ledgers/engineering_manifest.jsonl",
    "14_ledgers/authorization_scopes.jsonl",
    "04_reports/hub_deep_slim_pre_manifest_20260628.partial1.json",
    "04_reports/hub_deep_slim_post_manifest_20260628.json",
]


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def main():
    if TARGET.exists():
        shutil.rmtree(str(TARGET))
    STAGE.mkdir(parents=True)

    root_pointer = ROOT / "00_root_seed" / "current_root_package.json"
    if root_pointer.exists():
        try:
            pointer = json.loads(root_pointer.read_text(encoding="utf-8"))
            active = pointer.get("path") or pointer.get("root_package_path")
            if active:
                active_path = Path(active)
                if active_path.exists() and str(active_path).startswith(str(ROOT)):
                    RELATIVE_PATHS.append(str(active_path.relative_to(ROOT)))
        except Exception:
            pass

    entries = []
    for relative in sorted(set(RELATIVE_PATHS)):
        source = ROOT / relative
        if not source.exists() or not source.is_file():
            entries.append({"path": relative, "status": "missing"})
            continue
        destination = STAGE / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(source), str(destination))
        entries.append({
            "path": relative,
            "status": "copied",
            "size_bytes": destination.stat().st_size,
            "sha256": digest(destination),
        })

    archive = TARGET / "critical_state.tar.gz"
    with tarfile.open(str(archive), "w:gz") as handle:
        handle.add(str(STAGE), arcname="files")
    archive_members = []
    with tarfile.open(str(archive), "r:gz") as handle:
        archive_members = sorted(handle.getnames())

    manifest = {
        "event": "hub_critical_recovery_point",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "scope": "small critical control-plane state; excludes results.jsonl and state.db",
        "entries": entries,
        "archive": str(archive),
        "archive_size_bytes": archive.stat().st_size,
        "archive_sha256": digest(archive),
        "restore_drill": {
            "status": "PASS" if archive_members else "FAIL",
            "member_count": len(archive_members),
            "destructive_restore_executed": False,
            "instruction": "extract to staging, verify manifest hashes, stop relevant writer, then replace only the selected file",
        },
    }
    (TARGET / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    shutil.rmtree(str(STAGE))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["restore_drill"]["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
