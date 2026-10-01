#!/usr/bin/env python3
"""Absorb BNB historical backfill evidence into Hub coverage state and EQ."""
# LEDGER_READER_MODE: bounded_tail

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence/inbox"
REPORTS = ROOT / "04_reports"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
EQ = LEDGERS / "execution_quality_ledger.jsonl"
COVERAGE_LEDGER = LEDGERS / "data_coverage_ledger.jsonl"
STATE = LEDGERS / "bnb_data_coverage_state.json"
PAIR = "BNB/USDT:USDT"
SOURCE = "data_backfill_absorber_v1"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def recent_jsonl(path, limit_bytes=16 * 1024 * 1024):
    if not path.exists():
        return []
    with path.open("rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - limit_bytes))
        raw = fh.read()
    if size > limit_bytes:
        raw = raw.split(b"\n", 1)[-1]
    rows = []
    for line in raw.splitlines():
        try:
            rows.append(json.loads(line.decode("utf-8")))
        except Exception:
            continue
    return rows


def append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_json_atomic(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(
        json.dumps(row, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    candidates = []
    for row in recent_jsonl(RESULTS):
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        if (
            details.get("backfill_mode") == "historical_prepend"
            and details.get("pair") == PAIR
        ):
            candidates.append(row)
    if not candidates:
        print(json.dumps({"status": "no_backfill_result"}))
        return 0
    result = candidates[-1]
    task_id = str(result.get("task_id") or "")
    evidence_rows = [
        row for row in recent_jsonl(EVIDENCE_INDEX)
        if row.get("task_id") == task_id
        and row.get("evidence_type") == "freqtrade_download_sample_data"
    ]
    evidence = evidence_rows[-1] if evidence_rows else {}
    evidence_path = INBOX / str(evidence.get("stored_as") or "")
    evidence_ok = bool(
        evidence
        and evidence_path.is_file()
        and file_sha(evidence_path) == evidence.get("content_sha256")
    )
    details = result.get("details") or {}
    downloads = details.get("binance_vision_downloads") or {}
    conversions = details.get("freqtrade_data_conversions") or {}
    timeframes = {}
    for timeframe, item in downloads.items():
        total = int(item.get("total_count") or 0)
        available = int(item.get("success_count") or 0)
        missing = [
            record.get("date")
            for record in item.get("records", [])
            if not record.get("ok")
        ]
        timeframes[timeframe] = {
            "requested_start": item.get("start_date"),
            "requested_end": item.get("end_date"),
            "expected_files": total,
            "available_files": available,
            "missing_dates": missing,
            "coverage_pct": round(available / total * 100, 4)
            if total else 0.0,
            "first_candle_time": item.get("first_candle_time"),
            "last_candle_time": item.get("last_candle_time"),
            "source_trust": item.get("source_trust"),
        }
    complete = bool(
        details.get("backfill_complete") is True
        and timeframes
        and all(
            item.get("coverage_pct") == 100.0
            and not item.get("missing_dates")
            for item in timeframes.values()
        )
        and all(
            (conversions.get(timeframe) or {}).get("ok") is True
            for timeframe in timeframes
        )
    )
    coverage_gate = bool(complete and evidence_ok)
    fingerprint = str(details.get("coverage_fingerprint") or "")
    absorption_key = hashlib.sha256(
        f"{task_id}|{evidence.get('content_sha256')}|{fingerprint}".encode()
    ).hexdigest()
    existing = {
        row.get("coverage_absorption_key")
        for row in recent_jsonl(COVERAGE_LEDGER)
    }
    state = {
        "event": "bnb_data_coverage_state",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR,
        "task_id": task_id,
        "result_status": result.get("status"),
        "backfill_mode": details.get("backfill_mode"),
        "historical_ranges": details.get("historical_ranges") or {},
        "timeframes": timeframes,
        "freqtrade_data_conversions": conversions,
        "coverage_fingerprint": fingerprint,
        "backfill_complete": complete,
        "coverage_gate_passed": coverage_gate,
        "evidence_ref": evidence.get("stored_as"),
        "evidence_sha256": evidence.get("content_sha256"),
        "evidence_file_verified": evidence_ok,
        "coverage_absorption_key": absorption_key,
        "post_backfill_action": (
            "rerun_fixed_sample_expansion_once"
            if coverage_gate
            else "retry_only_missing_dates"
        ),
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    }
    if absorption_key not in existing:
        append_jsonl(COVERAGE_LEDGER, state)
        append_jsonl(
            EQ,
            {
                **state,
                "event": "execution_quality",
                "quality_dimension": "data_completeness",
                "absorbed_by": SOURCE,
                "strategy": "DATA_BACKFILL_HISTORICAL",
                "timeframe": "1h+4h",
                "verdict": (
                    "DATA_COVERAGE_GATE_PASSED"
                    if coverage_gate
                    else "DATA_COVERAGE_PARTIAL"
                ),
                "positive": False,
                "near_positive": False,
                "promotion_decision": "not_applicable_data_quality",
            },
        )
        append_jsonl(
            LEDGERS / "self_audit_actions.jsonl",
            {
                "event": "self_audit_action",
                "timestamp": state["timestamp"],
                "source": SOURCE,
                "action": "absorb_historical_backfill",
                "status": (
                    "completed" if coverage_gate else "partial"
                ),
                "task_id": task_id,
                "coverage_fingerprint": fingerprint,
                "evidence_ref": evidence.get("stored_as"),
            },
        )
    write_json_atomic(STATE, state)
    report_path = REPORTS / "bnb_data_backfill_absorber_latest.json"
    write_json_atomic(report_path, state)
    print(
        json.dumps(
            {
                "status": "absorbed",
                "new": absorption_key not in existing,
                "coverage_gate_passed": coverage_gate,
                "state_path": str(STATE),
                "report_path": str(report_path),
                "task_id": task_id,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
