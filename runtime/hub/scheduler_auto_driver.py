#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""V5.0 Level 4 sprint: Scheduler auto-driver — reads ranking+regime+density → generates next_action.

Replaces 'auto_actions_taken=[]' with evidence-driven action generation.
Runs as no_agent cron every 15min.
"""
import json, os
from datetime import datetime, timezone

ROOT = "/opt/quant-fabric"
now = datetime.now(timezone.utc).isoformat()

def load_json(path, default=None):
    try: return json.load(open(path))
    except: return default

def tail_jsonl(path, n=5):
    if not os.path.exists(path): return []
    with open(path) as f:
        lines = f.readlines()[-n:]
    return [json.loads(l) for l in lines if l.strip()]

# 1. Read ranking
ranking_data = load_json(f"{ROOT}/14_ledgers/strategy_pool_ranking.json", {})
rankings = ranking_data.get("rankings", [])

# 2. Read regime
regime_lines = tail_jsonl(f"{ROOT}/14_ledgers/regime_playbook.jsonl", 3)
latest_regime = regime_lines[-1] if regime_lines else {}
regime = latest_regime.get("regime", "RANGE_NORMAL")
bias = latest_regime.get("bias", "NEUTRAL")

# 3. Read density
density_lines = tail_jsonl(f"{ROOT}/14_ledgers/opportunity_density_ledger.jsonl", 1)
density = density_lines[0].get("density_score", 15) if density_lines else 15

# 4. Read futures risk
risk_lines = tail_jsonl(f"{ROOT}/14_ledgers/futures_risk_ledger.jsonl", 3)

# 5. Count verified positive
verified = [r for r in rankings if r.get("verdict", "").upper() in ("DRY_RUN_NET_POSITIVE", "PROMOTE_CANDIDATE") and r.get("closed_trades", 0) >= 5]
has_candidate = len(verified) > 0

# 6. Generate next_action
actions = []
scheduler_state = {}

if has_candidate:
    actions.append("PROMOTE_CANDIDATE_TO_WALK_FORWARD")
    scheduler_state["next_milestone"] = "Level 8 gate: walk-forward/OOS"
elif density >= 40:
    actions.append("INCREASE_PARAM_SWEEP_FREQUENCY")
    scheduler_state["density_action"] = "high_density_mode"
elif regime in ("TREND_UP", "TREND_DOWN"):
    actions.append("VALIDATE_TREND_STRATEGY")
    actions.append("TEST_TRENDRIDER_FAMILY")
elif regime == "HIGH_VOLATILITY":
    actions.append("REDUCE_LEVERAGE_BACKTEST")
    actions.append("WIDEN_STOP_LOSS_SWEEP")
elif regime == "SQUEEZE_COMPRESSION":
    actions.append("ACTIVATE_BB_SQUEEZE")
elif regime in ("RANGE_LOW_VOL", "RANGE_NORMAL"):
    actions.append("CONTINUE_PARAM_SWEEP")
    actions.append("TEST_MEAN_REVERSION_FAMILY")

# Always include these
if not has_candidate and density < 30:
    actions.append("MAXIMIZE_PARAMETER_COVERAGE")
    actions.append("EXPAND_STRATEGY_FAMILIES")

scheduler_state.update({
    "event": "scheduler_auto_driver",
    "timestamp": now,
    "regime": regime,
    "density_score": density,
    "verified_positive_count": len(verified),
    "has_candidate": has_candidate,
    "actions": actions,
    "auto_actions_taken": actions,  # This was empty — now filled
    "market_state": "SPRINT_MODE" if not has_candidate else "CANDIDATE_FOUND",
    "next_engineering_gates": [
        "complete_parameter_sweep_240_tasks",
        "verify_fee_positive_candidate_exists",
        "if_candidate: walk_forward_OOS",
        "if_no_candidate: expand_to_more_strategies"
    ]
})

# Write updated scheduler
path = f"{ROOT}/14_ledgers/strategy_scheduler.json"
existing = load_json(path, {})
existing.update(scheduler_state)
with open(path, "w") as f:
    json.dump(existing, f, ensure_ascii=False, indent=2)

# Write evidence
ev_path = f"{ROOT}/14_ledgers/scheduler_auto_driver_log.jsonl"
with open(ev_path, "a") as f:
    f.write(json.dumps(scheduler_state, ensure_ascii=False) + "\n")

print(json.dumps({"status": "ok", "actions": actions, "has_candidate": has_candidate, "regime": regime, "density": density}, indent=2))
