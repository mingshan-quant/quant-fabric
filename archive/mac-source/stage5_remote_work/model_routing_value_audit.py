#!/usr/bin/env python3
"""Normalize model routing/value evidence for Level-5/Level-9 gates.

This script is deterministic/no_agent. It reads existing model usage ledgers and
writes model_routing_ledger + model_value_ledger records using canonical names:
DeepSeek V4 Pro, DeepSeek V4 Flash, no_agent.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"

ROUTING = LEDGERS / "model_routing_ledger.jsonl"
VALUE = LEDGERS / "model_value_ledger.jsonl"
USAGE_LOG = LEDGERS / "model_usage_log.jsonl"
USAGE_JSON = LEDGERS / "model_usage_ledger.json"
MONEY_BINDING = LEDGERS / "model_money_binding.json"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def read_json(path, default=None):
    if default is None:
        default = {}
    try:
        with open(str(path), encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception:
        return default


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


def canonical_model(value):
    raw = str(value or "").strip().lower()
    if not raw or raw in {"none", "no_agent", "no-agent", "rule", "rules"}:
        return "no_agent"
    if "flash" in raw:
        return "DeepSeek V4 Flash"
    if "pro" in raw or "wspro" in raw or raw in {"deepseek-v4", "deepseek"}:
        return "DeepSeek V4 Pro"
    return value or "unknown"


def route_policy(reason, strategy_status=""):
    text = (str(reason or "") + " " + str(strategy_status or "")).lower()
    if "cold_archive" in text or "cold observe" in text or "0 trade" in text:
        return {
            "recommended_model": "no_agent",
            "policy": "cold_archive_no_pro_repeat",
            "reason": "COLD_ARCHIVE/0-trade work should not repeatedly consume Pro unless new evidence appears.",
        }
    if "live_small" in text or "authorization" in text or "profit drought" in text:
        return {"recommended_model": "DeepSeek V4 Pro", "policy": "high_value_risk_or_profit_gate", "reason": "High-impact risk/profit gate."}
    if "classify" in text or "unknown failure" in text:
        return {"recommended_model": "DeepSeek V4 Flash", "policy": "cheap_classification", "reason": "Classification can use Flash first."}
    return {"recommended_model": "no_agent", "policy": "deterministic_default", "reason": "No model needed unless a value gate is met."}


def main():
    ts = now_iso()
    report_path = REPORTS / "model_routing_value_audit_latest.json"
    previous_report = read_json(report_path, {}) if report_path.exists() else {}
    previous_ts = parse_ts(previous_report.get("timestamp") or "")
    previous_stale_hours = None
    if previous_ts:
        previous_stale_hours = (datetime.now(timezone.utc) - previous_ts).total_seconds() / 3600
    rows = list(iter_jsonl(USAGE_LOG) or [])
    recent = rows[-200:]
    emitted = []
    seen = set()
    existing = set()
    for rec in iter_jsonl(ROUTING) or []:
        existing.add((
            rec.get("source_timestamp"),
            rec.get("observed_model"),
            str(rec.get("raw_reason") or "")[:120],
            rec.get("recommended_model"),
        ))
    for rec in recent:
        source_ts = rec.get("timestamp") or rec.get("created_at") or rec.get("generated_at") or ""
        raw_model = rec.get("model") or rec.get("route") or rec.get("escalation") or rec.get("recommended_model")
        model = canonical_model(raw_model)
        reason = rec.get("reason") or rec.get("purpose") or rec.get("action") or rec.get("trigger") or ""
        policy = route_policy(reason, rec.get("strategy_status") or rec.get("status") or "")
        key = (source_ts, model, str(reason)[:120], policy["recommended_model"])
        if key in seen:
            continue
        seen.add(key)
        if key in existing:
            continue
        routing = {
            "event": "model_routing_decision",
            "timestamp": ts,
            "source_timestamp": source_ts,
            "source": str(USAGE_LOG),
            "observed_model": model,
            "recommended_model": policy["recommended_model"],
            "policy": policy["policy"],
            "reason": policy["reason"],
            "raw_reason": reason,
            "canonical_names": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent"],
            "live_forbidden": True,
        }
        value = {
            "event": "model_value_attribution",
            "timestamp": ts,
            "source_timestamp": source_ts,
            "model": model,
            "recommended_model": policy["recommended_model"],
            "five_dim_binding": rec.get("bound_to_dimension") or rec.get("five_dim") or rec.get("赚钱_impact_potential") or "evidence/efficiency",
            "cost_rmb_estimate": rec.get("estimated_cost_rmb", 0.0),
            "value_policy": policy["policy"],
            "profit_relevance": rec.get("profit_relevance") or rec.get("赚钱_impact_potential") or 0,
            "downgrade_candidate": model == "DeepSeek V4 Pro" and policy["recommended_model"] != "DeepSeek V4 Pro",
            "live_forbidden": True,
        }
        append_jsonl(ROUTING, routing)
        append_jsonl(VALUE, value)
        emitted.append({"routing": routing, "value": value})

    report = {
        "event": "model_routing_value_audit",
        "timestamp": ts,
        "usage_log": str(USAGE_LOG),
        "usage_json": str(USAGE_JSON),
        "money_binding": str(MONEY_BINDING),
        "routing_ledger": str(ROUTING),
        "value_ledger": str(VALUE),
        "recent_rows_seen": len(recent),
        "records_written": len(emitted),
        "pro_downgrade_candidates": sum(1 for x in emitted if x["value"].get("downgrade_candidate")),
        "canonical_names": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent"],
        "previous_audit_timestamp": previous_report.get("timestamp"),
        "previous_stale_hours": previous_stale_hours,
        "previous_stale_detected": bool(previous_stale_hours is not None and previous_stale_hours > 24),
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    evidence_path = INBOX / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_cloud-hub-01_model_routing_value_audit.json")
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {**report, "ledger_event": "model_routing_value_audit", "evidence_path": str(evidence_path)})
    
    # V5.0 STALE detection: compare against the report that existed before
    # this run.  The older implementation read the file after overwriting it,
    # which made stale audits look fresh.
    if previous_stale_hours is not None:
        stale_hours = previous_stale_hours
        if stale_hours > 24:
                stale_record = {
                    "event": "failure_pattern_observed",
                    "pattern_id": "model_routing_audit_stale",
                    "pattern_name": "model_routing_value_audit_stale",
                    "severity": "medium",
                    "created_at": now_iso(),
                    "detected_by": "model_routing_value_audit_v1",
                    "root_cause": f"Model routing value audit STALE for {stale_hours:.0f}h (last: {previous_report.get('timestamp')}). Refresh triggered.",
                    "immunity_rule": "cognitive_compute_routing_check.py should trigger refresh every 30min. If STALE > 24h, escalate to Codex.",
                    "stale_hours": stale_hours,
                }
                append_jsonl(LEDGERS / "failure_patterns.jsonl", stale_record)
                print(f"FRESHNESS: STALE {stale_hours:.0f}h — failure pattern recorded")
        else:
            print(f"FRESHNESS: OK ({stale_hours:.1f}h since last audit)")
    
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
