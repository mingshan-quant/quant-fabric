#!/usr/bin/env python3
"""Seal the V6 autonomy uplift into Hub evidence and governance ledgers."""
# LEDGER_READER_MODE: legacy_cold_disabled

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence/inbox"
EVENT_ID = "codex_v6_engineering_autonomy_uplift_20260703"
REPORT = REPORTS / "codex_v6_engineering_autonomy_uplift_20260703.md"
MANIFEST = REPORTS / "codex_v6_engineering_autonomy_uplift_20260703_manifest.json"
ROLLBACK = (
    ROOT
    / "08_backups/codex_v6_autonomy_uplift_20260703/"
    "rollback_v6_autonomy_uplift_20260703.sh"
)

CHANGED = [
    ROOT / "10_scripts/jsonl_safe_reader.py",
    ROOT / "10_scripts/jsonl_incremental_integrity_guard.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts/daemon_status_watch.sh",
    ROOT / "10_scripts/daemon_runtime_hash_audit.py",
    ROOT / "10_scripts/append_only_guard.py",
    ROOT / "09_configs/hermes/memories/MEMORY.md",
    ROOT / "04_reports/v018_capability_absorption_20260703.md",
    ROOT
    / "09_configs/hermes/skills/devops/quant-fabric-self-operating/"
    "references/capability-adoption-and-highvalue-audit.md",
    Path("/etc/cron.d/quant-fabric-jsonl-integrity"),
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def write_json_atomic(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def has_event(path: Path, event_id: str, max_bytes=8 * 1024 * 1024):
    if not path.exists():
        return False
    with path.open("rb") as handle:
        size = path.stat().st_size
        handle.seek(max(0, size - max_bytes))
        if handle.tell():
            handle.readline()
        return event_id.encode() in handle.read()


def append_once(path: Path, event_id: str, payload):
    if has_event(path, event_id):
        return False
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if has_event(path, event_id):
            return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock, fcntl.LOCK_UN)
    return True


def main():
    timestamp = now_iso()
    level = read_json(LEDGERS / "level_gate_v2.json", {})
    integrity = read_json(
        REPORTS / "jsonl_incremental_integrity_latest.json", {}
    )
    readers = read_json(REPORTS / "ledger_reader_audit_latest.json", {})
    runtime = read_json(REPORTS / "daemon_runtime_hash_audit_latest.json", {})
    cron_stderr = read_json(REPORTS / "cron_stderr_audit_latest.json", {})
    files = [
        {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in CHANGED
        if path.exists()
    ]
    manifest = {
        "event": "engineering_manifest",
        "event_id": EVENT_ID,
        "timestamp": timestamp,
        "scope": "cloud-hub-01 engineering only",
        "files": files,
        "removed_redundant_file": "/opt/quant-fabric/HERMES.md",
        "canonical_context": "/opt/quant-fabric/.hermes.md",
        "rollback_path": str(ROLLBACK),
        "validation": {
            "jsonl_integrity": integrity.get("status"),
            "jsonl_unquarantined_errors": integrity.get(
                "unquarantined_error_count"
            ),
            "reader_blockers": readers.get("blocking_reader_count"),
            "reader_apply_ready": readers.get("apply_ready"),
            "daemon_runtime_mismatch": runtime.get("runtime_mismatch"),
            "cron_stderr_high_risk": cron_stderr.get("high_risk"),
        },
        "hard_gates": {
            "verified_positive": level.get("verified_positive", 0),
            "forward_candidate": level.get("forward_candidate", 0),
            "live_small_readiness": level.get(
                "live_small_readiness", "NOT_READY"
            ),
        },
        "trade_chain_triggered": False,
        "worker_package_changed": False,
    }
    write_json_atomic(MANIFEST, manifest)

    evidence_path = (
        INBOX / "20260703_cloud-hub-01_v6_engineering_autonomy_uplift.json"
    )
    evidence = {
        "event": "engineering_evidence",
        "event_id": EVENT_ID,
        "timestamp": timestamp,
        "node_id": "cloud-hub-01",
        "evidence_type": "v6_engineering_autonomy_uplift",
        "summary": (
            "EQ quarantine-aware readers, incremental JSONL integrity, "
            "freshness-source repair, observer noise suppression, reader "
            "audit closure, and Hermes v0.18 capability truth correction."
        ),
        "manifest_path": str(MANIFEST),
        "report_path": str(REPORT),
        "rollback_path": str(ROLLBACK),
        "hard_gates": manifest["hard_gates"],
    }
    write_json_atomic(evidence_path, evidence)
    evidence_sha = sha256(evidence_path)

    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        EVENT_ID,
        {**manifest, "manifest_path": str(MANIFEST)},
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        EVENT_ID,
        {
            "event": "self_audit_action",
            "event_id": EVENT_ID,
            "timestamp": timestamp,
            "source": "OpenAI Codex",
            "status": "completed",
            "summary": evidence["summary"],
            "manifest_path": str(MANIFEST),
            "report_path": str(REPORT),
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        EVENT_ID,
        {
            "event": "rule_self_audit",
            "event_id": EVENT_ID,
            "timestamp": timestamp,
            "status": "active",
            "rules": [
                "KNOWN_JSONL_CORRUPTION_USES_SHA_SIDECAR_NEW_ERRORS_ALERT",
                "DAEMON_FRESHNESS_USES_LIVE_HEARTBEAT_NOT_LEGACY_STATUS",
                "OBSERVER_IDENTICAL_ALL_FILTERED_AUDIT_MAX_ONCE_PER_6H",
                "HERMES_CONTEXT_PROOF_REQUIRES_SOURCE_PRECEDENCE_AND_PROMPT_SIZE",
            ],
        },
    )
    for suffix, root_cause, immunity in [
        (
            "eq_midline_quarantine_reader_noise",
            "A historical double-write row was skipped but re-alerted on every reader call.",
            "Match sidecar by stripped-line SHA; skip known COLD row; alert only new corruption.",
        ),
        (
            "daemon_legacy_freshness_false_loop",
            "The 15-minute watcher used a retired May status snapshot instead of the live heartbeat.",
            "Use systemd plus heartbeat age; suppress identical unhealthy alerts for six hours.",
        ),
        (
            "hermes_context_capability_false_closure",
            "Context filename precedence and Curator runtime were inferred without reading v0.18 source/runtime.",
            "Prove context bytes in the real cwd and prove Curator from status plus run artifacts.",
        ),
    ]:
        pattern_id = f"{EVENT_ID}_{suffix}"
        append_once(
            LEDGERS / "failure_patterns.jsonl",
            pattern_id,
            {
                "event": "failure_pattern_registered",
                "pattern_id": pattern_id,
                "pattern_name": suffix,
                "timestamp": timestamp,
                "severity": "P1",
                "status": "resolved",
                "root_cause": root_cause,
                "immunity_rule": immunity,
                "source": "OpenAI Codex",
                "report_path": str(REPORT),
            },
        )
    append_once(
        LEDGERS / "evidence_index.jsonl",
        EVENT_ID,
        {
            "event": "evidence_upload",
            "event_id": EVENT_ID,
            "timestamp": timestamp,
            "node_id": "cloud-hub-01",
            "evidence_type": "v6_engineering_autonomy_uplift",
            "filename": evidence_path.name,
            "stored_as": evidence_path.name,
            "size_bytes": evidence_path.stat().st_size,
            "content_sha256": evidence_sha,
            "report_path": str(REPORT),
        },
    )
    print(
        json.dumps(
            {
                "ok": True,
                "event_id": EVENT_ID,
                "manifest": str(MANIFEST),
                "evidence": str(evidence_path),
                "evidence_sha256": evidence_sha,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
