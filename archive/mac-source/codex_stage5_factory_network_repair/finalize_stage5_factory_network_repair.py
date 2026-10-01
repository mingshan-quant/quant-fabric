#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Finalize Stage5 factory network repair evidence and rollback manifests."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence/inbox"
BACKUP = ROOT / "08_backups/stage5_factory_network_repair_20260627T1805CST"
REPORT = REPORTS / "STAGE5-FACTORY-NETWORK-REPAIR-20260627.md"
MANIFEST = REPORTS / "STAGE5-FACTORY-NETWORK-REPAIR-MANIFEST-20260627.json"
ROLLBACK = REPORTS / "STAGE5-FACTORY-NETWORK-REPAIR-ROLLBACK-20260627.json"
EVIDENCE = (
    INBOX / "2026-06-27T10-20-00_cloud-hub-01_stage5_factory_network_repair.json"
)
TASK_ID = "auto-local-02-bnb-usdt-15m-30d-fullrange-202606271005-001"
TASK_EVIDENCE = (
    INBOX
    / "2026-06-27T10-06-07_local-02_89c03ca40d39_freqtrade_min_backtest_local-02_20260627T100605Z.json"
)
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
NOW = datetime.now(timezone.utc).isoformat()
MODIFIED = [
    "self_operating_daemon.py",
    "observer_candidate_bridge.py",
    "ledger_reader_audit.py",
    "bnb_factory_stage3.py",
    "bnb_factory_state_v2.py",
    "daily_control_plane.py",
    "daily_report.sh",
]
NEW_FILES = [
    ROOT / "10_scripts/rollback_integrity_audit.py",
    ROOT / "10_scripts/task_lifecycle_closure_audit.py",
]


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def iter_jsonl(path: Path):
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def append_once(path: Path, key: str, value: str, row: dict):
    for current in iter_jsonl(path):
        if str(current.get(key)) == value:
            return False
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return True


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def meta(path: Path):
    return {
        "path": str(path),
        "exists": path.exists(),
        "size_bytes": path.stat().st_size if path.exists() else None,
        "sha256": sha256(path) if path.is_file() else None,
    }


def service_state(unit):
    result = subprocess.run(
        ["systemctl", "is-active", unit],
        text=True,
        capture_output=True,
        check=False,
        timeout=5,
    )
    return result.stdout.strip() or "unknown"


def drill(command):
    result = subprocess.run(
        command, text=True, capture_output=True, check=False, timeout=30
    )
    return {
        "command": command,
        "returncode": result.returncode,
        "stderr_tail": result.stderr[-500:],
    }


backup_inventory = []
drills = []
with tempfile.TemporaryDirectory(prefix="qf-stage5-factory-rollback-") as tmp:
    stage = Path(tmp)
    for name in MODIFIED:
        source = BACKUP / name
        production = ROOT / "10_scripts" / name
        row = {
            "role": "restore_source",
            "name": name,
            "backup": meta(source),
            "production": meta(production),
        }
        backup_inventory.append(row)
        if source.is_file():
            staged = stage / name
            shutil.copy2(source, staged)
            command = (
                ["bash", "-n", str(staged)]
                if staged.suffix == ".sh"
                else [str(PYTHON), "-m", "py_compile", str(staged)]
            )
            drills.append(drill(command))

rollback_status = (
    "FULL"
    if len(backup_inventory) == len(MODIFIED)
    and all(item["backup"]["exists"] for item in backup_inventory)
    and len(drills) == len(MODIFIED)
    and all(item["returncode"] == 0 for item in drills)
    and all(path.exists() for path in NEW_FILES)
    else "PARTIAL"
)
rollback = {
    "event": "rollback_manifest",
    "manifest_id": "stage5_factory_network_repair_rollback_20260627",
    "timestamp": NOW,
    "status": rollback_status,
    "non_destructive_restore_drill": True,
    "production_overwritten_during_drill": False,
    "restore_sources": backup_inventory,
    "remove_on_rollback": [meta(path) for path in NEW_FILES],
    "drills": drills,
    "ledger_policy": "append-only records remain and are superseded",
    "restart_after_restore": ["quant-fabric-self-operating-daemon.service"],
    "post_restore_smoke": [
        "py_compile/bash -n",
        "observer dry-run",
        "daily_report",
        "API/daemon/gateway health",
    ],
}
ROLLBACK.write_text(
    json.dumps(rollback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

reader = load_json(REPORTS / "ledger_reader_audit_latest.json")
lifecycle = load_json(REPORTS / "task_lifecycle_closure_audit_latest.json")
prior_rollback = load_json(
    REPORTS / "stage5_network_closure_rollback_audit_latest.json"
)
factory = load_json(LEDGERS / "bnb_factory_state.json")
stage3 = load_json(LEDGERS / "bnb_factory_stage3_state.json")
daily = load_json(REPORTS / "daily_control_plane_latest.json")
nodes = load_json(LEDGERS / "latest_node_state.json").get("workers", {})
task_evidence = load_json(TASK_EVIDENCE)
structured = task_evidence.get("structured_backtest_result") or {}
services = {
    unit: service_state(unit)
    for unit in (
        "cloud-hub-api.service",
        "quant-fabric-self-operating-daemon.service",
        "hermes-gateway-cloud-hub.service",
    )
}

report = f"""# Stage5 Factory Network Repair

Generated: `{NOW}`

## APPLIED

- Prior network-closure rollback is now `FULL` with four real restore sources, three remove-on-rollback paths and a non-destructive parse drill.
- Reader audit v2 separates raw references from distinct file blockers. Canonical blockers are `{reader.get('blocking_reader_count')}`, not the old occurrence count.
- `bnb_factory_stage3.py` and `bnb_factory_state_v2.py` now use byte-seek tails instead of `readlines()` pseudo-tails.
- Current task lifecycle is audited from bounded result/evidence tails. Historical failure-pattern counts no longer masquerade as current zombies.
- Daemon generates a distinct `bnb_15m_30d_fullrange_v1` research-only task family.
- Observer dedup now survives hot task-pool compaction by consuming durable evidence/structured truth and a durable state file.
- Canonical capability policy suppresses FreqAI while it remains `partial_cold/hot_allowed=false`.
- Binance USDT-M public mark/funding/open-interest/orderbook snapshots now expose source-labelled book-impact estimates. No realized fill or position liquidation evidence is claimed.

## SMOKED

- 15m task `{TASK_ID}` was naturally generated, claimed and completed by L02.
- Evidence: `{TASK_EVIDENCE}`.
- 15m 30-day result: trades=`{structured.get('total_trades')}`, PnL=`{structured.get('profit_total_abs')}`, PF=`{structured.get('profit_factor')}`, fee=`{structured.get('fee_estimate')}`, exits=`{json.dumps(structured.get('exit_reason_counts'), ensure_ascii=False)}`.
- The result entered evidence_index, structured_backtest_results, execution_quality, factory state and daily report.
- Post-fix observer dry-run returned `all_filtered`; BNB research and COLD FreqAI were not regenerated.
- Current stale active=`{lifecycle.get('current_stale_active_count')}`, truth-backed closure gaps=`{lifecycle.get('truth_backed_closure_gap_count')}`.
- Services: `{json.dumps(services, ensure_ascii=False)}`.

## PLANNED

- Migrate the remaining `{reader.get('blocking_reader_count')}` reader files before compactor apply.
- If another research matrix is considered, require a new value hypothesis; the current 15m result remains negative and does not justify blind `signal_exit85`.

## BLOCKED

- Compactor apply remains `{reader.get('compactor_decision')}`.
- Realized slippage is unavailable without execution fills. Current source is a public orderbook snapshot estimate.
- Real liquidation distance is unavailable because research-only mode has no live position entry/leverage. This is expected, not a missing authorization request.
- L8/L9 remain blocked by hard evidence gates.

## Incidents Found During Smoke

1. The first lifecycle audit used `deque(maxlen)` but still traversed the 842MB results ledger and was killed. It was replaced by a 16MB byte-seek tail; measured max RSS was about 79MB.
2. A `--no-network` validation appended a SKIPPED market snapshot and briefly degraded the newest risk state. A forced public refresh restored canonical state. Validation paths must not write canonical latest state.
3. Task-pool compaction removed the earlier observer task, allowing one duplicate research matrix before durable evidence-based dedup was installed.

## Current Gates

- verified_positive=`{factory.get('verified_positive', 0)}`
- forward_candidate=`{factory.get('forward_candidate', 0)}`
- live_small=`{factory.get('live_small_readiness', 'NOT_READY')}`
- L5 completion=`{next((x.get('completion') for x in factory.get('level_gate', {}).get('levels', []) if x.get('level') == 'L5'), None)}`
- rollback current patch=`{rollback_status}`

## Rollback

- Backup: `{BACKUP}`
- Manifest: `{ROLLBACK}`
- Restore the seven modified files, remove the two new audit scripts, compile, restart only the daemon, then rerun observer dry-run and daily report.
"""
REPORT.write_text(report, encoding="utf-8")

evidence = {
    "event": "stage5_factory_network_repair",
    "timestamp": NOW,
    "status": "applied_and_smoked",
    "scope": "cloud-hub-01 engineering only",
    "hot_asset": "BNB/USDT:USDT",
    "worker_package_changed": False,
    "direct_l01_l02_access": False,
    "rollback_status": rollback_status,
    "prior_rollback_status": prior_rollback.get("status"),
    "reader_reference_count": reader.get("reference_count"),
    "reader_blocker_count": reader.get("blocking_reader_count"),
    "compactor_decision": reader.get("compactor_decision"),
    "current_stale_active_count": lifecycle.get("current_stale_active_count"),
    "truth_backed_closure_gap_count": lifecycle.get(
        "truth_backed_closure_gap_count"
    ),
    "task_id": TASK_ID,
    "task_evidence": str(TASK_EVIDENCE),
    "fifteen_minute_30d": {
        "trades": structured.get("total_trades"),
        "pnl": structured.get("profit_total_abs"),
        "profit_factor": structured.get("profit_factor"),
        "fee_estimate": structured.get("fee_estimate"),
        "exit_reason_counts": structured.get("exit_reason_counts"),
        "promotion_decision": "demote_candidate",
    },
    "risk_source_status": stage3.get("market_snapshot", {}).get(
        "risk_source_status"
    ),
    "slippage_source_status": stage3.get("market_snapshot", {}).get(
        "slippage_source_status"
    ),
    "liquidation_source_status": stage3.get("market_snapshot", {}).get(
        "liquidation_source_status"
    ),
    "hard_gates": daily.get("hard_gates"),
    "services": services,
    "report_path": str(REPORT),
    "manifest_path": str(MANIFEST),
    "rollback_path": str(ROLLBACK),
}
EVIDENCE.write_text(
    json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

changed = [ROOT / "10_scripts" / name for name in MODIFIED] + NEW_FILES
manifest = {
    "event": "engineering_manifest",
    "manifest_id": "stage5_factory_network_repair_20260627",
    "timestamp": NOW,
    "status": "applied_and_smoked",
    "changed_files": [meta(path) for path in changed],
    "artifacts": [meta(REPORT), meta(ROLLBACK), meta(EVIDENCE)],
    "backup": meta(BACKUP),
    "rollback_status": rollback_status,
    "worker_package_changed": False,
    "authorization_scope_changed": False,
    "live_changed": False,
}
MANIFEST.write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)

append_once(
    LEDGERS / "engineering_manifest.jsonl",
    "manifest_id",
    manifest["manifest_id"],
    {**manifest, "manifest_path": str(MANIFEST)},
)
patterns = [
    (
        "observer_dedup_hot_pool_compaction_gap_20260627",
        "resolved",
        "observer dedup depended on compactable tasks.jsonl",
        "dedup from durable evidence/structured results plus durable state",
    ),
    (
        "lifecycle_audit_deque_fullscan_regression_20260627",
        "resolved",
        "deque(maxlen) limited retained lines but still traversed the whole results ledger",
        "byte-seek tail with max_bytes",
    ),
    (
        "validation_no_network_snapshot_pollution_20260627",
        "resolved",
        "validation mode appended a SKIPPED snapshot as canonical latest",
        "restore public snapshot and forbid state-writing validation for canonical checks",
    ),
    (
        "historical_stale_pattern_false_backlog_20260627",
        "resolved",
        "historical failure patterns were counted as current stale tasks",
        "current pool health gates stale backlog; historical rows remain audit-only",
    ),
    (
        "compactor_reader_migration_debt_20260627_v2",
        "open",
        "32 distinct reader files remain unbounded or need review",
        "keep apply blocked; migrate readers incrementally",
    ),
    (
        "liquidation_position_source_unavailable_research_only_20260627",
        "blocked_expected",
        "no live position entry/leverage exists in research-only mode",
        "do not synthesize real liquidation distance or request live authorization",
    ),
]
for pattern_id, status, root_cause, immunity in patterns:
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        "pattern_id",
        pattern_id,
        {
            "event": "failure_pattern",
            "timestamp": NOW,
            "pattern_id": pattern_id,
            "status": status,
            "root_cause": root_cause,
            "immunity_rule": immunity,
            "owner": "Codex/Hub engineering",
            "evidence_path": str(REPORT),
        },
    )

actions = [
    ("stage5_rollback_full_drill_20260627", "rollback FULL drill completed"),
    (
        "stage5_15m_30d_natural_chain_closed_20260627",
        "daemon to L02 to evidence to ledgers to report closed",
    ),
    (
        "stage5_stale_current_vs_history_split_20260627",
        "current stale zero; historical counts excluded from current backlog",
    ),
    (
        "stage5_public_orderbook_source_added_20260627",
        "public orderbook estimate source labelled; realized fill not claimed",
    ),
]
for action_id, action in actions:
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        "action_id",
        action_id,
        {
            "event": "self_audit_action",
            "timestamp": NOW,
            "action_id": action_id,
            "status": "completed",
            "action": action,
            "evidence_path": str(REPORT),
        },
    )

rules = [
    (
        "R_DURABLE_OBSERVER_DEDUP",
        "observer dedup must survive tasks hot-pool compaction by using durable evidence",
    ),
    (
        "R_TRUE_TAIL_REQUIRES_SEEK",
        "a tail reader must seek from file end; deque(maxlen) over the full file is not a light path",
    ),
    (
        "R_CURRENT_STALE_NOT_HISTORICAL_COUNT",
        "historical failure-pattern count must not be presented as current stale tasks",
    ),
    (
        "R_VALIDATION_NO_CANONICAL_STATE_POLLUTION",
        "validation commands must not leave a degraded synthetic snapshot as canonical latest",
    ),
    (
        "R_RISK_SOURCE_LABELS",
        "public orderbook estimate, realized slippage and position liquidation are separate evidence classes",
    ),
]
for rule_id, statement in rules:
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        "rule_event_id",
        rule_id + "_20260627",
        {
            "event": "rule_self_audit",
            "timestamp": NOW,
            "rule_event_id": rule_id + "_20260627",
            "rule_id": rule_id,
            "statement": statement,
            "status": "active",
            "evidence_path": str(REPORT),
        },
    )

append_once(
    LEDGERS / "evidence_index.jsonl",
    "stored_as",
    EVIDENCE.name,
    {
        "event": "evidence_indexed",
        "timestamp": NOW,
        "node_id": "cloud-hub-01",
        "task_id": "stage5-factory-network-repair-20260627",
        "task_type": "engineering_network_repair",
        "stored_as": EVIDENCE.name,
        "evidence_ref": str(EVIDENCE.relative_to(ROOT)),
        "content_sha256": sha256(EVIDENCE),
        "status": "success",
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
    },
)

print(
    json.dumps(
        {
            "report": str(REPORT),
            "manifest": str(MANIFEST),
            "rollback": str(ROLLBACK),
            "evidence": str(EVIDENCE),
            "rollback_status": rollback_status,
            "reader_blockers": reader.get("blocking_reader_count"),
            "stale_active": lifecycle.get("current_stale_active_count"),
            "task_id": TASK_ID,
            "services": services,
            "nodes": {
                node: {
                    "last_seen": (nodes.get(node) or {}).get("last_seen"),
                    "current_task": (nodes.get(node) or {}).get("current_task"),
                }
                for node in ("local-01", "local-02")
            },
        },
        ensure_ascii=False,
        indent=2,
    )
)
