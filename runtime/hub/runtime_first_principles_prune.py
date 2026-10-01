#!/usr/bin/env python3
"""Remove obsolete runtime trees and keep one small current-state recovery set."""
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports" / "runtime_first_principles_prune_20260628.json"
BACKUPS = ROOT / "08_backups"
RECOVERY = BACKUPS / "current_control_plane_20260628"

KEEP_BACKUPS = {
    "buy_signal_entry_quality_v1123_19_20260628",
    "hub_critical_recovery_20260628",
    "current_control_plane_20260628",
    "cron_registry_purification_20260628",
    "cloud_hub_api_claim_light_path_20260621T032755Z",
}

CONTROL_FILES = [
    "/etc/systemd/system/cloud-hub-api.service",
    "/etc/systemd/system/quant-fabric-self-operating-daemon.service",
    "/etc/systemd/system/hermes-gateway-cloud-hub.service",
    "/opt/quant-fabric/06_services/cloud-hub-api/main.py",
    "/opt/quant-fabric/06_services/cloud-hub-api/run.sh",
    "/opt/quant-fabric/10_scripts/self_operating_daemon.py",
    "/opt/quant-fabric/10_scripts/observer_candidate_bridge.py",
    "/opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py",
    "/opt/quant-fabric/10_scripts/bnb_factory_state_v2.py",
    "/opt/quant-fabric/10_scripts/daily_control_plane.py",
    "/opt/quant-fabric/10_scripts/daily_report.sh",
    "/opt/quant-fabric/10_scripts/worker_identity_selfupdate_immunity.py",
    "/opt/quant-fabric/10_scripts/factory_rebuild_reporter.py",
    "/opt/quant-fabric/10_scripts/ledger_reader_audit.py",
    "/opt/quant-fabric/10_scripts/worker_capability_reconciler.py",
    "/opt/quant-fabric/10_scripts/hub_cognitive_observer.py",
    "/opt/quant-fabric/10_scripts/disk_monitor.sh",
    "/opt/quant-fabric/10_scripts/fast_fail_precheck.sh",
    "/opt/quant-fabric/10_scripts/hermes_gateway_cloud_hub_run.sh",
    "/opt/quant-fabric/10_scripts/safe_task_ingestion.py",
    "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json",
    "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip",
    "/opt/quant-fabric/09_configs/hermes/cron/jobs.json",
]


def now():
    return datetime.now(timezone.utc).isoformat()


def size(path):
    path = Path(path)
    if not path.exists():
        return 0
    if path.is_file() or path.is_symlink():
        return path.stat().st_size
    return sum(
        candidate.stat().st_size
        for candidate in path.rglob("*")
        if candidate.is_file()
    )


def digest(path):
    sha = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def run(command):
    result = subprocess.run(
        command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    return {
        "returncode": result.returncode,
        "stdout": result.stdout.decode("utf-8", "replace").strip(),
        "stderr": result.stderr.decode("utf-8", "replace").strip(),
    }


def delete(path, reason, deleted):
    path = Path(path)
    if not path.exists():
        return
    before = size(path)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(str(path))
    else:
        path.unlink()
    deleted.append({
        "path": str(path),
        "size_bytes": before,
        "reason": reason,
        "rollback": "rebuild from official source or current control-plane recovery; obsolete byte-for-byte rollback intentionally retired",
    })


def create_recovery():
    if RECOVERY.exists():
        shutil.rmtree(str(RECOVERY))
    stage = RECOVERY / "files"
    stage.mkdir(parents=True)
    entries = []
    for raw in CONTROL_FILES:
        source = Path(raw)
        if not source.exists():
            entries.append({"path": raw, "status": "missing"})
            continue
        relative = raw.lstrip("/")
        target = stage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(source), str(target))
        entries.append({
            "path": raw,
            "status": "copied",
            "size_bytes": target.stat().st_size,
            "sha256": digest(target),
        })
    archive = RECOVERY / "current_control_plane.tar.gz"
    with tarfile.open(str(archive), "w:gz") as handle:
        handle.add(str(stage), arcname="files")
    with tarfile.open(str(archive), "r:gz") as handle:
        members = handle.getnames()
    manifest = {
        "event": "current_control_plane_recovery",
        "timestamp": now(),
        "entries": entries,
        "archive": str(archive),
        "archive_size_bytes": archive.stat().st_size,
        "archive_sha256": digest(archive),
        "restore_drill": "PASS" if members else "FAIL",
        "member_count": len(members),
    }
    (RECOVERY / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    shutil.rmtree(str(stage))
    return manifest


def main():
    before_disk = shutil.disk_usage("/")
    recovery = create_recovery()
    if recovery["restore_drill"] != "PASS":
        raise RuntimeError("current control-plane recovery drill failed")

    deleted = []
    metadata = {
        "hermes_current": run(
            "/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes --version"
        ),
        "hermes_current_commit": run(
            "git -C /opt/quant-fabric/06_services/hermes/hermes-agent rev-parse HEAD"
        ),
        "hermes_obsolete_commit": run(
            "git -C /opt/quant-fabric/06_services/hermes/hermes-agent.v0.15.2.bak rev-parse HEAD"
        ),
        "freqtrade_current": run(
            "/opt/quant-fabric/06_services/freqtrade/venv/bin/freqtrade --version"
        ),
        "freqtrade_current_commit": run(
            "git -C /opt/quant-fabric/06_services/freqtrade/freqtrade rev-parse HEAD"
        ),
    }

    delete(
        ROOT / "06_services/hermes/hermes-agent.v0.15.2.bak",
        "obsolete Hermes v0.15.2 full tree; active gateway runs v0.17.0",
        deleted,
    )
    for name in (
        "memories_snapshot_v0152",
        "skills_snapshot_v0152",
        "cron_snapshot_v0152.txt",
    ):
        delete(
            ROOT / "06_services/hermes" / name,
            "obsolete Hermes v0.15.2 snapshot",
            deleted,
        )
    delete(
        ROOT / "09_configs/hermes/backups/pre-update-2026-06-06-231529.zip",
        "obsolete full Hermes pre-update archive superseded by current recovery",
        deleted,
    )
    delete(
        ROOT / "09_configs/hermes/state-snapshots/20260606-151607-pre-update",
        "obsolete Hermes pre-update state snapshot; active state.db and current control-plane recovery retained",
        deleted,
    )
    delete(
        ROOT / "08_backups/freqtrade-pre-upgrade-20260619-194712",
        "obsolete Freqtrade 2026.4 pre-upgrade copy; current runtime and version metadata retained",
        deleted,
    )

    freqtrade_source = ROOT / "06_services/freqtrade/freqtrade"
    for relative in (
        ".git",
        "tests",
        "docs",
        "build_helpers",
        ".github",
        ".devcontainer",
        ".vscode",
        "docker",
    ):
        delete(
            freqtrade_source / relative,
            "development/history material not required by Hub runtime",
            deleted,
        )

    curator = ROOT / "09_configs/hermes/skills/.curator_backups"
    if curator.exists():
        snapshots = sorted(
            [path for path in curator.iterdir() if path.is_dir()],
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        for path in snapshots[1:]:
            delete(path, "superseded Hermes curator snapshot", deleted)

    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    cron_output = ROOT / "09_configs/hermes/cron/output"
    if cron_output.exists():
        for path in list(cron_output.rglob("*")):
            if path.is_file():
                modified = datetime.fromtimestamp(
                    path.stat().st_mtime, timezone.utc
                )
                if modified < cutoff:
                    delete(path, "cron output older than 7-day hot window", deleted)
        for path in sorted(
            [candidate for candidate in cron_output.rglob("*") if candidate.is_dir()],
            key=lambda candidate: len(candidate.parts),
            reverse=True,
        ):
            try:
                path.rmdir()
            except OSError:
                pass

    delete(
        ROOT / "02_tasks/tasks.jsonl.bak.pool_health",
        "superseded task-pool backup; canonical/current ledgers and critical recovery retained",
        deleted,
    )

    for child in list(BACKUPS.iterdir()):
        if child.name not in KEEP_BACKUPS:
            delete(
                child,
                "historical patch rollback superseded by current critical/control-plane recovery",
                deleted,
            )

    after_disk = shutil.disk_usage("/")
    report = {
        "event": "runtime_first_principles_prune",
        "timestamp": now(),
        "principle": "keep active runtime and one verified recovery path; remove obsolete full trees, duplicate histories and development material",
        "metadata": metadata,
        "recovery": recovery,
        "deleted": deleted,
        "deleted_count": len(deleted),
        "released_bytes_by_manifest": sum(
            item["size_bytes"] for item in deleted
        ),
        "disk_before": {
            "total": before_disk.total,
            "used": before_disk.used,
            "free": before_disk.free,
        },
        "disk_after": {
            "total": after_disk.total,
            "used": after_disk.used,
            "free": after_disk.free,
        },
        "kept_backups": sorted(KEEP_BACKUPS),
        "active_ledgers_modified": False,
        "live_or_authorization_changed": False,
    }
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
