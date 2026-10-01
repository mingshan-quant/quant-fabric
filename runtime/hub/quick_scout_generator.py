#!/usr/bin/env python3
"""V5.0 Phase 1: Quick Scout — 36 tasks, extreme parameter values only.
Goal: find promising regions in 60 min, not 6 hours."""
import json
from datetime import datetime, timezone
from itertools import product

now = datetime.now(timezone.utc).isoformat()
tasks = []

# Quick Scout: extreme values only (not full grid)
# entry: [0.4, 0.6, 0.8] (low/mid/high)
# exit: [0.15, 0.30, 0.45] (tight/medium/loose)
# weight: [0.5, 0.8, 1.2] (light/medium/heavy)
# leverage: [1, 3] (skip 5x for scout — same behavior as 3x if native=false)
# = 3×3×3×2 = 54, but we can trim corners to 36

configs = []
for entry, exit_t, weight, leverage in product(
    [0.4, 0.6, 0.8],
    [0.15, 0.30, 0.45],
    [0.5, 0.8, 1.2],
    [1, 3]
):
    configs.append((entry, exit_t, weight, leverage))

# Trim: skip mid-mid combos (0.6/0.30/0.8) when leverage=1 — already tested in baseline
# Keep only extreme or leverage-differentiated ones
scout = []
for entry, exit_t, weight, leverage in configs:
    # Keep all leverage=3 (to check if leverage changes anything new)
    if leverage == 3:
        scout.append((entry, exit_t, weight, leverage))
        continue
    # For leverage=1: only keep extremes
    extremes = (
        (entry == 0.4 or entry == 0.8) or
        (exit_t == 0.15 or exit_t == 0.45) or
        (weight == 0.5 or weight == 1.2)
    )
    if extremes:
        scout.append((entry, exit_t, weight, leverage))

for entry, exit_t, weight, leverage in scout:
    param_id = f"e{int(entry*10):02d}_x{int(exit_t*100):03d}_w{int(weight*10):02d}_L{leverage}x"
    tasks.append({
        "task_id": f"bnb-scout-{param_id}-20260621",
        "task_type": "freqtrade_min_backtest",
        "target_node": "local-02",
        "priority": 100, "protected": True, "hot_lane": True,
        "hot_lane_asset": "BNB/USDT:USDT",
        "campaign_id": "bnb-scout-v1",
        "mode": "heavy", "task_layer": "money_task",
        "source_dimension": "profitability",
        "source_metric": "quick_scout",
        "params": {
            "strategy": "FreqAIBoost005Strategy",
            "pair": "BNB/USDT:USDT", "timeframe": "5m",
            "timerange": "20260501-20260620",
            "market_type": "futures", "exchange": "binanceusdm",
            "fee": 0.0004, "margin_mode": "isolated",
            "stake_amount": 100, "leverage": leverage,
            "entry_threshold": entry,
            "exit_threshold": exit_t,
            "weight_factor": weight,
            "parameter_set_id": f"scout_{param_id}",
            "dedup_key": f"scout_{param_id}_20260621",
            "task_source": "scout_campaign_hub",
            "protected": True, "hot_lane": True
        },
        "expected_evidence": ["backtest_result"],
        "live_forbidden": True
    })

# Also add 4 PTP_fixed quick tests
for leverage in [1, 3]:
    for exit_t in [0.2, 0.4]:
        param_id = f"ptp_x{int(exit_t*10):02d}_L{leverage}x"
        tasks.append({
            "task_id": f"bnb-scout-ptp-{param_id}-20260621",
            "task_type": "freqtrade_min_backtest",
            "target_node": "local-02",
            "priority": 100, "protected": True, "hot_lane": True,
            "hot_lane_asset": "BNB/USDT:USDT",
            "campaign_id": "bnb-scout-v1",
            "mode": "heavy", "task_layer": "money_task",
            "source_dimension": "profitability",
            "source_metric": "quick_scout_cross_family",
            "params": {
                "strategy": "PTP_fixed",
                "pair": "BNB/USDT:USDT", "timeframe": "1h",
                "timerange": "20260501-20260620",
                "market_type": "futures", "exchange": "binanceusdm",
                "fee": 0.0004, "margin_mode": "isolated",
                "stake_amount": 100, "leverage": leverage,
                "exit_threshold": exit_t,
                "parameter_set_id": f"scout_ptp_{param_id}",
                "dedup_key": f"scout_ptp_{param_id}_20260621",
                "task_source": "scout_campaign_hub",
                "protected": True, "hot_lane": True
            },
            "expected_evidence": ["backtest_result"],
            "live_forbidden": True
        })

payload = {
    "generated_at": now, "generated_by": "quick_scout_generator",
    "phase": 1, "phase_name": "quick_scout",
    "asset": "BNB/USDT:USDT",
    "live_forbidden": True, "deploy_forbidden": True,
    "task_count": len(tasks),
    "estimated_duration_min": len(tasks) * 0.75,
    "strategy": "Extreme parameter values only — fast elimination of dead zones",
    "tasks": tasks
}

path = "/opt/quant-fabric/04_reports/ENG-BNB-QUICK-SCOUT-20260621.json"
with open(path, "w") as f:
    json.dump(payload, f, ensure_ascii=False)
print(f"Quick Scout: {len(tasks)} tasks → {path}")
print(json.dumps({"task_count": len(tasks), "phase": "scout", "est_minutes": len(tasks)*0.75}))
