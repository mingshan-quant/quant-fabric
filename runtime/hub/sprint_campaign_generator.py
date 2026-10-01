#!/usr/bin/env python3
"""V5.0 72h Sprint: Expanded parameter sweep generator — 240 tasks across 2 strategies."""
import json
from datetime import datetime, timezone
from itertools import product

now = datetime.now(timezone.utc).isoformat()
tasks = []

# Strategy 1: FreqAIBoost005 (200 combos — aggressive)
for entry, exit_t, weight, leverage in product(
    [0.4, 0.5, 0.6, 0.7, 0.8],
    [0.15, 0.25, 0.35, 0.45],
    [0.5, 0.7, 0.9, 1.0, 1.2],
    [1, 3, 5]
):
    param_id = f"frq_e{int(entry*10):02d}_x{int(exit_t*100):03d}_w{int(weight*10):02d}_L{leverage}x"
    tasks.append({
        "task_id": f"bnb-sprint-freqai-{param_id}-20260621",
        "task_type": "freqtrade_min_backtest",
        "target_node": "local-02",
        "priority": 100, "protected": True, "hot_lane": True,
        "hot_lane_asset": "BNB/USDT:USDT",
        "campaign_id": "bnb-72h-sprint-v1",
        "mode": "heavy", "task_layer": "money_task",
        "source_dimension": "profitability",
        "source_metric": "sprint_parameter_sweep",
        "params": {
            "strategy": "FreqAIBoost005Strategy",
            "pair": "BNB/USDT:USDT", "timeframe": "5m",
            "timerange": "20260401-20260620",
            "market_type": "futures", "exchange": "binanceusdm",
            "fee": 0.0004, "margin_mode": "isolated",
            "stake_amount": 100, "leverage": leverage,
            "entry_threshold": entry,
            "exit_threshold": exit_t,
            "weight_factor": weight,
            "parameter_set_id": f"bnb_sprint_{param_id}",
            "dedup_key": f"sprint_{param_id}_20260621",
            "task_source": "sprint_campaign_hub",
            "protected": True, "hot_lane": True
        },
        "expected_evidence": ["backtest_result"],
        "live_forbidden": True
    })

# Strategy 2: PTP_fixed variants (40 combos — cross-family validation)
for entry, exit_t, leverage in product(
    [0.6, 0.7, 0.8],
    [0.2, 0.3, 0.4],
    [1, 3, 5]
):
    param_id = f"ptp_e{int(entry*10):02d}_x{int(exit_t*10):02d}_L{leverage}x"
    tasks.append({
        "task_id": f"bnb-sprint-ptp-{param_id}-20260621",
        "task_type": "freqtrade_min_backtest",
        "target_node": "local-02",
        "priority": 100, "protected": True, "hot_lane": True,
        "hot_lane_asset": "BNB/USDT:USDT",
        "campaign_id": "bnb-72h-sprint-v1",
        "mode": "heavy", "task_layer": "money_task",
        "source_dimension": "profitability",
        "source_metric": "sprint_cross_family",
        "params": {
            "strategy": "PTP_fixed",
            "pair": "BNB/USDT:USDT", "timeframe": "1h",
            "timerange": "20260101-20260620",
            "market_type": "futures", "exchange": "binanceusdm",
            "fee": 0.0004, "margin_mode": "isolated",
            "stake_amount": 100, "leverage": leverage,
            "entry_threshold": entry,
            "exit_threshold": exit_t,
            "parameter_set_id": f"bnb_sprint_ptp_{param_id}",
            "dedup_key": f"sprint_ptp_{param_id}_20260621",
            "task_source": "sprint_campaign_hub",
            "protected": True, "hot_lane": True
        },
        "expected_evidence": ["backtest_result"],
        "live_forbidden": True
    })

payload = {
    "generated_at": now,
    "generated_by": "sprint_campaign_generator",
    "campaign_id": "bnb-72h-sprint-v1",
    "asset": "BNB/USDT:USDT",
    "live_forbidden": True, "deploy_forbidden": True,
    "task_count": len(tasks),
    "tasks": tasks
}

path = "/opt/quant-fabric/04_reports/ENG-BNB-72H-SPRINT-FULL-SWEEP-20260621.json"
with open(path, "w") as f:
    json.dump(payload, f, ensure_ascii=False)
print(f"Generated {len(tasks)} tasks to {path}")
print(json.dumps({"task_count": len(tasks), "freqai_combos": 200, "ptp_combos": 27, "path": path}))
