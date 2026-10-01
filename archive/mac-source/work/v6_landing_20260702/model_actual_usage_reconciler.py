#!/usr/bin/env python3
"""Reconcile real Hermes session usage into an append-only V6 value trace."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
DB = ROOT / "09_configs" / "hermes" / "state.db"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
TRACE = LEDGERS / "model_value_trace.jsonl"
MONEY_BINDING = LEDGERS / "model_money_binding.json"
PRICING = LEDGERS / "deepseek_pricing_snapshot_v6.json"
REPORT = REPORTS / "model_actual_usage_reconcile_latest.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def existing_session_ids() -> set[str]:
    ids: set[str] = set()
    if not TRACE.exists():
        return ids
    with TRACE.open(encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            session_id = row.get("session_id")
            if session_id:
                ids.add(str(session_id))
    return ids


def pricing_for(model: str, pricing: dict[str, Any]) -> dict[str, float]:
    row = (pricing.get("models") or {}).get(model) or {}
    return {
        "cache_hit": float(row.get("input_cache_hit") or 0),
        "cache_miss": float(row.get("input_cache_miss") or 0),
        "output": float(row.get("output") or 0),
    }


def estimate_cny(row: sqlite3.Row, pricing: dict[str, Any]) -> tuple[float | None, str]:
    rates = pricing_for(str(row["model"] or ""), pricing)
    if not any(rates.values()):
        return None, "UNKNOWN_MODEL_PRICE"
    amount = (
        int(row["input_tokens"] or 0) * rates["cache_miss"]
        + int(row["cache_read_tokens"] or 0) * rates["cache_hit"]
        + int(row["output_tokens"] or 0) * rates["output"]
    ) / 1_000_000
    return round(amount, 8), "OFFICIAL_V4_CNY_TOKEN_SNAPSHOT"


def session_value_status(title: str, source: str) -> tuple[str, str]:
    text = f"{title} {source}".lower()
    if "cold" in text or "archive" in text:
        return "REVIEW_FOR_DOWNGRADE", "COLD work requires a new evidence fingerprint before Pro reuse"
    if any(word in text for word in ("acceptance", "修复", "验收", "诊断", "evolution")):
        return "VALUE_CLAIM_REQUIRES_ARTIFACT_LINK", "title suggests engineering value; artifact link is still required"
    return "AWAITING_VALUE_ATTRIBUTION", "usage is real; value cannot be inferred from token consumption"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    pricing = read_json(PRICING)
    if not pricing:
        raise SystemExit(f"missing pricing snapshot: {PRICING}")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(args.days, 1))).timestamp()
    seen = existing_session_ids()

    uri = f"file:{DB}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT id, source, model, started_at, ended_at, message_count,
               tool_call_count, input_tokens, output_tokens, cache_read_tokens,
               cache_write_tokens, reasoning_tokens, billing_provider,
               billing_mode, estimated_cost_usd, actual_cost_usd, cost_status,
               cost_source, title, api_call_count
          FROM sessions
         WHERE started_at >= ?
         ORDER BY started_at ASC
        """,
        (cutoff,),
    ).fetchall()
    connection.close()

    emitted = []
    TRACE.parent.mkdir(parents=True, exist_ok=True)
    with TRACE.open("a", encoding="utf-8") as handle:
        for row in rows:
            session_id = str(row["id"])
            if session_id in seen:
                continue
            cost_cny, cost_source = estimate_cny(row, pricing)
            status, note = session_value_status(str(row["title"] or ""), str(row["source"] or ""))
            started_at = datetime.fromtimestamp(float(row["started_at"]), timezone.utc).isoformat()
            ended_at = (
                datetime.fromtimestamp(float(row["ended_at"]), timezone.utc).isoformat()
                if row["ended_at"]
                else None
            )
            trace = {
                "event": "model_actual_usage_value_trace",
                "timestamp": now_iso(),
                "session_id": session_id,
                "source": row["source"],
                "model": row["model"],
                "started_at": started_at,
                "ended_at": ended_at,
                "message_count": int(row["message_count"] or 0),
                "tool_call_count": int(row["tool_call_count"] or 0),
                "api_call_count": int(row["api_call_count"] or 0),
                "input_tokens": int(row["input_tokens"] or 0),
                "cache_read_tokens": int(row["cache_read_tokens"] or 0),
                "cache_write_tokens": int(row["cache_write_tokens"] or 0),
                "output_tokens": int(row["output_tokens"] or 0),
                "reasoning_tokens": int(row["reasoning_tokens"] or 0),
                "estimated_cost_cny": cost_cny,
                "cost_source": cost_source,
                "hermes_cost_status": row["cost_status"],
                "hermes_cost_source": row["cost_source"],
                "value_outcome_status": status,
                "value_trace": note,
                "artifact_refs": [],
                "five_dimension_effect": "AWAITING_ATTRIBUTION",
                "title_hash": hashlib.sha256(str(row["title"] or "").encode()).hexdigest(),
                "state_db": str(DB),
            }
            handle.write(json.dumps(trace, ensure_ascii=False, sort_keys=True) + "\n")
            emitted.append(trace)

    recent = []
    if TRACE.exists():
        with TRACE.open(encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                try:
                    recent.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    recent = [row for row in recent if row.get("started_at", "") >= datetime.fromtimestamp(cutoff, timezone.utc).isoformat()]
    actual_cost = round(sum(float(row.get("estimated_cost_cny") or 0) for row in recent), 8)
    summary = {
        "event": "model_actual_usage_reconcile",
        "generated_at": now_iso(),
        "window_days": args.days,
        "sessions_in_state_db": len(rows),
        "new_trace_rows": len(emitted),
        "trace_sessions_in_window": len(recent),
        "estimated_cost_cny": actual_cost,
        "pro_sessions": sum(1 for row in recent if row.get("model") == "deepseek-v4-pro"),
        "flash_sessions": sum(1 for row in recent if row.get("model") == "deepseek-v4-flash"),
        "cache_read_tokens": sum(int(row.get("cache_read_tokens") or 0) for row in recent),
        "noncache_input_tokens": sum(int(row.get("input_tokens") or 0) for row in recent),
        "output_tokens": sum(int(row.get("output_tokens") or 0) for row in recent),
        "value_attributed_sessions": sum(
            1 for row in recent if row.get("value_outcome_status") == "VALUE_CONFIRMED"
        ),
        "value_attribution_pending": sum(
            1 for row in recent if row.get("value_outcome_status") != "VALUE_CONFIRMED"
        ),
        "pricing_snapshot": str(PRICING),
        "trace_path": str(TRACE),
        "state_db_read_mode": "READ_ONLY",
    }
    atomic_write_json(REPORT, summary)

    binding = read_json(MONEY_BINDING)
    binding["schema_version"] = "2.0.0"
    binding["updated_at"] = summary["generated_at"]
    binding["v6_session_cost_value_binding"] = {
        "status": "ACTIVE_ACTUAL_USAGE_AWAITING_VALUE_LINKS",
        "source_db": str(DB),
        "source_db_mode": "READ_ONLY",
        "trace_path": str(TRACE),
        "pricing_snapshot": str(PRICING),
        "window_summary": summary,
        "rule": "routing decision, actual usage, and value outcome are separate facts",
    }
    atomic_write_json(MONEY_BINDING, binding)
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
