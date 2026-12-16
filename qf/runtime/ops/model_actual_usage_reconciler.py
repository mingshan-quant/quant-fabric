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
PRICING_POINTER = LEDGERS / "deepseek_pricing_current.json"
REPORT = REPORTS / "model_actual_usage_reconcile_latest.json"
STATE = LEDGERS / "model_actual_usage_reconcile_state_v7.json"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
EVIDENCE_INBOX = ROOT / "03_evidence" / "inbox"

DETERMINISTIC_EVIDENCE_TYPES = frozenset({
    "v81_blind_hypothesis_fast_screen",
    "freqtrade_min_backtest",
    "freqtrade_structured_backtest",
    "futures_structured_backtest",
    "research_validation_evidence",
})


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_current_pricing() -> tuple[dict[str, Any], Path, str]:
    pointer = read_json(PRICING_POINTER)
    snapshot_path = Path(str(pointer.get("current_snapshot") or ""))
    if not snapshot_path.is_absolute():
        snapshot_path = LEDGERS / snapshot_path.name
    pricing = read_json(snapshot_path)
    if not pricing.get("models"):
        raise SystemExit(f"missing current DeepSeek pricing snapshot: {snapshot_path}")
    snapshot_hash = str(pointer.get("current_snapshot_sha256") or "")
    return pricing, snapshot_path, snapshot_hash


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


COUNTER_FIELDS = (
    "message_count",
    "tool_call_count",
    "api_call_count",
    "input_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "output_tokens",
    "reasoning_tokens",
)


def counters(row: Any) -> dict[str, int]:
    return {field: int(row[field] or 0) for field in COUNTER_FIELDS}


def pricing_for(model: str, pricing: dict[str, Any], at: datetime | None = None) -> dict[str, float | str]:
    row = (pricing.get("models") or {}).get(model) or {}
    moment = at or datetime.now(timezone.utc)
    hour = moment.hour + (moment.minute / 60.0)
    peak = 1.0 <= hour < 4.0 or 6.0 <= hour < 10.0
    window = "peak" if peak else "off-peak"
    return {
        "cache_hit": float((row.get("input_cache_hit_usd_per_million") or {}).get(window) or 0),
        "cache_miss": float((row.get("input_cache_miss_usd_per_million") or {}).get(window) or 0),
        "output": float((row.get("output_usd_per_million") or {}).get(window) or 0),
        "provider_window": window,
    }


def estimate_usd(row: Any, pricing: dict[str, Any]) -> tuple[float | None, str, str]:
    at = None
    try:
        at = datetime.fromtimestamp(float(row["started_at"]), timezone.utc)
    except Exception:
        pass
    rates = pricing_for(str(row["model"] or ""), pricing, at)
    if not any(float(rates.get(field) or 0) for field in ("cache_hit", "cache_miss", "output")):
        return None, "UNKNOWN_MODEL_PRICE", str(rates.get("provider_window") or "unknown")
    amount = (
        int(row["input_tokens"] or 0) * rates["cache_miss"]
        + int(row["cache_read_tokens"] or 0) * rates["cache_hit"]
        + int(row["output_tokens"] or 0) * rates["output"]
    ) / 1_000_000
    return round(amount, 8), "OFFICIAL_V4_USD_TIME_WINDOW_SNAPSHOT", str(rates["provider_window"])


def estimate_cny(row: Any, pricing: dict[str, Any]) -> tuple[float | None, str, str]:
    usd, source, window = estimate_usd(row, pricing)
    fx = float(((pricing.get("fx_usd_cny") or {}).get("rate_usd_to_cny") or 0))
    if usd is None or fx <= 0:
        return None, "USD_TO_CNY_DERIVATION_UNAVAILABLE", window
    return round(usd * fx, 8), "DERIVED_USD_TIMES_OBSERVED_FX", window


def session_value_status(title: str, source: str) -> tuple[str, str]:
    text = f"{title} {source}".lower()
    if "cold" in text or "archive" in text:
        return "REVIEW_FOR_DOWNGRADE", "COLD work requires a new evidence fingerprint before Pro reuse"
    if any(word in text for word in ("acceptance", "修复", "验收", "诊断", "evolution")):
        return "VALUE_CLAIM_REQUIRES_ARTIFACT_LINK", "title suggests engineering value; artifact link is still required"
    return "AWAITING_VALUE_ATTRIBUTION", "usage is real; value cannot be inferred from token consumption"


def parse_evidence_timestamp(row: dict[str, Any]) -> datetime | None:
    for key in (
        "timestamp", "created_at", "received_at", "observed_at", "generated_at",
    ):
        value = row.get(key)
        if not value:
            continue
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def evidence_path(row: dict[str, Any]) -> Path | None:
    declared = str(row.get("path") or "").strip()
    if declared:
        path = Path(declared)
        if not path.is_absolute():
            path = ROOT / path
        if path.exists():
            return path
    filename = Path(str(row.get("filename") or "")).name
    if not filename or filename != str(row.get("filename") or ""):
        return None
    direct = EVIDENCE_INBOX / filename
    if direct.exists():
        return direct
    # The receiver may prefix a logical index filename with ingest metadata.
    # Only a unique suffix match is safe; ambiguity remains uncounted.
    matches = sorted(EVIDENCE_INBOX.glob(f"*_{filename}"))
    return matches[0] if len(matches) == 1 else None


def payload_usage_total(payload: dict[str, Any]) -> int:
    candidates: list[Any] = [
        payload.get("usage"),
        payload.get("model_usage"),
        payload.get("usage_summary"),
    ]
    result = payload.get("result")
    if isinstance(result, dict):
        candidates.extend((result.get("usage"), result.get("model_usage")))
    for usage in candidates:
        if not isinstance(usage, dict):
            continue
        for key in ("total_tokens", "total_token_count"):
            try:
                total = int(usage.get(key) or 0)
            except (TypeError, ValueError):
                total = 0
            if total > 0:
                return total
        total = sum(
            int(usage.get(key) or 0)
            for key in (
                "prompt_tokens", "input_tokens", "completion_tokens",
                "output_tokens", "reasoning_tokens",
            )
            if str(usage.get(key) or "").lstrip("-").isdigit()
        )
        if total > 0:
            return total
        records = usage.get("records")
        if isinstance(records, list):
            total = sum(
                payload_usage_total({"usage": item})
                for item in records if isinstance(item, dict)
            )
            if total > 0:
                return total
    return 0


def evidence_identity(row: dict[str, Any], actual_sha256: str) -> str:
    return str(row.get("content_sha256") or actual_sha256 or row.get("filename") or "")


def build_iigr_summary(
    *,
    days: int,
    total_cost_usd: float,
    total_cost_cny: float,
) -> dict[str, Any]:
    """Measure evidence throughput from the existing Hub index.

    Costs are intentionally window-level until the current session/evidence
    records expose a trustworthy join key.  This prevents a precise-looking
    per-artifact price from being inferred from unrelated model sessions.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(days, 1))
    index_sha256 = None
    if not EVIDENCE_INDEX.exists():
        return {
            "status": "UNAVAILABLE",
            "reason": "EVIDENCE_INDEX_MISSING",
            "window_days": days,
            "research_artifact_count": 0,
            "independent_evidence_count": 0,
            "cost_per_independent_evidence_usd": None,
            "independent_evidence_per_usd": None,
        }
    try:
        index_bytes = EVIDENCE_INDEX.read_bytes()
        index_sha256 = hashlib.sha256(index_bytes).hexdigest()
        lines = index_bytes.splitlines()
    except OSError as exc:
        return {
            "status": "UNAVAILABLE",
            "reason": f"EVIDENCE_INDEX_READ_ERROR:{type(exc).__name__}",
            "window_days": days,
            "research_artifact_count": 0,
            "independent_evidence_count": 0,
            "cost_per_independent_evidence_usd": None,
            "independent_evidence_per_usd": None,
        }

    seen: set[str] = set()
    research_artifacts: set[str] = set()
    independent_evidence: set[str] = set()
    counts = {
        "index_rows_in_window": 0,
        "invalid_index_rows": 0,
        "missing_evidence_files": 0,
        "unreadable_evidence_files": 0,
        "content_hash_mismatches": 0,
        "duplicate_rows": 0,
        "legacy_rows_without_hash": 0,
    }
    for line in lines:
        try:
            row = json.loads(line)
        except (TypeError, json.JSONDecodeError):
            counts["invalid_index_rows"] += 1
            continue
        if not isinstance(row, dict):
            counts["invalid_index_rows"] += 1
            continue
        timestamp = parse_evidence_timestamp(row)
        if timestamp is None or timestamp < cutoff:
            continue
        counts["index_rows_in_window"] += 1
        path = evidence_path(row)
        if path is None or not path.exists():
            counts["missing_evidence_files"] += 1
            continue
        try:
            raw = path.read_bytes()
            actual_sha256 = hashlib.sha256(raw).hexdigest()
            payload = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            counts["unreadable_evidence_files"] += 1
            continue
        if not isinstance(payload, dict):
            counts["unreadable_evidence_files"] += 1
            continue
        declared_sha256 = str(row.get("content_sha256") or "")
        if declared_sha256 and declared_sha256 != actual_sha256:
            counts["content_hash_mismatches"] += 1
            continue
        if not declared_sha256:
            counts["legacy_rows_without_hash"] += 1
        identity = evidence_identity(row, actual_sha256)
        if identity in seen:
            counts["duplicate_rows"] += 1
            continue
        seen.add(identity)
        evidence_type = str(row.get("evidence_type") or "")
        usage_total = payload_usage_total(payload)
        nonfixture = bool(
            payload.get("non_fixture_guard") is True
            or payload.get("non_fixture") is True
            or str(payload.get("research_mode") or "").lower() == "real_research"
        )
        if evidence_type.startswith("deepseek_harness") and nonfixture and usage_total > 0:
            research_artifacts.add(identity)
        if evidence_type in DETERMINISTIC_EVIDENCE_TYPES:
            independent_evidence.add(identity)

    evidence_count = len(independent_evidence)
    cost_per_evidence = (
        round(total_cost_usd / evidence_count, 8) if evidence_count else None
    )
    evidence_per_usd = (
        round(evidence_count / total_cost_usd, 8)
        if total_cost_usd > 0 else None
    )
    return {
        "status": "MEASURED",
        "window_days": days,
        "source_index": str(EVIDENCE_INDEX),
        "source_index_sha256": index_sha256,
        "research_artifact_count": len(research_artifacts),
        "independent_evidence_count": evidence_count,
        "independent_negative_or_validation_evidence_count": evidence_count,
        "usage_cost_window_usd": total_cost_usd,
        "usage_cost_window_cny_derived": total_cost_cny,
        "cost_per_independent_evidence_usd": cost_per_evidence,
        "independent_evidence_per_usd": evidence_per_usd,
        "cost_attribution": "WINDOW_LEVEL_NO_SESSION_JOIN",
        "denominator_semantics": (
            "unique readable Hub-indexed deterministic evidence content hashes "
            "in the window; DeepSeek hypotheses alone are research artifacts, not "
            "independent economic evidence"
        ),
        "research_artifact_semantics": (
            "unique readable non-fixture DeepSeek evidence with positive observed usage"
        ),
        "counts": counts,
        "verified_positive_unchanged": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    pricing, pricing_snapshot, pricing_snapshot_sha256 = read_current_pricing()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(args.days, 1))).timestamp()
    prior_state = read_json(STATE)
    prior_sessions = prior_state.get("sessions") if isinstance(prior_state.get("sessions"), dict) else {}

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
    next_sessions: dict[str, dict[str, Any]] = {}
    TRACE.parent.mkdir(parents=True, exist_ok=True)
    with TRACE.open("a", encoding="utf-8") as handle:
        for row in rows:
            session_id = str(row["id"])
            current = counters(row)
            previous = prior_sessions.get(session_id) if isinstance(prior_sessions.get(session_id), dict) else {}
            previous_counters = previous.get("counters") if isinstance(previous.get("counters"), dict) else {}
            delta = {
                field: max(0, current[field] - int(previous_counters.get(field) or 0))
                for field in COUNTER_FIELDS
            }
            cost_usd, usd_source, provider_window = estimate_usd(row, pricing)
            cost_cny, cny_source, _ = estimate_cny(row, pricing)
            status, note = session_value_status(str(row["title"] or ""), str(row["source"] or ""))
            started_at = datetime.fromtimestamp(float(row["started_at"]), timezone.utc).isoformat()
            ended_at = (
                datetime.fromtimestamp(float(row["ended_at"]), timezone.utc).isoformat()
                if row["ended_at"]
                else None
            )
            snapshot_hash = hashlib.sha256(
                json.dumps({"session_id": session_id, "model": row["model"], **current}, sort_keys=True).encode()
            ).hexdigest()
            if any(delta.values()) or previous.get("snapshot_hash") != snapshot_hash:
                delta_row = {field: delta[field] for field in COUNTER_FIELDS}
                delta_cost_usd, _, delta_window = estimate_usd({
                    "model": row["model"],
                    "input_tokens": delta["input_tokens"],
                    "cache_read_tokens": delta["cache_read_tokens"],
                    "output_tokens": delta["output_tokens"],
                    "started_at": row["started_at"],
                }, pricing)
                delta_cost_cny, _, _ = estimate_cny({
                    "model": row["model"],
                    "input_tokens": delta["input_tokens"],
                    "cache_read_tokens": delta["cache_read_tokens"],
                    "output_tokens": delta["output_tokens"],
                    "started_at": row["started_at"],
                }, pricing)
                trace = {
                    "event": "model_actual_usage_counter_delta",
                    "timestamp": now_iso(),
                    "session_id": session_id,
                    "source": row["source"],
                    "model": row["model"],
                    "started_at": started_at,
                    "ended_at": ended_at,
                    "counter_snapshot_sha256": snapshot_hash,
                    "delta": delta_row,
                    "totals": current,
                    "estimated_cost_usd_delta": delta_cost_usd,
                    "estimated_cost_usd_total": cost_usd,
                    "estimated_cost_cny_derived_delta": delta_cost_cny,
                    "estimated_cost_cny_derived_total": cost_cny,
                    "cost_source": usd_source,
                    "derived_cny_source": cny_source,
                    "provider_pricing_window": delta_window or provider_window,
                    "cache_hit_or_miss": "cache_hit_and_cache_miss_separated",
                    "pricing_snapshot": str(pricing_snapshot),
                    "pricing_snapshot_sha256": pricing_snapshot_sha256,
                    "hermes_cost_status": row["cost_status"],
                    "hermes_cost_source": row["cost_source"],
                    "value_outcome_status": status,
                    "value_trace": note,
                    "artifact_refs": [],
                    "five_dimension_effect": "AWAITING_ATTRIBUTION",
                    "title_hash": hashlib.sha256(str(row["title"] or "").encode()).hexdigest(),
                    "state_db": str(DB),
                    "reconciliation_semantics": "monotonic_session_counter_delta_v1",
                }
                handle.write(json.dumps(trace, ensure_ascii=False, sort_keys=True) + "\n")
                emitted.append(trace)
            next_sessions[session_id] = {
                "snapshot_hash": snapshot_hash,
                "counters": current,
                "model": row["model"],
                "started_at": started_at,
                "last_seen_at": now_iso(),
            }

    current_costs_usd = [estimate_usd(row, pricing)[0] for row in rows]
    current_costs_cny = [estimate_cny(row, pricing)[0] for row in rows]
    actual_cost_usd = round(sum(float(value or 0) for value in current_costs_usd), 8)
    actual_cost_cny = round(sum(float(value or 0) for value in current_costs_cny), 8)
    value_statuses = [
        session_value_status(str(row["title"] or ""), str(row["source"] or ""))[0]
        for row in rows
    ]
    iigr = build_iigr_summary(
        days=args.days,
        total_cost_usd=actual_cost_usd,
        total_cost_cny=actual_cost_cny,
    )
    summary = {
        "event": "model_actual_usage_reconcile",
        "generated_at": now_iso(),
        "window_days": args.days,
        "sessions_in_state_db": len(rows),
        "new_trace_rows": len(emitted),
        "trace_sessions_in_window": len(rows),
        "estimated_cost_usd": actual_cost_usd,
        "estimated_cost_cny_derived": actual_cost_cny,
        "pro_sessions": sum(1 for row in rows if row["model"] == "deepseek-v4-pro"),
        "flash_sessions": sum(1 for row in rows if row["model"] == "deepseek-v4-flash"),
        "cache_read_tokens": sum(int(row["cache_read_tokens"] or 0) for row in rows),
        "noncache_input_tokens": sum(int(row["input_tokens"] or 0) for row in rows),
        "output_tokens": sum(int(row["output_tokens"] or 0) for row in rows),
        "value_attributed_sessions": sum(1 for status in value_statuses if status == "VALUE_CONFIRMED"),
        "value_attribution_pending": sum(1 for status in value_statuses if status != "VALUE_CONFIRMED"),
        "pricing_snapshot": str(pricing_snapshot),
        "pricing_snapshot_pointer": str(PRICING_POINTER),
        "pricing_snapshot_sha256": pricing_snapshot_sha256,
        "pricing_currency": "USD",
        "derived_cny_fx_rate": (pricing.get("fx_usd_cny") or {}).get("rate_usd_to_cny"),
        "provider_peak_windows_utc": pricing.get("official_peak_windows_utc"),
        "trace_path": str(TRACE),
        "state_db_read_mode": "READ_ONLY",
        "reconciliation_semantics": "current_state_db_totals_plus_append_only_counter_deltas",
        "counter_coverage": 1.0 if rows else 0.0,
        "iigr": iigr,
    }
    atomic_write_json(REPORT, summary)
    atomic_write_json(STATE, {
        "event": "model_actual_usage_reconcile_state_v7",
        "updated_at": summary["generated_at"],
        "window_days": args.days,
        "sessions": next_sessions,
        "pricing_snapshot": str(pricing_snapshot),
        "pricing_snapshot_pointer": str(PRICING_POINTER),
        "pricing_snapshot_sha256": pricing_snapshot_sha256,
        "state_db": str(DB),
    })

    binding = read_json(MONEY_BINDING)
    binding["schema_version"] = "3.0.0"
    binding["updated_at"] = summary["generated_at"]
    binding["v7_session_cost_value_binding"] = {
        "status": "ACTIVE_ACTUAL_USAGE_AWAITING_VALUE_LINKS",
        "source_db": str(DB),
        "source_db_mode": "READ_ONLY",
        "trace_path": str(TRACE),
        "counter_state_path": str(STATE),
        "pricing_snapshot": str(pricing_snapshot),
        "window_summary": summary,
        "rule": "routing decision, monotonic actual-usage counters, cost, and value outcome are separate facts",
    }
    atomic_write_json(MONEY_BINDING, binding)
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
