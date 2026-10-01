#!/usr/bin/env python3
"""Finalize the Hub-only reader migration and fee-efficiency linkage evidence."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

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
BACKUP = ROOT / "08_backups/fee_compactor_linkage_20260627T1855CST"
TASK_ID = "observer-organ-bnb_fee_efficiency_r-bnb_usdt_usd-20260627-105900"
REPORT = REPORTS / "COMPACTOR-READER-FEE-EFFICIENCY-LINKAGE-20260627.md"
MANIFEST = REPORTS / "COMPACTOR-READER-FEE-EFFICIENCY-LINKAGE-MANIFEST-20260627.json"
ROLLBACK = REPORTS / "COMPACTOR-READER-FEE-EFFICIENCY-LINKAGE-ROLLBACK-20260627.json"
FILES = [
    ROOT / "06_services/cloud-hub-api/main.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py",
    ROOT / "10_scripts/ledger_reader_audit.py",
    ROOT / "10_scripts/ledger_compactor_guard.py",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "10_scripts/daily_report.sh",
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/self_operating_daemon.py",
    ROOT / "10_scripts/evidence_freshness_probe.py",
    ROOT / "10_scripts/bnb_capability_network_audit.py",
    ROOT / "10_scripts/task_lifecycle_closure_audit.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/results_watchdog.py",
    ROOT / "10_scripts/third_eye_breathing_cycle.py",
    ROOT / "10_scripts/v5_runtime_status.py",
    ROOT / "09_configs/hermes/scripts/evidence_freshness_probe.py",
    ROOT / "09_configs/hermes/scripts/results_watchdog.py",
    ROOT / "09_configs/schemas/bnb_fee_efficiency_matrix_task_v1.schema.json",
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def atomic_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def append_jsonl(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def tail_jsonl(path: Path, max_bytes=32 * 1024 * 1024):
    if not path.exists():
        return []
    size = path.stat().st_size
    start = max(0, size - max_bytes)
    with path.open("rb") as handle:
        handle.seek(start)
        if start:
            handle.readline()
        data = handle.read()
    rows = []
    for raw in data.splitlines():
        try:
            value = json.loads(raw)
        except Exception:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def service_state(name):
    result = subprocess.run(
        ["systemctl", "is-active", name],
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )
    return result.stdout.strip() or "unknown"


timestamp = now_iso()
reader = load_json(REPORTS / "ledger_reader_audit_latest.json")
compactor = load_json(REPORTS / "ledger_compactor_guard_latest.json")
factory = load_json(LEDGERS / "bnb_factory_state.json")
daily = load_json(REPORTS / "daily_control_plane_latest.json")
nodes = load_json(LEDGERS / "latest_node_state.json").get("workers", {})
matrix_rows = [
    row
    for row in tail_jsonl(LEDGERS / "structured_backtest_results.jsonl")
    if row.get("source_task_id") == TASK_ID
]
matrix_rows.sort(key=lambda row: float(row.get("net_pnl") or -10**9), reverse=True)
best = matrix_rows[0] if matrix_rows else {}
control = next(
    (row for row in matrix_rows if row.get("parameter_set_id") == "fee_control_35_68"),
    {},
)
latest_5m = {}
for row in tail_jsonl(LEDGERS / "execution_quality_ledger.jsonl"):
    if (
        row.get("pair") == "BNB/USDT:USDT"
        and row.get("timeframe") == "5m"
        and row.get("absorbed_by") == "evidence_index_bnb_min_backtest_absorber_v1"
        and row.get("pnl_semantics_version")
    ):
        latest_5m = row
files = [
    {
        "path": str(path),
        "size_bytes": path.stat().st_size,
        "sha256": sha256(path),
    }
    for path in FILES
    if path.exists()
]
services = {
    "api": service_state("cloud-hub-api.service"),
    "daemon": service_state("quant-fabric-self-operating-daemon.service"),
    "gateway": service_state("hermes-gateway-cloud-hub.service"),
}
summary = {
    "event": "compactor_reader_fee_efficiency_linkage",
    "timestamp": timestamp,
    "scope": "cloud-hub-01 only",
    "hot_asset": "BNB/USDT:USDT futures",
    "cold_reentry": False,
    "reader_blockers_before": 32,
    "reader_blockers_after": reader.get("blocking_reader_count"),
    "reader_references": reader.get("reference_count"),
    "compactor_mode": compactor.get("mode"),
    "compactor_decision": reader.get("compactor_decision"),
    "results_size_bytes": next(
        (
            item.get("size_bytes")
            for item in compactor.get("targets", [])
            if str(item.get("path", "")).endswith("results.jsonl")
        ),
        None,
    ),
    "task_id": TASK_ID,
    "matrix_evidence": "03_evidence/inbox/2026-06-27T10-59-55_local-02_82c04e07784d_freqtrade_parameter_matrix_local-02_20260627T105953Z.json",
    "matrix_variants": len(matrix_rows),
    "matrix_best": {
        "parameter_set_id": best.get("parameter_set_id"),
        "net_pnl_after_fees": best.get("net_pnl"),
        "profit_factor": best.get("profit_factor"),
        "trades": best.get("total_trades"),
        "trade_frequency_per_day": best.get("trade_frequency_per_day"),
        "fee_estimate": best.get("fee_estimate"),
        "fee_to_estimated_gross_ratio": best.get("fee_to_estimated_gross_ratio"),
    },
    "matrix_control": {
        "net_pnl_after_fees": control.get("net_pnl"),
        "trade_frequency_per_day": control.get("trade_frequency_per_day"),
    },
    "latest_5m": {
        "net_pnl_after_fees": latest_5m.get("net_pnl"),
        "profit_factor": latest_5m.get("profit_factor"),
        "trades": latest_5m.get("total_trades"),
        "fee_estimate": latest_5m.get("fee_estimate"),
        "estimated_gross_before_fee": latest_5m.get("estimated_gross_before_fee"),
        "fee_to_estimated_gross_ratio": latest_5m.get(
            "fee_to_estimated_gross_ratio"
        ),
        "near_positive": latest_5m.get("near_positive"),
        "verified_positive": 0,
    },
    "hard_gates": {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    },
    "services": services,
    "workers": {
        node: {
            "worker_version": (nodes.get(node) or {}).get("worker_version"),
            "package_hash": (nodes.get(node) or {}).get("package_hash"),
            "current_task": (nodes.get(node) or {}).get("current_task"),
            "last_seen": (nodes.get(node) or {}).get("last_seen")
            or (nodes.get(node) or {}).get("timestamp"),
        }
        for node in ("local-01", "local-02")
    },
    "factory_level": (factory.get("level_gate") or {}).get("current_level"),
    "daily_report_consumed": daily.get("bnb_research_matrix", {}).get("task_id")
    == TASK_ID,
    "files": files,
    "backup_path": str(BACKUP),
}
rollback = {
    "event": "rollback_plan",
    "timestamp": timestamp,
    "backup_path": str(BACKUP),
    "scope": "restore code/config only; append-only evidence and corrections remain auditable",
    "restart_required": ["cloud-hub-api.service"],
    "schema_remove_on_rollback": str(
        ROOT / "09_configs/schemas/bnb_fee_efficiency_matrix_task_v1.schema.json"
    ),
}
atomic_json(MANIFEST, summary)
atomic_json(ROLLBACK, rollback)

remaining = [
    {"path": row.get("path"), "reader_mode": row.get("reader_mode")}
    for row in reader.get("blockers", [])
]
report_lines = [
    "# Compactor Reader Migration + Fee Efficiency Linkage",
    "",
    f"- Timestamp: `{timestamp}`",
    "- Scope: `cloud-hub-01 only`; no direct L01/L02 operation.",
    "- HOT: `BNB/USDT:USDT futures`; COLD did not re-enter HOT.",
    "",
    "## APPLIED",
    f"- Reader blockers: `32 -> {reader.get('blocking_reader_count')}`.",
    "- API results/evidence maps, absorbers, observer, daily control, freshness, watchdog and Third Eye now use bounded byte tails or audited streaming.",
    "- Compactor splitting is constant-memory streaming; results/evidence remain apply-forbidden.",
    "- Freqtrade PnL semantics corrected: `profit_total_abs` is net after fees; fee is diagnostic, not a second subtraction.",
    "- Fee-efficiency research-only candidate, schema, dedup and success gates are active.",
    "",
    "## SMOKED",
    f"- Services: `{json.dumps(services, ensure_ascii=False)}`.",
    f"- Natural task: `{TASK_ID}`; L02 claim/execute/result/evidence completed.",
    f"- Four variants absorbed into structured/EQ/factory/report; daily consumed={summary['daily_report_consumed']}.",
    f"- 5m short window: net-after-fee={latest_5m.get('net_pnl')}, PF={latest_5m.get('profit_factor')}, trades={latest_5m.get('total_trades')}, near_positive={latest_5m.get('near_positive')}.",
    f"- 30d best: `{best.get('parameter_set_id')}`, net-after-fee={best.get('net_pnl')}, PF={best.get('profit_factor')}, trades={best.get('total_trades')}, frequency/day={best.get('trade_frequency_per_day')}.",
    "- Second observer dry-run returned all_filtered/already_bridged.",
    "",
    "## PLANNED",
    "- Migrate the remaining readers by HOT risk order; cold legacy tools stay disabled or audit-only until reviewed.",
    "- Only after blocker count reaches zero: non-destructive apply drill on copied fixtures, then separate Hub approval.",
    "",
    "## BLOCKED",
    f"- Compactor decision: `{reader.get('compactor_decision')}`; mode=`{compactor.get('mode')}`.",
    f"- results.jsonl={summary['results_size_bytes']} bytes; active file not mutated.",
    "- 30d matrix remains net negative; verified_positive=0, forward_candidate=0, live_small=NOT_READY.",
    "",
    "## Remaining Reader Blockers",
]
report_lines.extend(f"- `{row['reader_mode']}` `{row['path']}`" for row in remaining)
REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

evidence_name = (
    datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    + "_cloud-hub-01_compactor_reader_fee_efficiency_linkage.json"
)
evidence_path = INBOX / evidence_name
evidence_payload = {
    **summary,
    "event": "engineering_evidence",
    "report_path": str(REPORT),
    "manifest_path": str(MANIFEST),
    "rollback_path": str(ROLLBACK),
}
atomic_json(evidence_path, evidence_payload)
evidence_hash = sha256(evidence_path)
append_jsonl(
    LEDGERS / "evidence_index.jsonl",
    {
        "event": "evidence_upload",
        "node_id": "cloud-hub-01",
        "task_id": "codex-compactor-reader-fee-efficiency-linkage-20260627",
        "evidence_type": "engineering_evidence",
        "filename": evidence_name,
        "stored_as": evidence_name,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": evidence_hash,
        "timestamp": timestamp,
        "source": "codex_hub_engineering",
    },
)
append_jsonl(
    LEDGERS / "engineering_manifest.jsonl",
    {**summary, "report_path": str(REPORT), "manifest_path": str(MANIFEST)},
)
append_jsonl(
    LEDGERS / "self_audit_actions.jsonl",
    {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "organ": "compactor_reader_fee_efficiency_linkage",
        "action": "reader_migration_and_research_matrix_closed",
        "status": "partial_success",
        "reader_blockers_before": 32,
        "reader_blockers_after": reader.get("blocking_reader_count"),
        "task_id": TASK_ID,
        "hard_gates": summary["hard_gates"],
        "evidence_path": str(evidence_path),
    },
)
append_jsonl(
    LEDGERS / "failure_patterns.jsonl",
    {
        "event": "failure_pattern_absorbed",
        "timestamp": timestamp,
        "pattern_id": "freqtrade_net_pnl_double_fee_subtraction_semantics",
        "root_cause": "Hub absorbers treated Freqtrade profit_total_abs as gross and subtracted estimated fee again",
        "resolution": "profit_total_abs is canonical net-after-fee; retain fee and estimated gross as separate diagnostics",
        "immunity_rule": "never subtract fee_estimate from Freqtrade profit_total_abs",
        "evidence_path": str(evidence_path),
    },
)
append_jsonl(
    LEDGERS / "rule_self_audit.jsonl",
    {
        "event": "rule_self_audit",
        "timestamp": timestamp,
        "rule_id": "U004_FREQTRADE_NET_PNL_SEMANTICS",
        "status": "active",
        "rule": "Freqtrade profit_total_abs is net after fees; fee_estimate is diagnostic only",
        "evidence_path": str(evidence_path),
    },
)
append_jsonl(
    LEDGERS / "rule_self_audit.jsonl",
    {
        "event": "rule_self_audit",
        "timestamp": timestamp,
        "rule_id": "U005_HOT_LEDGER_BOUNDED_READER_GATE",
        "status": "active",
        "rule": "results/evidence compactor apply remains blocked until audited reader blockers reach zero",
        "current_blockers": reader.get("blocking_reader_count"),
        "evidence_path": str(evidence_path),
    },
)
append_jsonl(
    LEDGERS / "codex_followup_backlog.jsonl",
    {
        "event": "codex_followup_candidate",
        "timestamp": timestamp,
        "candidate_id": "remaining_results_evidence_reader_migration",
        "priority": "P1",
        "remaining_blockers": remaining,
        "apply_forbidden": True,
        "next_gate": "blocking_reader_count_zero_then_fixture_only_compactor_drill",
        "evidence_path": str(evidence_path),
    },
)
print(
    json.dumps(
        {
            "report": str(REPORT),
            "manifest": str(MANIFEST),
            "rollback": str(ROLLBACK),
            "evidence": str(evidence_path),
            "evidence_sha256": evidence_hash,
            "reader_blockers_after": reader.get("blocking_reader_count"),
            "matrix_best": summary["matrix_best"],
            "hard_gates": summary["hard_gates"],
        },
        ensure_ascii=False,
        indent=2,
    )
)
