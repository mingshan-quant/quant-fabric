#!/usr/bin/env python3
import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
NOW = datetime.now(timezone.utc).isoformat()


def append_once(path, identity_key, identity_value, record):
    lock_path = path.with_name(path.name + ".lock")
    with open(lock_path, "a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open(encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        current = json.loads(line)
                    except Exception:
                        continue
                    if current.get(identity_key) == identity_value:
                        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                        return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    return True


append_once(
    LEDGERS / "failure_patterns.jsonl",
    "pattern_id",
    "canonical_tasks_rewritten_by_maintenance_20260701",
    {
        "event": "failure_pattern_observed",
        "pattern_id": "canonical_tasks_rewritten_by_maintenance_20260701",
        "timestamp": NOW,
        "severity": "CRITICAL",
        "pattern": "ICA guard and pool health rewrote canonical tasks.jsonl from historical pending rows",
        "root_cause": "raw pending scan plus in-place write instead of latest-state lifecycle append",
        "repair": "latest-state aggregation, locked append-only archive, results-first reconciliation",
        "evidence_path": "/opt/quant-fabric/04_reports/codex_v5_operational_unblock_20260701.md",
    },
)
append_once(
    LEDGERS / "failure_patterns.jsonl",
    "pattern_id",
    "min_backtest_absorption_daily_latency_20260701",
    {
        "event": "failure_pattern_observed",
        "pattern_id": "min_backtest_absorption_daily_latency_20260701",
        "timestamp": NOW,
        "severity": "HIGH",
        "pattern": "fresh min-backtest evidence waited for the daily report before EQ/factory consumption",
        "repair": "run min-backtest absorber in the existing 30-minute observer cycle",
        "evidence_path": "/opt/quant-fabric/04_reports/codex_v5_operational_unblock_20260701.md",
    },
)
append_once(
    LEDGERS / "self_audit_actions.jsonl",
    "action_id",
    "codex-v5-operational-unblock-20260701",
    {
        "event": "self_audit_action",
        "action_id": "codex-v5-operational-unblock-20260701",
        "timestamp": NOW,
        "status": "completed",
        "action_type": "evidence_and_task_control_plane_unblock",
        "result": {
            "min_backtest_absorption": "observer_cycle",
            "task_ledger": "latest_state_append_only",
            "truth_backed_closure_gaps": 0,
            "temporal_exit_task": "success",
            "temporal_exit_variants": 4,
            "temporal_exit_positive_variants": 0,
        },
        "report_path": "/opt/quant-fabric/04_reports/codex_v5_operational_unblock_20260701.md",
    },
)
append_once(
    LEDGERS / "rule_self_audit.jsonl",
    "rule_id",
    "U_TASK_LEDGER_LATEST_STATE_APPEND_ONLY_V2",
    {
        "event": "rule_self_audit",
        "rule_id": "U_TASK_LEDGER_LATEST_STATE_APPEND_ONLY_V2",
        "timestamp": NOW,
        "status": "active",
        "rule": "maintenance organs must aggregate latest task state and append terminal lifecycle; canonical task prefixes are immutable",
        "sentinel": "append_only_guard CFB-024-v2 rolling prefix SHA",
    },
)
append_once(
    LEDGERS / "rule_self_audit.jsonl",
    "rule_id",
    "U_TEMPORAL_UNSTABLE_TO_ONE_AFFECTED_SLICE_V1",
    {
        "event": "rule_self_audit",
        "rule_id": "U_TEMPORAL_UNSTABLE_TO_ONE_AFFECTED_SLICE_V1",
        "timestamp": NOW,
        "status": "active",
        "rule": "a completed unstable temporal parent may create one frozen-entry affected-slice diagnosis; it may not reopen forward/live gates",
        "evidence_task_id": "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260701-120539",
    },
)
append_once(
    LEDGERS / "engineering_manifest.jsonl",
    "manifest_id",
    "codex-v5-operational-unblock-20260701",
    {
        "event": "engineering_manifest",
        "manifest_id": "codex-v5-operational-unblock-20260701",
        "timestamp": NOW,
        "status": "applied_and_smoked",
        "scope": "cloud-hub-01-only",
        "manifest_path": "/opt/quant-fabric/04_reports/codex_v5_operational_unblock_manifest_20260701.json",
        "report_path": "/opt/quant-fabric/04_reports/codex_v5_operational_unblock_20260701.md",
        "rollback_path": "/opt/quant-fabric/08_backups/operational_unblock_20260630/rollback_operational_unblock.sh",
        "hard_gates": {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
        },
    },
)
print("operational_unblock_ledgers=written_or_already_present")
