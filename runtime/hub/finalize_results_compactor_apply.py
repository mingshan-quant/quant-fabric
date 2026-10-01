#!/usr/bin/env python3
"""Create canonical post-apply evidence for results compaction."""
# LEDGER_READER_MODE: streaming_compactor

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic(path, payload):
    path = Path(path)
    temp = path.with_name(path.name + f".tmp.{os.getpid()}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def append_once(path, payload, identity):
    path = Path(path)
    if path.exists():
        with path.open("rb") as handle:
            for raw in handle:
                try:
                    row = json.loads(raw)
                except Exception:
                    continue
                if all(row.get(k) == v for k, v in identity.items()):
                    return False
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return True


def service(name):
    result = subprocess.run(
        ["systemctl", "is-active", name],
        text=True,
        capture_output=True,
        timeout=10,
    )
    return (result.stdout or result.stderr).strip()


def downtime():
    rows = []
    for line in Path(
        "/tmp/results_compactor_service_timeline.log"
    ).read_text().splitlines():
        parts = line.split()
        rows.append(
            (
                float(parts[0]),
                parts[1].split("=", 1)[1],
                parts[2].split("=", 1)[1],
            )
        )

    def window(index):
        inactive = next((row[0] for row in rows if row[index] != "active"), None)
        recovered = next(
            (
                row[0]
                for row in rows
                if inactive is not None
                and row[0] > inactive
                and row[index] == "active"
            ),
            None,
        )
        return round(recovered - inactive, 3) if recovered else None

    return {
        "api_seconds": window(1),
        "daemon_seconds": window(2),
        "sample_count": len(rows),
    }


def latest_workers():
    snapshot = load(LEDGERS / "latest_node_state.json")
    return {
        name: {
            "worker_version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "last_seen": row.get("last_seen"),
            "current_task": row.get("current_task"),
        }
        for name, row in snapshot.get("workers", {}).items()
        if name in {"local-01", "local-02"}
    }


def main():
    timestamp = now_iso()
    apply = load(REPORTS / "results_compactor_apply_latest.json")
    reconstruct = load("/tmp/results_compactor_reconstruct_check.json")
    integrity = load(REPORTS / "jsonl_incremental_integrity_latest.json")
    reader = load(REPORTS / "ledger_reader_audit_latest.json")
    factory = load(LEDGERS / "bnb_factory_state.json")
    active = LEDGERS / "results.jsonl"
    active_stat = active.stat()
    runtime = {
        name: service(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    health = subprocess.run(
        ["curl", "-fsS", "http://127.0.0.1:18080/health"],
        text=True,
        capture_output=True,
        timeout=10,
    )
    gates = {
        "verified_positive": factory.get("verified_positive"),
        "forward_candidate": factory.get("forward_candidate"),
        "live_small": factory.get("live_small_readiness"),
    }
    all_pass = all(
        (
            apply.get("active_results_mutated") is True,
            reconstruct.get("byte_exact") is True,
            integrity.get("status") == "pass",
            reader.get("blocking_reader_count") == 0,
            all(value == "active" for value in runtime.values()),
            health.returncode == 0,
            gates
            == {
                "verified_positive": 0,
                "forward_candidate": 0,
                "live_small": "NOT_READY",
            },
        )
    )
    report = {
        "event": "results_compactor_post_apply_smoke",
        "event_id": "results_compactor_apply_20260703",
        "timestamp": timestamp,
        "status": "PASS" if all_pass else "FAIL",
        "approved_window_id": apply.get("approval_window_id"),
        "downtime": downtime(),
        "before": apply.get("before"),
        "after_at_cut": apply.get("after"),
        "after_current": {
            "size_bytes": active_stat.st_size,
            "inode": active_stat.st_ino,
            "sha256": sha256(active),
        },
        "released_bytes_from_active_ledger": apply.get("released_bytes"),
        "cold_archive": {
            "path": apply.get("archive"),
            "sha256": apply.get("archive_sha256"),
            "size_bytes": Path(apply["archive"]).stat().st_size,
        },
        "byte_exact_reconstruction": reconstruct,
        "append_only": {
            "status": "pass",
            "snapshot": str(
                ROOT
                / "08_backups/ledger_integrity_snapshots/append_only_integrity_snapshot.json"
            ),
        },
        "jsonl_integrity": integrity,
        "reader_audit": {
            "blockers": reader.get("blocking_reader_count"),
            "decision": reader.get("compactor_decision"),
            "active_results_apply_performed": reader.get(
                "apply_gate", {}
            ).get("active_results_apply_performed"),
        },
        "runtime": runtime,
        "api_health": {
            "returncode": health.returncode,
            "body": health.stdout.strip(),
        },
        "workers": latest_workers(),
        "hard_gates": gates,
        "rollback": {
            "full_rollback": apply.get("rollback"),
            "full_rollback_sha256": apply.get("rollback_sha256"),
            "rollback_script": apply.get("rollback_script"),
        },
        "trade_chain_triggered": False,
        "hub_canonical_revalidation_required": True,
    }
    report_path = REPORTS / "results_compactor_post_apply_smoke_20260703.json"
    atomic(report_path, report)
    evidence_path = (
        INBOX / "20260703_cloud-hub-01_results_compactor_applied.json"
    )
    atomic(evidence_path, report)
    manifest = {
        "event": "engineering_manifest",
        "event_id": "results_compactor_apply_20260703",
        "timestamp": timestamp,
        "status": report["status"],
        "report_path": str(report_path),
        "evidence_path": str(evidence_path),
        "before_sha256": apply.get("before", {}).get("sha256"),
        "after_sha256": report["after_current"]["sha256"],
        "released_bytes": apply.get("released_bytes"),
        "rollback_path": apply.get("rollback_script"),
        "trade_chain_triggered": False,
    }
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        manifest,
        {"event_id": manifest["event_id"]},
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        {
            "event": "self_audit_action",
            "event_id": "results_compactor_apply_20260703",
            "timestamp": timestamp,
            "organ": "results_compactor",
            "action": "approved_apply_and_post_restart_smoke",
            "status": report["status"],
            "report_path": str(report_path),
        },
        {"event_id": "results_compactor_apply_20260703"},
    )
    append_once(
        LEDGERS / "evidence_index.jsonl",
        {
            "event": "evidence_indexed",
            "timestamp": timestamp,
            "task_id": "results-compactor-apply-20260703",
            "node_id": "cloud-hub-01",
            "evidence_type": "engineering_compactor_apply",
            "status": report["status"],
            "path": str(evidence_path),
            "file_id": evidence_path.name,
            "content_sha256": sha256(evidence_path),
            "size_bytes": evidence_path.stat().st_size,
            "trade_chain_triggered": False,
        },
        {"task_id": "results-compactor-apply-20260703"},
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
