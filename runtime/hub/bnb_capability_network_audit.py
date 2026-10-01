#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Audit L02 BNB-heavy abilities as capability -> evidence -> ledger chains."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGER = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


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


def tail_jsonl(path: Path, max_bytes=16 * 1024 * 1024):
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            handle.seek(max(0, size - max_bytes))
            if size > max_bytes:
                handle.readline()
            data = handle.read()
        rows = []
        for raw in data.splitlines():
            try:
                row = json.loads(raw)
            except Exception:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows
    except OSError:
        return []


node = (
    load_json(LEDGER / "latest_node_state.json", {}).get("workers", {}).get("local-02", {})
)
supported = set(node.get("supported_task_types") or [])
caps = set(node.get("capabilities") or [])
eq_rows = [
    row
    for row in iter_jsonl(LEDGER / "execution_quality_ledger.jsonl")
    if row.get("pair") == "BNB/USDT:USDT"
]
structured = [
    row
    for row in iter_jsonl(LEDGER / "structured_backtest_results.jsonl")
    if row.get("pair") == "BNB/USDT:USDT"
]
tasks = tail_jsonl(LEDGER / "tasks.jsonl")
evidence = tail_jsonl(LEDGER / "evidence_index.jsonl")
timeframes = sorted(
    {
        str(row.get("timeframe"))
        for row in eq_rows
        if str(row.get("timeframe") or "") in {"5m", "15m", "1h", "4h"}
    }
)
parameter_rows = [
    row
    for row in eq_rows
    if row.get("absorbed_by") == "evidence_index_parameter_matrix_absorber_v1"
]
multitf_rows = [
    row
    for row in eq_rows
    if row.get("absorbed_by") == "evidence_index_bnb_min_backtest_absorber_v1"
]


def count_text(rows, *needles):
    total = 0
    for row in rows:
        blob = json.dumps(row, ensure_ascii=False).lower()
        if all(needle.lower() in blob for needle in needles):
            total += 1
    return total


def capability(name, status, task_type, evidence_count, ledger, blocker="", hot=True):
    return {
        "name": name,
        "status": status,
        "task_type": task_type,
        "worker_supported": task_type in supported if task_type else False,
        "evidence_count": evidence_count,
        "ledger": ledger,
        "blocker": blocker,
        "hot_allowed": hot,
    }


abilities = [
    capability("structured_backtest", "used", "freqtrade_min_backtest", len(structured), "structured_backtest_results.jsonl"),
    capability("parameter_matrix", "used", "freqtrade_parameter_matrix", len(parameter_rows), "execution_quality_ledger.jsonl"),
    capability("timeframe_matrix", "used", "freqtrade_min_backtest", len(timeframes), "execution_quality_ledger.jsonl"),
    capability("exit_reason_analysis", "used", "freqtrade_min_backtest", sum(bool(r.get("exit_reason_counts")) for r in eq_rows), "execution_quality_ledger.jsonl"),
    capability("signal_exit_loss_cluster", "used", "freqtrade_min_backtest", sum(int((r.get("exit_reason_counts") or {}).get("signal_exit") or 0) for r in eq_rows), "execution_quality_ledger.jsonl"),
    capability("roi_stoploss_diagnosis", "used", "freqtrade_parameter_matrix", sum(bool(r.get("parameter_set")) for r in parameter_rows), "execution_quality_ledger.jsonl"),
    capability("fee_drag_analysis", "used", "freqtrade_min_backtest", sum(r.get("fee_to_profit_ratio") is not None for r in eq_rows), "execution_quality_ledger.jsonl"),
    capability("duration_analysis", "used", "freqtrade_min_backtest", sum(r.get("avg_duration") is not None for r in eq_rows), "execution_quality_ledger.jsonl"),
    capability("multi_timeframe_compare", "used", "freqtrade_min_backtest", len(timeframes), "execution_quality_ledger.jsonl"),
    capability("incremental_data_download", "used", "freqtrade_download_sample_data", count_text(evidence, "local-02", "download"), "evidence_index.jsonl"),
    capability("leverage_matrix", "partial", "freqtrade_parameter_matrix", count_text(tasks, "bnb/usdt:usdt", "leverage"), "tasks/results", "effective leverage comparison is not yet proven"),
    capability("slippage_analysis", "partial", "freqtrade_parameter_matrix", sum(r.get("slippage_assumption") is not None for r in parameter_rows), "execution_quality_ledger.jsonl", "stress assumption only; no exchange execution source"),
    capability("funding_cost_analysis", "partial", "", count_text(eq_rows, "funding"), "futures_risk_ledger.jsonl", "public funding snapshot is not allocated per backtest trade"),
    capability("liquidation_risk_analysis", "partial", "", count_text(eq_rows, "liquidation"), "futures_risk_ledger.jsonl", "requires position-level leverage, entry and mark data"),
    capability("freqai", "partial_cold", "freqai_capability_check", count_text(evidence, "freqai"), "l02_capability_ledger.json", "capability proven but old FreqAI path is COLD for current BNB factory", False),
    capability("trade_frequency_analysis", "partial", "freqtrade_parameter_matrix", sum(r.get("trade_frequency_per_day") is not None for r in parameter_rows), "execution_quality_ledger.jsonl", "derived metric exists only for newly absorbed matrix rows"),
    capability("hyperopt", "blocked", "hyperopt", count_text(tasks, "hyperopt"), "none", "worker handler is placeholder", False),
    capability("walk_forward", "blocked_gate", "", count_text(tasks, "walk_forward"), "walk_forward_ledger.jsonl", "verified_positive=0 and forward_candidate=0", False),
    capability("out_of_sample", "blocked_gate", "", count_text(tasks, "out_of_sample"), "none", "must follow a verified-positive walk-forward candidate", False),
    capability("15m_30day_full_range", "planned", "freqtrade_min_backtest", sum((r.get("timeframe") == "15m" and (r.get("timerange_days") or 0) >= 30) for r in eq_rows), "structured_backtest_results.jsonl", "30-day 15m structured result not present"),
]

weights = {"used": 1.0, "partial": 0.5, "partial_cold": 0.25, "planned": 0.25}
effective = sum(weights.get(row["status"], 0.0) for row in abilities)
report = {
    "event": "bnb_capability_network_audit",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "node_id": "local-02",
    "worker_version": node.get("worker_version"),
    "package_hash": node.get("package_hash"),
    "heartbeat_fresh": bool(node.get("last_seen") or node.get("timestamp")),
    "supported_task_types": sorted(supported),
    "capabilities": sorted(caps),
    "ability_count": len(abilities),
    "status_counts": {
        status: sum(1 for row in abilities if row["status"] == status)
        for status in sorted({row["status"] for row in abilities})
    },
    "effective_utilization_score": round(effective / len(abilities) * 100, 1),
    "timeframes_in_eq": timeframes,
    "parameter_matrix_eq_rows": len(parameter_rows),
    "multitf_eq_rows": len(multitf_rows),
    "abilities": abilities,
    "hard_gates": {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small": "NOT_READY",
    },
}
json_path = REPORTS / "bnb_l02_capability_network_latest.json"
json_path.write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
md = [
    "# BNB L02 Capability Network",
    "",
    f"- effective utilization: **{report['effective_utilization_score']}%**",
    f"- worker: `{node.get('worker_version')}` / `{node.get('package_hash')}`",
    f"- timeframes in EQ: `{', '.join(timeframes)}`",
    f"- hard gates: `verified_positive=0 / forward_candidate=0 / live_small=NOT_READY`",
    "",
    "| Ability | Status | Worker task | Evidence | Blocker |",
    "|---|---|---|---:|---|",
]
for row in abilities:
    md.append(
        f"| {row['name']} | {row['status']} | {row['task_type'] or '-'} | "
        f"{row['evidence_count']} | {row['blocker'] or '-'} |"
    )
(REPORTS / "bnb_l02_capability_network_latest.md").write_text(
    "\n".join(md) + "\n", encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False))
