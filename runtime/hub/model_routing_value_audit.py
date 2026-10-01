#!/usr/bin/env python3
"""Normalize model routing/value evidence for Level-5/Level-9 gates.

This script is deterministic/no_agent. It reads existing model usage ledgers and
writes model_routing_ledger + model_value_ledger records using canonical names:
DeepSeek V4 Pro, DeepSeek V4 Flash, no_agent.
"""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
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
AUDIT_STATE = LEDGERS / "model_routing_value_audit_state.json"
PRICING_POINTER = LEDGERS / "deepseek_pricing_current.json"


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


def current_pricing_metadata():
    pointer = read_json(PRICING_POINTER, {})
    return {
        "pricing_snapshot_pointer": str(PRICING_POINTER),
        "pricing_snapshot": pointer.get("current_snapshot"),
        "pricing_snapshot_sha256": pointer.get("current_snapshot_sha256"),
        "pricing_currency": "USD",
        "derived_cny_semantics": "USD provider price multiplied by observed FX for display/budgeting only",
    }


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


def decision_fingerprint(model, reason, recommended_model, model_call_executed):
    return hashlib.sha256(json.dumps({
        "observed_model": model,
        "raw_reason": str(reason or "")[:500],
        "recommended_model": recommended_model,
        "model_call_executed": bool(model_call_executed),
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def atomic_json(path, payload):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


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
        if rec.get("decision_fingerprint"):
            existing.add(rec.get("decision_fingerprint"))
        elif "model_call_executed" in rec:
            existing.add(decision_fingerprint(
                rec.get("observed_model"),
                rec.get("raw_reason"),
                rec.get("recommended_model"),
                rec.get("model_call_executed") is True,
            ))
    recent_fingerprints = []
    for rec in recent:
        source_ts = rec.get("timestamp") or rec.get("created_at") or rec.get("generated_at") or ""
        raw_model = rec.get("model") or rec.get("route") or rec.get("escalation") or rec.get("recommended_model")
        model = canonical_model(raw_model)
        reason = rec.get("reason") or rec.get("purpose") or rec.get("action") or rec.get("trigger") or ""
        policy = route_policy(reason, rec.get("strategy_status") or rec.get("status") or "")
        model_call_executed = rec.get("model_call_executed") is True
        key = decision_fingerprint(
            model, reason, policy["recommended_model"], model_call_executed
        )
        recent_fingerprints.append(key)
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
            "source_organ": rec.get("organ"),
            "decision_fingerprint": key,
            "observed_model": model,
            "recommended_model": policy["recommended_model"],
            "policy": policy["policy"],
            "reason": policy["reason"],
            "raw_reason": reason,
            "model_call_executed": model_call_executed,
            "record_semantics": (
                "actual_model_call"
                if model_call_executed
                else "deterministic_route_decision_only"
            ),
            "canonical_names": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent"],
            "live_forbidden": True,
        }
        value = {
            "event": "model_value_attribution",
            "timestamp": ts,
            "source_timestamp": source_ts,
            "decision_fingerprint": key,
            "model": model,
            "recommended_model": policy["recommended_model"],
            "five_dim_binding": rec.get("bound_to_dimension") or rec.get("five_dim") or rec.get("赚钱_impact_potential") or "evidence/efficiency",
            "model_call_executed": model_call_executed,
            "cost_rmb_estimate": (
                rec.get("estimated_cost_rmb", 0.0)
                if model_call_executed
                else 0.0
            ),
            "cost_usd_estimate": rec.get("estimated_cost_usd", 0.0) if model_call_executed else 0.0,
            "cost_cny_derived_estimate": rec.get("estimated_cost_cny_derived", rec.get("estimated_cost_rmb", 0.0)) if model_call_executed else 0.0,
            "cost_semantics": "provider_usd_plus_derived_cny" if model_call_executed else "no_model_call_no_cost",
            "hypothetical_route_cost_rmb": rec.get(
                "hypothetical_route_cost_rmb",
                rec.get("estimated_cost_rmb", 0.0),
            ),
            "value_policy": policy["policy"],
            "profit_relevance": rec.get("profit_relevance") or rec.get("赚钱_impact_potential") or 0,
            "downgrade_candidate": bool(
                model_call_executed
                and model == "DeepSeek V4 Pro"
                and policy["recommended_model"] != "DeepSeek V4 Pro"
            ),
            "route_downgrade_recommendation": bool(
                not model_call_executed
                and model == "DeepSeek V4 Pro"
                and policy["recommended_model"] != "DeepSeek V4 Pro"
            ),
            "live_forbidden": True,
            **current_pricing_metadata(),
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
        "actual_model_calls_seen": sum(
            1 for row in recent if row.get("model_call_executed") is True
        ),
        "route_decisions_only_seen": sum(
            1 for row in recent if row.get("model_call_executed") is not True
        ),
        "pro_downgrade_candidates": sum(1 for x in emitted if x["value"].get("downgrade_candidate")),
        "canonical_names": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent"],
        "previous_audit_timestamp": previous_report.get("timestamp"),
        "previous_stale_hours": previous_stale_hours,
        "previous_stale_detected": bool(previous_stale_hours is not None and previous_stale_hours > 24),
        **current_pricing_metadata(),
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_json(report_path, report)
    audit_fingerprint = hashlib.sha256(
        "\n".join(sorted(set(recent_fingerprints))).encode("utf-8")
    ).hexdigest()
    state = read_json(AUDIT_STATE, {})
    last_at = parse_ts(state.get("last_appended_at"))
    changed = audit_fingerprint != state.get("audit_fingerprint")
    heartbeat_due = bool(
        not last_at
        or datetime.now(timezone.utc) - last_at >= timedelta(hours=6)
    )
    if (
        changed
        or heartbeat_due
        or previous_stale_hours is not None
        and previous_stale_hours > 24
    ):
        evidence_path = INBOX / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_cloud-hub-01_model_routing_value_audit.json")
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(evidence_path, report)
        append_jsonl(LEDGERS / "self_audit_actions.jsonl", {
            **report,
            "ledger_event": "model_routing_value_audit",
            "evidence_path": str(evidence_path),
            "write_reason": "state_change" if changed else "heartbeat",
        })
        atomic_json(AUDIT_STATE, {
            "audit_fingerprint": audit_fingerprint,
            "last_appended_at": ts,
            "write_reason": "state_change" if changed else "heartbeat",
        })
    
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
