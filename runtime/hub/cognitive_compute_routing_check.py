#!/usr/bin/env python3
"""
cognitive_compute_routing_check.py — no_agent deterministic routing organ
Replaces third_eye_breathing_cycle LLM-agent routing with hard-coded logic.
Runs every 30min via cron. Outputs to model_usage_log.jsonl.

IMMUNITY RULES (from failure_patterns L1065):
  FreqAI first_prediction gate: tri-source cross-validation before Pro escalation.
  If ANY source fails → route=none, rules_avoided_model_call=true.
"""
import hashlib
import json, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

LEDGERS = Path("/opt/quant-fabric/14_ledgers")
EVIDENCE = Path("/opt/quant-fabric/03_evidence/inbox")
MODEL_USAGE_LOG = LEDGERS / "model_usage_log.jsonl"
EQ_LEDGER = LEDGERS / "execution_quality_ledger.jsonl"
STRATEGY_POOL = LEDGERS / "strategy_pool.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
ROUTING_STATE = LEDGERS / "cognitive_compute_routing_state.json"

def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00")

def tail_jsonl(path, n=50):
    """Read last n JSON lines from a JSONL file."""
    lines = []
    try:
        with open(path) as f:
            all_lines = f.readlines()
        for line in all_lines[-n:]:
            line = line.strip()
            if line:
                try:
                    lines.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except FileNotFoundError:
        pass
    return lines

def check_freqai_tri_source():
    """Cross-validate FreqAI first_prediction across three sources.
    Returns (all_pass, details_dict)."""
    result = {"eq_ok": False, "pool_ok": False, "evidence_ok": False}
    
    # Source 1: EQ ledger
    eq_entries = tail_jsonl(EQ_LEDGER, 100)
    for entry in reversed(eq_entries):
        verdict = str(entry.get("verdict", "")).upper()
        strategy = str(entry.get("strategy", ""))
        if "FREQAI" in strategy.upper() or "FREQAI" in verdict:
            if "AWAITING_FIRST_PREDICTION" in verdict or "TRAINING_IN_PROGRESS" in verdict:
                result["eq_ok"] = False
            else:
                result["eq_ok"] = True
            result["eq_verdict"] = verdict
            break
    
    # Source 2: strategy_pool
    pool_entries = tail_jsonl(STRATEGY_POOL, 200)
    for entry in reversed(pool_entries):
        strategy = str(entry.get("strategy", ""))
        if "FREQAI" in strategy.upper():
            closed = entry.get("closed_trades", 0) or 0
            status = str(entry.get("status", ""))
            result["pool_closed_trades"] = closed
            result["pool_status"] = status
            if closed > 0 or "PREDICTION" in status.upper():
                result["pool_ok"] = True
            break
    
    # Source 3: 03_evidence
    freqai_files = []
    if EVIDENCE.exists():
        for f in EVIDENCE.iterdir():
            if f.is_file() and "freqai" in f.name.lower():
                freqai_files.append(f.name)
    result["evidence_files"] = len(freqai_files)
    result["evidence_ok"] = len(freqai_files) > 0
    
    all_pass = result["eq_ok"] and result["pool_ok"] and result["evidence_ok"]
    return all_pass, result

def write_routing_entry(route, escalation, reason, action, trigger_gate, rules_avoided, profit_rel, cost):
    """Record a routing decision; this deterministic script never calls a model."""
    decision = {
        "route": route,
        "escalation": escalation,
        "reason": reason,
        "action": action,
        "trigger_gate": trigger_gate,
    }
    fingerprint = hashlib.sha256(
        json.dumps(decision, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    entry = {
        "event": "model_route_decision",
        "timestamp": now_iso(),
        "session_id": f"cognitive_compute_routing:script:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        "organ": "cognitive_compute_routing_check",
        "router": "no_agent_deterministic_script",
        "route": route,
        "escalation": escalation,
        "reason": reason,
        "action": action,
        "trigger_gate": trigger_gate,
        "decision_fingerprint": fingerprint,
        "model_call_executed": False,
        "rules_avoided_model_call": rules_avoided,
        "profit_relevance": profit_rel,
        "estimated_cost_rmb": 0.0,
        "hypothetical_route_cost_rmb": cost,
    }
    try:
        state = json.loads(ROUTING_STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    try:
        last_at = datetime.fromisoformat(
            str(state.get("last_appended_at") or "").replace("Z", "+00:00")
        ).astimezone(timezone.utc)
    except Exception:
        last_at = None
    changed = fingerprint != state.get("decision_fingerprint")
    heartbeat_due = bool(
        not last_at
        or datetime.now(timezone.utc) - last_at >= timedelta(hours=6)
    )
    if changed or heartbeat_due:
        with open(MODEL_USAGE_LOG, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        tmp = ROUTING_STATE.with_name(ROUTING_STATE.name + ".tmp")
        tmp.write_text(json.dumps({
            "decision_fingerprint": fingerprint,
            "last_appended_at": entry["timestamp"],
            "write_reason": "state_change" if changed else "heartbeat",
        }, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, ROUTING_STATE)
        entry["write_result"] = "state_change" if changed else "heartbeat"
    else:
        entry["write_result"] = "unchanged"
    return entry

def main():
    ts = now_iso()
    
    # 1. FreqAI tri-source gate (immunity rule #1)
    freqai_ok, details = check_freqai_tri_source()
    
    if not freqai_ok:
        failed_sources = []
        if not details.get("eq_ok"): failed_sources.append(f"EQ={details.get('eq_verdict','?')}")
        if not details.get("pool_ok"): failed_sources.append(f"pool(closed={details.get('pool_closed_trades',0)})")
        if not details.get("evidence_ok"): failed_sources.append(f"evidence(0 files)")
        
        entry = write_routing_entry(
            route="none",
            escalation="none",
            reason=f"FreqAI tri-source cross-validation FAILED: {', '.join(failed_sources)}. Per immunity rule failure_patterns:freqai_routing_milestone_false_positive.",
            action="blocked_false_positive",
            trigger_gate="FALSE_POSITIVE_IMMUNITY",
            rules_avoided=True,
            profit_rel=0,
            cost=0
        )
        print(f"[{ts}] route=none | FreqAI gate blocked | {', '.join(failed_sources)}")
        return 0
    
    # 2. FreqAI genuinely ready → Pro escalation (future path)
    entry = write_routing_entry(
        route="Pro",
        escalation="Pro",
        reason="FreqAI tri-source cross-validation PASSED: EQ ok, pool closed_trades>0, evidence files present. Genuine first_prediction milestone.",
        action="assess_freqai_readiness_for_live_or_dry_run_expansion",
        trigger_gate="FreqAI_first_prediction_milestone_GENUINE",
        rules_avoided=False,
        profit_rel=5,
        cost=0.03
    )
    print(f"[{ts}] route=Pro | FreqAI gate PASSED (genuine)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
