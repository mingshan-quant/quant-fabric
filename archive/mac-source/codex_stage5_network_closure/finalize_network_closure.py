#!/usr/bin/env python3
"""Write the Stage5 BNB/L02 network-closure audit artifacts and ledger entries."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
EVIDENCE_INBOX = ROOT / "03_evidence/inbox"
BACKUP = ROOT / "08_backups/stage5_network_closure_20260627T143417CST"
ROLLBACK_ALIAS = ROOT / "08_backups/stage5_hub_purification_20260626"
TASK_ID = "observer-organ-bnb_signal_exit_rese-bnb_usdt_usd-20260627-063804"
TASK_EVIDENCE = (
    EVIDENCE_INBOX
    / "2026-06-27T06-38-53_local-02_776eef55cdd1_freqtrade_parameter_matrix_local-02_20260627T063851Z.json"
)
REPORT = REPORTS / "STAGE5-BNB-L02-NETWORK-CLOSURE-20260627.md"
MANIFEST = REPORTS / "STAGE5-BNB-L02-NETWORK-CLOSURE-MANIFEST-20260627.json"
EVIDENCE = (
    EVIDENCE_INBOX
    / "2026-06-27T06-55-00_cloud-hub-01_stage5_bnb_l02_network_closure_repair.json"
)
NOW = datetime.now(timezone.utc).isoformat()

CHANGED = [
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts/bnb_capability_network_audit.py",
    ROOT / "10_scripts/ledger_reader_audit.py",
    ROOT / "10_scripts/daily_report.sh",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "09_configs/schemas/bnb_research_matrix_task_v1.schema.json",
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


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_meta(path: Path):
    return {
        "path": str(path),
        "exists": path.exists(),
        "size_bytes": path.stat().st_size if path.exists() else None,
        "sha256": sha256(path) if path.is_file() else None,
    }


def append_once(path: Path, identity_key: str, identity_value: str, row: dict):
    for current in iter_jsonl(path):
        if str(current.get(identity_key)) == identity_value:
            return False
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return True


def service_state(unit: str):
    result = subprocess.run(
        ["systemctl", "is-active", unit],
        text=True,
        capture_output=True,
        check=False,
        timeout=5,
    )
    return result.stdout.strip() or "unknown"


def corrected_matrix_rows():
    rows = []
    for row in iter_jsonl(LEDGERS / "structured_backtest_results.jsonl"):
        if row.get("source_task_id") != TASK_ID:
            continue
        if row.get("correction_reason") != "safe_number_numeric_parse_repair_v1":
            continue
        rows.append(row)
    return rows


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    EVIDENCE_INBOX.mkdir(parents=True, exist_ok=True)
    task_evidence = load_json(TASK_EVIDENCE)
    raw_matrix = task_evidence.get("matrix_results") or []
    corrected = corrected_matrix_rows()
    matrix = corrected
    best = max(matrix, key=lambda row: float(row.get("net_pnl") or -1e99))
    capability = load_json(REPORTS / "bnb_l02_capability_network_latest.json")
    reader = load_json(REPORTS / "ledger_reader_audit_latest.json")
    factory = load_json(LEDGERS / "bnb_factory_state.json")
    nodes = load_json(LEDGERS / "latest_node_state.json").get("workers", {})
    services = {
        unit: service_state(unit)
        for unit in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
        )
    }
    observer_smoke = (
        REPORTS
        / "STAGE5-BNB-L02-NETWORK-CLOSURE-OBSERVER-DEDUP-SMOKE-20260627.log"
    )
    daily = REPORTS / "daily_report_20260627.md"

    report = f"""# STAGE5 BNB/L02 Network Closure Engineering Report

Generated: `{NOW}`

## Scope And Boundary

- HOT remains `BNB/USDT:USDT futures`.
- Hub engineering only. No direct L01/L02 access, no worker package upgrade, no live/deploy authorization change.
- Current hard gates remain `verified_positive=0`, `forward_candidate=0`, `live_small=NOT_READY`.

## APPLIED

1. Observer gained an evidence/resource/value-gated `bnb_signal_exit_research_matrix` candidate using the worker's real `parameter_sets` contract.
2. Observer daily dedup now includes terminal observer tasks, preventing completed research from being regenerated.
3. Generic parameter sweep is suppressed while the BNB duplicate cooldown is active.
4. Parameter-matrix evidence now enters both `execution_quality_ledger.jsonl` and `structured_backtest_results.jsonl`.
5. Capability and ledger-reader audits are reproducible scripts, not one-off report text.
6. Daily control/report now exposes L02 capability utilization, compactor blockers and the latest 30-day research matrix.
7. The declared Stage5 rollback path mismatch is repaired by a compatibility symlink to the real timestamped backup.

## SMOKED

- Observer naturally generated `{TASK_ID}` for `local-02`.
- L02 independently claimed and completed the task. Evidence: `{TASK_EVIDENCE}`.
- Matrix variants: `{len(raw_matrix)}`. Best by net PnL: `{best.get('parameter_set_id')}`; PnL `{best.get('net_pnl')}`; PF `{best.get('profit_factor')}`.
- Corrected structured rows: `{len(corrected)}`. All remain negative; no near-positive or verified-positive promotion.
- A second observer dry-run returned `all_filtered` with `bnb_signal_exit_research_matrix: already_bridged`.
- Service state: `{json.dumps(services, ensure_ascii=False)}`.
- L01 heartbeat/current task: `{nodes.get('local-01', {}).get('last_seen')}` / `{nodes.get('local-01', {}).get('current_task')!r}`.
- L02 heartbeat/current task: `{nodes.get('local-02', {}).get('last_seen')}` / `{nodes.get('local-02', {}).get('current_task')!r}`.

## Quantified Evidence

| Variant | Trades | PnL USDT | PF | Winrate | Signal exits |
|---|---:|---:|---:|---:|---:|
"""
    for row in matrix:
        exits = row.get("exit_reason_counts") or {}
        report += (
            f"| {row.get('parameter_set_id')} | {row.get('total_trades')} | "
            f"{row.get('net_pnl')} | {row.get('profit_factor')} | "
            f"{row.get('winrate_pct')} | {exits.get('signal_exit', 0)} |\n"
        )
    report += f"""

The least-negative variant is still negative. This thickens evidence and narrows the next research axis; it does not raise the live gate.

## Capability Network

- Effective utilization: `{capability.get('effective_utilization_score')}%` across `{capability.get('ability_count')}` mapped abilities.
- Status distribution: `{json.dumps(capability.get('status_counts'), ensure_ascii=False)}`.
- Used/closed in the current chain: structured backtest, parameter matrix, exit-reason, signal-exit cluster, ROI/stoploss comparison, fee drag, duration, 5m/15m comparison and incremental data.
- Partially thickened: trade-frequency is now a structured field; slippage is only a declared stress assumption, not exchange execution evidence.
- Still gated or unavailable: Hyperopt handler is placeholder; walk-forward/OOS require a forward candidate; FreqAI remains COLD; liquidation requires position-level entry/mark/leverage evidence; 15m 30-day full-range is still planned.

## Reader And Compactor Gate

- Static review candidates: `{reader.get('blocking_reader_count')}`.
- Decision: `{reader.get('compactor_decision')}`.
- `results.jsonl`/`evidence_index.jsonl` compactor apply remains blocked until true readers are migrated or proven tail-only. No destructive compaction was performed.

## Regression Found And Repaired

The first absorber deployment accidentally displaced the body of `safe_number`, causing four newly absorbed rows to contain null numeric fields. The smoke caught it. The function was repaired and append-only corrective rows were written with `correction_reason=safe_number_numeric_parse_repair_v1` and `supersedes_matrix_absorption_key`. Original bad rows remain audit-visible and are not authoritative.

The first closure artifact also read worker metrics from the evidence top level instead of its nested `structured_backtest_result`. This repaired artifact uses the canonical corrected structured rows and supersedes the earlier closure evidence.

## PLANNED

- BNB 15m 30-day full-range research-only comparison.
- Migrate confirmed full-scan readers before compactor apply.
- Add real slippage/funding/liquidation sources only when evidence exists.
- Implement a real Hyperopt handler only after its schema, output parser and resource guard are designed.

## BLOCKED

- Hyperopt: worker path is a placeholder, so it is not admitted to HOT.
- Walk-forward/OOS: blocked by `forward_candidate=0`.
- L8/L9: blocked by hard evidence gates.
- Compactor apply: blocked by reader/rollback audit.
- True slippage/liquidation: source unavailable; estimates are explicitly labeled.

## Rollback

- Pre-change backup: `{BACKUP}`.
- Previous declared Stage5 alias: `{ROLLBACK_ALIAS}`.
- Restore the four modified scripts from the backup, remove the three new scripts/schema, rerun `py_compile`, then rerun observer dry-run and daily report. Append-only ledger records are retained as audit history and superseded rather than deleted.

## Files

- Manifest: `{MANIFEST}`
- Closure evidence: `{EVIDENCE}`
- Observer dedup smoke: `{observer_smoke}`
- Daily report: `{daily}`
"""
    REPORT.write_text(report, encoding="utf-8")

    closure_evidence = {
        "event": "stage5_bnb_l02_network_closure",
        "timestamp": NOW,
        "status": "success_with_negative_research_result",
        "scope": "cloud-hub-01 engineering only",
        "hot_asset": "BNB/USDT:USDT",
        "market_type": "futures",
        "task_id": TASK_ID,
        "node_id": "local-02",
        "task_type": "freqtrade_parameter_matrix",
        "research_only": True,
        "live_forbidden": True,
        "deploy_forbidden": True,
        "worker_package_changed": False,
        "matrix_variant_count": len(raw_matrix),
        "best_variant": best.get("parameter_set_id"),
        "best_net_pnl": best.get("net_pnl"),
        "best_profit_factor": best.get("profit_factor"),
        "near_positive": False,
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "corrected_structured_rows": len(corrected),
        "capability_utilization_score": capability.get(
            "effective_utilization_score"
        ),
        "observer_terminal_dedup_smoke": "pass",
        "services": services,
        "report_path": str(REPORT),
        "rollback_path": str(BACKUP),
        "supersedes_evidence_ref": "03_evidence/inbox/2026-06-27T06-50-00_cloud-hub-01_stage5_bnb_l02_network_closure.json",
        "correction_reason": "nested_structured_backtest_result_metric_path_repair",
    }
    EVIDENCE.write_text(
        json.dumps(closure_evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    manifest = {
        "event": "engineering_manifest",
        "manifest_id": "stage5_bnb_l02_network_closure_20260627_repair1",
        "timestamp": NOW,
        "status": "applied_and_smoked",
        "scope": "cloud-hub-01",
        "changed_files": [file_meta(path) for path in CHANGED],
        "artifacts": [
            file_meta(REPORT),
            file_meta(EVIDENCE),
            file_meta(observer_smoke),
            file_meta(daily),
            file_meta(TASK_EVIDENCE),
        ],
        "backup": file_meta(BACKUP),
        "rollback_alias": {
            "path": str(ROLLBACK_ALIAS),
            "exists": ROLLBACK_ALIAS.exists(),
            "resolves_to": str(ROLLBACK_ALIAS.resolve())
            if ROLLBACK_ALIAS.exists()
            else None,
        },
        "worker_package_changed": False,
        "direct_l01_l02_access": False,
        "supersedes_manifest_id": "stage5_bnb_l02_network_closure_20260627",
        "correction_reason": "nested_structured_backtest_result_metric_path_repair",
        "hard_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small": factory.get("live_small_readiness", "NOT_READY"),
        },
        "rollback": {
            "restore_modified_scripts_from": str(BACKUP),
            "remove_new_files": [
                str(ROOT / "10_scripts/bnb_capability_network_audit.py"),
                str(ROOT / "10_scripts/ledger_reader_audit.py"),
                str(
                    ROOT
                    / "09_configs/schemas/bnb_research_matrix_task_v1.schema.json"
                ),
            ],
            "ledger_policy": "append_only_keep_and_supersede",
        },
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
    for pattern in (
        {
            "pattern_id": "observer_terminal_task_dedup_gap_20260627",
            "status": "resolved",
            "root_cause": "observer dedup only considered active tasks",
            "immune_action": "include terminal observer tasks in daily dedup",
        },
        {
            "pattern_id": "observer_parameter_grid_handler_contract_mismatch_20260627",
            "status": "resolved",
            "root_cause": "observer sent parameter_grid while worker consumes parameter_sets",
            "immune_action": "schema-backed parameter_sets payload",
        },
        {
            "pattern_id": "parameter_matrix_structured_ledger_gap_20260627",
            "status": "resolved",
            "root_cause": "matrix absorber wrote EQ but not structured results",
            "immune_action": "dual append-only EQ and structured absorption",
        },
        {
            "pattern_id": "absorber_safe_number_patch_regression_20260627",
            "status": "resolved_append_only_correction",
            "root_cause": "safe_number body displaced during patch",
            "immune_action": "smoke numeric fields and append superseding correction rows",
        },
        {
            "pattern_id": "closure_artifact_nested_metric_path_gap_20260627",
            "status": "resolved_append_only_correction",
            "root_cause": "closure finalizer read nested worker metrics from top level",
            "immune_action": "use canonical corrected structured rows and supersede the first artifact",
        },
        {
            "pattern_id": "compactor_reader_migration_debt_20260627",
            "status": "open",
            "root_cause": "static audit still finds readers requiring migration/review",
            "immune_action": "keep compactor apply blocked",
        },
    ):
        append_once(
            LEDGERS / "failure_patterns.jsonl",
            "pattern_id",
            pattern["pattern_id"],
            {
                "event": "failure_pattern",
                "timestamp": NOW,
                "owner": "Codex/Hub engineering",
                "hot_asset": "BNB/USDT:USDT",
                "evidence_path": str(REPORT),
                **pattern,
            },
        )

    for action in (
        {
            "action_id": "stage5_bnb_research_matrix_network_closed_20260627",
            "action": "observer_to_l02_to_evidence_to_structured_eq_report_closed",
            "status": "completed",
        },
        {
            "action_id": "stage5_observer_terminal_dedup_smoked_20260627",
            "action": "terminal-aware daily dedup returned already_bridged",
            "status": "completed",
        },
        {
            "action_id": "stage5_compactor_apply_guard_held_20260627",
            "action": "destructive compaction withheld pending reader migration",
            "status": "guarded",
        },
        {
            "action_id": "stage5_closure_artifact_nested_metric_repair_20260627",
            "action": "supersede closure artifact that read nested worker metrics from top level",
            "status": "completed",
        },
    ):
        append_once(
            LEDGERS / "self_audit_actions.jsonl",
            "action_id",
            action["action_id"],
            {
                "event": "self_audit_action",
                "timestamp": NOW,
                "owner": "Codex/Hub engineering",
                "evidence_path": str(REPORT),
                **action,
            },
        )

    rules = (
        (
            "R_STAGE5_OBSERVER_TERMINAL_DEDUP",
            "observer terminal tasks participate in same-day dedup",
        ),
        (
            "R_STAGE5_HANDLER_PAYLOAD_CONTRACT",
            "task payload uses the handler-consumed parameter_sets field",
        ),
        (
            "R_STAGE5_MATRIX_DUAL_LEDGER",
            "matrix evidence must enter structured results and execution quality",
        ),
        (
            "R_STAGE5_HOT_AI_VALUE_GATE",
            "HOT AI/research work requires evidence, value and resource gates",
        ),
    )
    for rule_id, statement in rules:
        append_once(
            LEDGERS / "rule_self_audit.jsonl",
            "rule_event_id",
            f"{rule_id}_20260627",
            {
                "event": "rule_self_audit",
                "rule_event_id": f"{rule_id}_20260627",
                "rule_id": rule_id,
                "timestamp": NOW,
                "status": "active",
                "statement": statement,
                "evidence_path": str(REPORT),
            },
        )

    append_once(
        LEDGERS / "codex_followup_backlog.jsonl",
        "candidate_id",
        "codex_results_reader_incremental_migration_20260627",
        {
            "event": "codex_followup",
            "candidate_id": "codex_results_reader_incremental_migration_20260627",
            "timestamp": NOW,
            "priority": "P1",
            "status": "open",
            "scope": "cloud-hub-01",
            "summary": "classify and migrate true full-scan results/evidence readers before compactor apply",
            "evidence_path": str(REPORTS / "ledger_reader_audit_latest.json"),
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
            "task_id": "stage5-bnb-l02-network-closure-20260627",
            "task_type": "engineering_network_closure",
            "stored_as": EVIDENCE.name,
            "evidence_ref": str(EVIDENCE.relative_to(ROOT)),
            "content_sha256": sha256(EVIDENCE),
            "status": "success_with_negative_research_result",
            "report_path": str(REPORT),
            "manifest_path": str(MANIFEST),
            "supersedes_evidence_ref": "03_evidence/inbox/2026-06-27T06-50-00_cloud-hub-01_stage5_bnb_l02_network_closure.json",
            "correction_reason": "nested_structured_backtest_result_metric_path_repair",
        },
    )
    print(
        json.dumps(
            {
                "report": str(REPORT),
                "manifest": str(MANIFEST),
                "evidence": str(EVIDENCE),
                "best_variant": best.get("parameter_set_id"),
                "best_net_pnl": best.get("net_pnl"),
                "corrected_structured_rows": len(corrected),
                "services": services,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
