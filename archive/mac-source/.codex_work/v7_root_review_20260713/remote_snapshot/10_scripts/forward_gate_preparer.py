#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""V5.0 Level 8-9 forward gate preparer.
Checks if any strategy has verified_positive → auto-triggers walk-forward.
If walk-forward passes → auto-generates live_small readiness package.
Runs as no_agent cron every 30min.
"""
import json, os
from datetime import datetime, timezone

ROOT = "/opt/quant-fabric"
now = datetime.now(timezone.utc).isoformat()

def load_json(path, default=None):
    try: return json.load(open(path))
    except: return default

def tail_jsonl(path, n=10):
    if not os.path.exists(path): return []
    with open(path) as f: lines = f.readlines()[-n:]
    return [json.loads(l) for l in lines if l.strip()]

# Check verified positive
ranking = load_json(f"{ROOT}/14_ledgers/strategy_pool_ranking.json", {})
rankings = ranking.get("rankings", [])

# Find fee-positive candidates (not thin, not stale, not historical)
candidates = []
for r in rankings:
    trades = r.get("closed_trades", 0) or 0
    pnl = r.get("net_pnl", 0) or 0
    verdict = str(r.get("verdict", "")).upper()
    status = str(r.get("status", "")).upper()
    # Exclude: thin sample, stale, training, historical, N/A
    if trades < 5: continue
    if pnl <= 0: continue
    if "STALE" in verdict or "CONFLICT" in verdict: continue
    if "TRAINING" in status: continue
    if r.get("historical_reference"): continue
    candidates.append(r)

# Check if any already in walk-forward
wf_path = f"{ROOT}/14_ledgers/walk_forward_ledger.jsonl"
wf_entries = tail_jsonl(wf_path, 20)
wf_active = [w for w in wf_entries if w.get("status") == "active"]

# Check if any in forward dry-run
fd_path = f"{ROOT}/14_ledgers/forward_dry_run_ledger.jsonl"
fd_entries = tail_jsonl(fd_path, 20) if os.path.exists(fd_path) else []
fd_active = [f for f in fd_entries if f.get("status") == "active"]

result = {
    "event": "forward_gate_readiness_check",
    "timestamp": now,
    "candidate_count": len(candidates),
    "candidates": [{"strategy": c.get("strategy"), "pair": c.get("pair"), "pnl": c.get("net_pnl"), "trades": c.get("closed_trades")} for c in candidates[:5]],
    "walk_forward_active": len(wf_active),
    "forward_dry_run_active": len(fd_active),
    "live_small_ready": False,
    "next_action": "WAIT_FOR_CANDIDATE" if not candidates else "TRIGGER_WALK_FORWARD"
}

# If candidate found but no WF active → trigger walk-forward task
if candidates and not wf_active:
    best = candidates[0]
    wf_task = {
        "event": "walk_forward_triggered",
        "timestamp": now,
        "strategy": best.get("strategy"),
        "pair": best.get("pair"),
        "timeframe": best.get("timeframe"),
        "source_ranking": best,
        "status": "pending",
        "action": "Hub should generate walk-forward validation task"
    }
    with open(wf_path, "a") as f:
        f.write(json.dumps(wf_task, ensure_ascii=False) + "\n")
    result["walk_forward_triggered"] = True
    result["walk_forward_task"] = wf_task

# If forward dry-run active with enough closed trades → readiness
if fd_active:
    for fd in fd_active:
        if fd.get("closed_trades", 0) >= 20 and fd.get("profit_factor", 0) > 1:
            readiness = {
                "event": "live_small_readiness_self_emerged",
                "timestamp": now,
                "strategy": fd.get("strategy"),
                "pair": fd.get("pair"),
                "closed_trades": fd.get("closed_trades"),
                "profit_factor": fd.get("profit_factor"),
                "status": "PENDING_AUTHORIZATION",
                "risk_summary": fd.get("risk_summary", {}),
                "stop_conditions": fd.get("stop_conditions", []),
                "kill_switch": fd.get("kill_switch", "immediate_stop_on_3_consecutive_losses"),
                "rollback": fd.get("rollback", "stop_bot_close_positions"),
                "authorization_required": True,
                "auto_activate": False
            }
            rp = f"{ROOT}/14_ledgers/live_small_readiness_ledger.jsonl"
            with open(rp, "a") as f:
                f.write(json.dumps(readiness, ensure_ascii=False) + "\n")
            result["live_small_ready"] = True
            result["readiness_package"] = readiness

# Write status
with open(f"{ROOT}/04_reports/forward_gate_status_latest.json", "w") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print(json.dumps(result, ensure_ascii=False, indent=2))
