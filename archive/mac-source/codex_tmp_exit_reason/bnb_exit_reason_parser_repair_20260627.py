#!/usr/bin/env python3
"""Repair BNB 5m Freqtrade 2026.5.1 exit_reason parsing from Hub evidence.

This script is intentionally Hub-only.  It does not reach into L01/L02.
It reads existing evidence, recovers exit reason stats from the full
Freqtrade stdout table when trade/export fields are missing or malformed,
and writes append-only repair evidence plus audit ledgers.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence" / "inbox"
REPORTS = ROOT / "04_reports"

SOURCE_5M = INBOX / "2026-06-26T18-53-26_local-02_3494492af785_freqtrade_min_backtest_local-02_20260626T185325Z.json"
SOURCE_15M = INBOX / "2026-06-26T18-53-39_local-02_67680f5633b5_freqtrade_min_backtest_local-02_20260626T185338Z.json"
REPAIR_ID = "bnb_5m_exit_reason_parser_repair_20260627"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def append_jsonl_once(path, record, key, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                existing = json.loads(line)
            except Exception:
                continue
            if existing.get(key) == value:
                return False
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return True


def normalize_reason(value):
    raw = str(value or "").strip()
    if not raw or raw.lower() in {"none", "null", "nan", "n/a", "-", "total"}:
        return "unknown"
    normalized = raw.lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "roi": "roi",
        "minimal_roi": "roi",
        "exit_signal": "signal_exit",
        "signal": "signal_exit",
        "sell_signal": "signal_exit",
        "custom_exit": "custom_exit",
        "stop_loss": "stop_loss",
        "stoploss": "stop_loss",
        "trailing_stop_loss": "trailing_stop_loss",
        "force_exit": "force_exit",
        "force_sell": "force_exit",
        "emergency_exit": "emergency_exit",
        "timeout": "timeout",
        "liquidation": "liquidation",
    }
    return aliases.get(normalized, normalized[:120])


def box_cells(line):
    if "│" not in line:
        return []
    return [part.strip() for part in line.split("│")[1:-1]]


def recover_exit_reason_from_stdout(stdout):
    counts = {}
    details = {}
    in_table = False
    header_seen = False
    for line in stdout.splitlines():
        if "EXIT REASON STATS" in line:
            in_table = True
            header_seen = False
            continue
        if not in_table:
            continue
        if "MIXED TAG STATS" in line or "SUMMARY METRICS" in line or "STRATEGY SUMMARY" in line:
            break
        cells = box_cells(line)
        if not cells:
            continue
        if cells[0].lower().replace(" ", "_") == "exit_reason":
            header_seen = True
            continue
        if not header_seen or len(cells) < 2:
            continue
        reason = normalize_reason(cells[0])
        if reason == "unknown":
            continue
        try:
            count = int(float(cells[1].replace(",", "")))
        except Exception:
            continue
        if count <= 0:
            continue
        counts[reason] = counts.get(reason, 0) + count
        details[reason] = {
            "source": "stdout.EXIT_REASON_STATS",
            "raw_reason": cells[0],
            "count": count,
            "avg_profit_pct": cells[2] if len(cells) > 2 else "",
            "profit_abs": cells[3] if len(cells) > 3 else "",
            "avg_duration": cells[5] if len(cells) > 5 else "",
            "win_draw_loss_winrate": cells[6] if len(cells) > 6 else "",
        }
    return counts, details


def classify_15m_gap(evidence):
    stderr = ((evidence.get("backtest_command") or {}).get("stderr") or "")
    data_end_match = re.search(r"BNB/USDT:USDT, futures, 15m, data ends at ([0-9: -]+)", stderr)
    no_history = "No history for BNB/USDT:USDT, futures, 15m" in stderr
    no_data = "No data found" in stderr
    if no_history or no_data:
        return {
            "status": "classified",
            "classification": "bnb_15m_futures_data_coverage_gap",
            "data_end": data_end_match.group(1).strip() if data_end_match else "",
            "requested_timerange": evidence.get("timerange"),
            "next_owner": "Hub dispatches L02 BNB/USDT:USDT futures 15m incremental download via task pool",
            "does_not_block_5m_parser_repair": True,
        }
    return {
        "status": "unclassified",
        "classification": "bnb_15m_failure_needs_separate_diagnosis",
        "does_not_block_5m_parser_repair": True,
    }


def main() -> None:
    source = read_json(SOURCE_5M)
    structured = dict(source.get("structured_backtest_result") or {})
    stdout = (source.get("backtest_command") or {}).get("stdout") or ""
    counts, details = recover_exit_reason_from_stdout(stdout)
    total_trades = int(structured.get("total_trades") or source.get("total_trades") or 0)
    old_counts = structured.get("exit_reason_counts") or {}
    old_unknown = int(old_counts.get("unknown", 0) or 0)

    repair_status = "stdout_tag_stats_recovered" if counts and sum(counts.values()) == total_trades else "blocked_no_recoverable_exit_reason_stats"
    repaired = dict(structured)
    if counts:
        unknown_count = int(counts.get("unknown", 0) or 0)
        unknown_ratio = round(unknown_count / max(total_trades, 1), 6) if total_trades else 0.0
        repaired.update({
            "exit_reason_counts": counts,
            "unknown_count": unknown_count,
            "unknown_ratio": unknown_ratio,
            "exit_reason_unknown_ratio": unknown_ratio,
            "parser_field_source": {reason: "stdout.EXIT_REASON_STATS" for reason in counts},
            "exit_reason_stdout_tag_stats": details,
            "exit_reason_parser_status": repair_status,
            "parser_version": "hub_repair_freqtrade_2026_5_1_stdout_exit_reason_stats_v1",
        })
        if repaired.get("profit_total_abs", 0) <= 0 and counts.get("signal_exit", 0) >= max(1, int(total_trades * 0.5)):
            if repaired.get("fee_estimate", 0) > abs(float(repaired.get("profit_total_abs") or 0)):
                repaired["cost_failure_reason"] = "exit_signal_loss_dominant_plus_fee_drag"
            else:
                repaired["cost_failure_reason"] = "exit_signal_loss_dominant"
    else:
        repaired.update({
            "unknown_count": old_unknown,
            "unknown_ratio": round(old_unknown / max(total_trades, 1), 6) if total_trades else 0.0,
            "exit_reason_parser_status": "export_missing_exit_reason_field",
            "parser_version": "hub_repair_freqtrade_2026_5_1_stdout_exit_reason_stats_v1",
        })

    secondary_15m = classify_15m_gap(read_json(SOURCE_15M)) if SOURCE_15M.exists() else {"status": "missing_15m_evidence"}
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    repair_path = INBOX / f"{ts}_cloud-hub-01_{REPAIR_ID}.json"
    report_path = REPORTS / "STAGE5_EXIT_REASON_PARSER_COMPAT_20260627.md"
    record = {
        "event": "exit_reason_parser_repair",
        "repair_id": REPAIR_ID,
        "created_at": now_iso(),
        "source_evidence": str(SOURCE_5M),
        "source_evidence_sha256": sha256_path(SOURCE_5M),
        "task_id": source.get("task_id"),
        "pair": source.get("pair"),
        "timeframe": source.get("timeframe"),
        "timerange": source.get("timerange"),
        "freqtrade_version": source.get("freqtrade_version") or ((source.get("freqtrade") or {}).get("stdout") or "").splitlines()[-1:],
        "old_exit_reason_counts": old_counts,
        "old_unknown_count": old_unknown,
        "old_unknown_ratio": structured.get("exit_reason_unknown_ratio"),
        "repaired_structured_backtest_result": repaired,
        "repair_status": repair_status,
        "root_cause": "Freqtrade 2026.5.1 export summary/trade fields were not mapped by worker parser; stdout EXIT REASON STATS contained authoritative summary, while old parser accepted malformed/unknown summary producing unknown=52 for total_trades=26.",
        "compat_layer": [
            "old trade fields remain supported",
            "exit_reason_summary/exit_reason_stats/sell_reason_summary supported",
            "malformed all-unknown or over-counted summary rejected",
            "stdout EXIT REASON STATS fallback supported",
        ],
        "secondary_15m": secondary_15m,
        "live_impact": "none; parser/evidence repair only",
    }
    repair_path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

    evidence_index_record = {
        "event": "evidence_index",
        "evidence_type": "exit_reason_parser_repair",
        "repair_id": REPAIR_ID,
        "timestamp": record["created_at"],
        "task_id": source.get("task_id"),
        "node_id": "cloud-hub-01",
        "source_node_id": source.get("node_id"),
        "path": str(repair_path),
        "sha256": sha256_path(repair_path),
        "pair": source.get("pair"),
        "timeframe": source.get("timeframe"),
        "summary": {
            "exit_reason_counts": repaired.get("exit_reason_counts"),
            "unknown_count": repaired.get("unknown_count"),
            "unknown_ratio": repaired.get("unknown_ratio"),
            "cost_failure_reason": repaired.get("cost_failure_reason"),
        },
    }
    append_jsonl_once(LEDGERS / "evidence_index.jsonl", evidence_index_record, "repair_id", REPAIR_ID)
    append_jsonl_once(LEDGERS / "structured_backtest_results.jsonl", {
        "event": "structured_backtest_result_repair",
        "repair_id": REPAIR_ID,
        "timestamp": record["created_at"],
        "source_evidence": str(SOURCE_5M),
        "evidence_path": str(repair_path),
        "structured_backtest_result": repaired,
    }, "repair_id", REPAIR_ID)
    append_jsonl_once(LEDGERS / "self_audit_actions.jsonl", {
        "event": "self_audit_action",
        "action": "exit_reason_parser_compat_repair",
        "repair_id": REPAIR_ID,
        "timestamp": record["created_at"],
        "status": "applied",
        "evidence_path": str(repair_path),
        "exit_reason_counts": repaired.get("exit_reason_counts"),
    }, "repair_id", REPAIR_ID)
    append_jsonl_once(LEDGERS / "failure_patterns.jsonl", {
        "event": "failure_pattern",
        "pattern_id": "freqtrade_2026_5_1_exit_reason_parser_mapping_gap",
        "repair_id": REPAIR_ID,
        "timestamp": record["created_at"],
        "pattern_name": "Freqtrade 2026.5.1 exit_reason export compatibility gap",
        "root_cause": record["root_cause"],
        "immunity_rule": "Reject all-unknown or over-counted exit summary; recover from stdout EXIT REASON STATS; report unknown_count/unknown_ratio/parser_field_source.",
        "evidence_path": str(repair_path),
    }, "repair_id", REPAIR_ID)
    append_jsonl_once(LEDGERS / "engineering_manifest.jsonl", {
        "event": "engineering_manifest",
        "manifest_id": REPAIR_ID,
        "timestamp": record["created_at"],
        "changed_files": [
            "/opt/quant-fabric/10_scripts/bnb_exit_reason_parser_repair_20260627.py",
            "/opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py",
            "/opt/quant-fabric/11_packages/local-worker-client_v1_1/local_worker_client.py",
        ],
        "evidence_path": str(repair_path),
        "report_path": str(report_path),
        "rollback": "/opt/quant-fabric/08_backups/exit_reason_parser_compat_20260627/",
    }, "manifest_id", REPAIR_ID)
    append_jsonl_once(LEDGERS / "codex_followup_backlog.jsonl", {
        "event": "codex_followup",
        "followup_id": "bnb_15m_futures_incremental_download_after_parser_repair",
        "repair_id": REPAIR_ID,
        "timestamp": record["created_at"],
        "priority": "queued",
        "owner": "Hub dispatch to local-02",
        "reason": secondary_15m,
    }, "followup_id", "bnb_15m_futures_incremental_download_after_parser_repair")

    report = f"""# STAGE5 Exit Reason Parser Compat - 2026-06-27

## Source
- 5m evidence: `{SOURCE_5M}`
- 15m evidence: `{SOURCE_15M}`
- Repair evidence: `{repair_path}`

## Root Cause
{record['root_cause']}

## Before
- total_trades: {total_trades}
- exit_reason_counts: `{old_counts}`
- old_unknown_ratio: `{structured.get('exit_reason_unknown_ratio')}`

## After
- repair_status: `{repair_status}`
- exit_reason_counts: `{repaired.get('exit_reason_counts')}`
- unknown_count: `{repaired.get('unknown_count')}`
- unknown_ratio: `{repaired.get('unknown_ratio')}`
- cost_failure_reason: `{repaired.get('cost_failure_reason')}`

## 15m Secondary Finding
`{secondary_15m}`

## Boundary
Hub-only parser/evidence repair. No L01/L02 direct operation. No live/authorization changes.
"""
    report_path.write_text(report, encoding="utf-8")
    print(json.dumps({
        "repair_path": str(repair_path),
        "report_path": str(report_path),
        "exit_reason_counts": repaired.get("exit_reason_counts"),
        "unknown_count": repaired.get("unknown_count"),
        "unknown_ratio": repaired.get("unknown_ratio"),
        "cost_failure_reason": repaired.get("cost_failure_reason"),
        "secondary_15m": secondary_15m,
    }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
