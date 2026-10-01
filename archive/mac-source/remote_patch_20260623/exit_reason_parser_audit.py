#!/usr/bin/env python3
"""Audit BNB futures exit_reason parseability from Hub-available evidence."""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
AUDIT = LEDGERS / "exit_reason_parser_audit.jsonl"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def iter_jsonl(path):
    if not path.exists():
        return
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except Exception:
                continue


def main():
    ts = now_iso()
    rows = []
    for rec in iter_jsonl(LEDGERS / "results.jsonl") or []:
        details = rec.get("details") or {}
        bt = details.get("structured_backtest_result") or {}
        pair = bt.get("pair") or details.get("pair")
        if pair != "BNB/USDT:USDT":
            continue
        if rec.get("task_type") and "backtest" not in str(rec.get("task_type")):
            continue
        counts = bt.get("exit_reason_counts") or {}
        unknown = counts.get("unknown", 0) if isinstance(counts, dict) else 0
        total = sum(v for v in counts.values() if isinstance(v, (int, float))) if isinstance(counts, dict) else 0
        total_trades = bt.get("total_trades")
        if unknown:
            classification_status = "blocked_unknown_heavy"
        elif total:
            classification_status = "classified"
        elif total_trades:
            classification_status = "blocked_missing_exit_reason_counts"
        else:
            classification_status = "no_trade_or_no_exit_records"
        row = {
            "event": "exit_reason_parser_audit",
            "timestamp": ts,
            "task_id": rec.get("task_id"),
            "pair": pair,
            "strategy": bt.get("strategy") or details.get("strategy_class"),
            "timeframe": bt.get("timeframe") or details.get("timeframe"),
            "timerange": bt.get("timerange") or details.get("timerange"),
            "exit_reason_counts": counts,
            "unknown_count": unknown,
            "total_exit_records": total,
            "unknown_ratio": round(unknown / total, 4) if total else None,
            "result_file": bt.get("result_file") or details.get("backtest_result_file"),
            "hub_can_access_export": False,
            "classification_status": classification_status,
            "required_worker_field": "upload parsed trade exit_reason_counts from backtest zip/trades dataframe",
            "live_forbidden": True,
        }
        rows.append(row)
    priority = [
        x for x in rows
        if x.get("classification_status") in {"blocked_unknown_heavy", "blocked_missing_exit_reason_counts"}
    ]
    latest = (priority[-12:] if priority else rows[-12:])
    for row in latest:
        append_jsonl(AUDIT, row)
    gap = [
        x for x in latest
        if x["classification_status"] in {"blocked_unknown_heavy", "blocked_missing_exit_reason_counts"}
    ]
    report = {
        "event": "exit_reason_parser_audit_summary",
        "timestamp": ts,
        "rows_scanned": len(rows),
        "rows_written": len(latest),
        "unknown_heavy_rows": len(gap),
        "audit_ledger": str(AUDIT),
        "status": "blocked_missing_uploaded_trade_export" if gap else "ok",
        "next_codex_candidate": "worker_parser_upload_trade_exit_reason_summary",
        "latest": latest[-5:],
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS / "exit_reason_parser_audit_latest.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    evidence_path = INBOX / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_cloud-hub-01_exit_reason_parser_audit.json")
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {**report, "ledger_event": "exit_reason_parser_audit", "evidence_path": str(evidence_path)})
    if gap:
        append_jsonl(LEDGERS / "failure_patterns.jsonl", {
            "event": "failure_pattern_observed",
            "timestamp": ts,
            "pattern_name": "bnb_exit_reason_unknown_due_missing_uploaded_trade_export",
            "asset": "BNB/USDT:USDT",
            "root_cause": "Hub result contains summary/stdout tail but not parseable trade export rows; worker parser must upload exit_reason summary.",
            "status": "active",
            "codex_candidate": "worker_parser_upload_trade_exit_reason_summary",
        })
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if gap else 0


if __name__ == "__main__":
    raise SystemExit(main())
