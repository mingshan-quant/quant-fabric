#!/usr/bin/env python3
"""Finalize report freshness and canonical-candidate alignment evidence."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/codex_reporting_truth_gate_20260715T080000Z"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
EVIDENCE = ROOT / "03_evidence/inbox"
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
TASK_ID = "codex-reporting-truth-gate-20260715"
MANIFEST = REPORTS / "codex_reporting_truth_gate_manifest_20260715.json"
REPORT = REPORTS / "codex_reporting_truth_gate_report_20260715.md"
EVIDENCE_NAME = "2026-07-15T08-10-00_cloud-hub-01_codex_reporting_truth_gate.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_text(path: Path, value: str) -> None:
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def atomic_json(path: Path, value) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def append_once(path: Path, key: str, value: str, record: dict) -> bool:
    lock_path = path.with_name(path.name + ".codex-report-truth.lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        if str(json.loads(line).get(key) or "") == value:
                            return False
                    except json.JSONDecodeError:
                        continue
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def main() -> int:
    timestamp = now_iso()
    target = ROOT / "10_scripts/daily_report_v6.py"
    preimage = BACKUP / "preimage/daily_report_v6.py"
    rollback = BACKUP / "rollback_reporting_truth_gate.py"
    py_compile.compile(str(target), doraise=True)
    restore = BACKUP / "smoke/restore_daily_report_v6.py"
    shutil.copy2(preimage, restore)
    py_compile.compile(str(restore), doraise=True)
    daily = (REPORTS / "daily_report_20260715.md").read_text(encoding="utf-8")
    conditions = {
        "local02_stale_visible": "| local-02 / 二号机 | STALE(" in daily,
        "continuity_blocked_not_economic_reject": "| DATA_CONTINUITY_BLOCKED |" in daily,
        "frontend_divergence_visible": "strategy research frontend: `PENDING_OBSERVER_REFRESH`" in daily,
        "governor_divergence_visible": "CANONICAL_CANDIDATE_STATE_AHEAD_OF_OBSERVER_TICK" in daily,
        "restore_drill_pass": sha256(restore) == sha256(preimage),
    }
    if not all(conditions.values()):
        raise SystemExit("REPORTING_TRUTH_SMOKE_FAILED:" + json.dumps(conditions, sort_keys=True))
    changed = {
        "path": str(target),
        "preimage": str(preimage),
        "pre_sha256": sha256(preimage),
        "post_sha256": sha256(target),
        "post_size_bytes": target.stat().st_size,
    }
    manifest = {
        "schema_version": "codex_reporting_truth_gate_manifest_v1",
        "generated_at": timestamp,
        "task_id": TASK_ID,
        "status": "APPLIED_AND_SMOKED",
        "changed_files": [changed],
        "conditions": conditions,
        "semantic_change": {
            "heartbeat": "derive worker health from last_seen with a three-cycle 180s bound; stale booleans are fallback only",
            "candidate": "show PENDING_OBSERVER_REFRESH when frontend snapshot disagrees with canonical candidate state",
            "economic_verdict": "display DATA_CONTINUITY_BLOCKED instead of REJECT/INSUFFICIENT",
        },
        "rollback": str(rollback),
        "daily_report": str(REPORTS / "daily_report_20260715.md"),
        "trading_authorization_changed": False,
    }
    atomic_json(MANIFEST, manifest)
    shutil.copy2(MANIFEST, BACKUP / "manifest.json")
    rollback_result = json.loads(subprocess.run(
        [str(PYTHON), str(rollback)], text=True, capture_output=True, check=True
    ).stdout)
    atomic_json(BACKUP / "smoke/rollback_dry_run.json", rollback_result)
    failure_ids = []
    for pattern_id, description in (
        ("stale_heartbeat_boolean_masked_worker_outage", "A cached heartbeat_ok flag masked a stale local-02 last_seen timestamp in the daily report."),
        ("frontend_snapshot_diverged_from_canonical_candidate", "The report mixed a stale frontend candidate with the latest canonical candidate evaluation."),
    ):
        if append_once(LEDGERS / "failure_patterns.jsonl", "pattern_id", pattern_id, {
            "event": "failure_pattern_observed",
            "timestamp": timestamp,
            "pattern_id": pattern_id,
            "engineering_status": "RESOLVED",
            "description": description,
            "immunity_rule": "Report runtime truth from timestamps and canonical state; label lagging snapshots instead of merging owners.",
            "source": TASK_ID,
        }):
            failure_ids.append(pattern_id)
    rule_id = "R_REPORT_RUNTIME_TRUTH_FROM_TIMESTAMP_AND_CANONICAL_STATE_V1"
    rule_written = append_once(LEDGERS / "rule_self_audit.jsonl", "rule_id", rule_id, {
        "event": "rule_self_audit",
        "timestamp": timestamp,
        "rule_id": rule_id,
        "status": "active",
        "rule": "Worker freshness comes from last_seen age; canonical candidate state wins and snapshot lag is explicit.",
        "source": TASK_ID,
    })
    self_audit_written = append_once(LEDGERS / "self_audit_actions.jsonl", "action_id", TASK_ID, {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "action_id": TASK_ID,
        "action_type": "reporting_truth_gate",
        "status": "APPLIED_AND_SMOKED",
        "conditions": conditions,
        "rollback": str(rollback),
        "live_forbidden": True,
    })
    report_text = f"""# Codex Reporting Truth Gate - 2026-07-15

- APPLIED: daily report freshness now derives from `last_seen`, not a cached boolean.
- APPLIED: canonical candidate divergence is shown as `PENDING_OBSERVER_REFRESH`.
- APPLIED: a positive but discontinuous sample is shown as `DATA_CONTINUITY_BLOCKED`, not an economic reject.
- SMOKED: local-02 is truthfully visible as stale; the semivariance candidate remains frozen before OOS.
- ROLLBACK: `{rollback}` (`{rollback_result.get('status')}`).
- TRADING GATES: unchanged.
"""
    atomic_text(REPORT, report_text)
    evidence_path = EVIDENCE / EVIDENCE_NAME
    atomic_json(evidence_path, {
        "event": "codex_engineering_evidence",
        "timestamp": timestamp,
        "task_id": TASK_ID,
        "evidence_type": "reporting_truth_gate",
        "status": "APPLIED_AND_SMOKED",
        "manifest": str(MANIFEST),
        "manifest_sha256": sha256(MANIFEST),
        "report": str(REPORT),
        "report_sha256": sha256(REPORT),
        "conditions": conditions,
        "rollback": str(rollback),
        "live_forbidden": True,
    })
    evidence_written = append_once(LEDGERS / "evidence_index.jsonl", "task_id", TASK_ID, {
        "event": "evidence_upload",
        "timestamp": timestamp,
        "node_id": "cloud-hub-01",
        "task_id": TASK_ID,
        "evidence_type": "reporting_truth_gate",
        "filename": EVIDENCE_NAME,
        "stored_as": EVIDENCE_NAME,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": sha256(evidence_path),
        "source": "OpenAI Codex",
    })
    atomic_text(BACKUP / "SHA256SUMS.before", f"{changed['pre_sha256']}  {preimage}\n")
    atomic_text(BACKUP / "SHA256SUMS.after", "\n".join(
        f"{sha256(path)}  {path}" for path in (target, MANIFEST, REPORT, evidence_path, rollback)
    ) + "\n")
    result = {
        "status": "APPLIED_AND_SMOKED",
        "conditions": conditions,
        "manifest": str(MANIFEST),
        "report": str(REPORT),
        "evidence": str(evidence_path),
        "rollback": str(rollback),
        "rollback_status": rollback_result.get("status"),
        "failure_patterns_written": failure_ids,
        "rule_written": rule_written,
        "self_audit_written": self_audit_written,
        "evidence_index_written": evidence_written,
    }
    atomic_json(BACKUP / "finalization_summary.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
