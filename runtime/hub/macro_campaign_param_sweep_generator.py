#!/usr/bin/env python3
"""BNB Macro-Campaign Stage 2: generate 48 parameter sweep tasks payload."""
import json
from datetime import datetime, timezone

now = datetime.now(timezone.utc).isoformat()
tasks = []
idx = 1

for entry in [0.5, 0.6, 0.7, 0.8]:
    for exit_t in [0.2, 0.3, 0.4, 0.5]:
        for weight in [0.6, 0.8, 1.0]:
            param_id = f"e{int(entry*10):02d}_x{int(exit_t*10):02d}_w{int(weight*10):02d}"
            tasks.append({
                "task_id": f"bnb-macro-stage2-param-{param_id}-20260621",
                "task_type": "freqtrade_min_backtest",
                "target_node": "local-02",
                "priority": 100,
                "protected": True,
                "hot_lane": True,
                "hot_lane_asset": "BNB/USDT:USDT",
                "campaign_id": "bnb-macro-landscape-v1-20260621",
                "mode": "heavy",
                "task_layer": "money_task",
                "source_dimension": "profitability",
                "source_metric": "macro_campaign_parameter_sweep",
                "params": {
                    "strategy": "FreqAIBoost005Strategy",
                    "pair": "BNB/USDT:USDT",
                    "timeframe": "5m",
                    "timerange": "20260401-20260620",
                    "market_type": "futures",
                    "exchange": "binanceusdm",
                    "fee": 0.0004,
                    "margin_mode": "isolated",
                    "stake_amount": 100,
                    "entry_threshold": entry,
                    "exit_threshold": exit_t,
                    "weight_factor": weight,
                    "parameter_set_id": f"bnb_param_{param_id}_v1",
                    "dedup_key": f"macro_s2_{param_id}_20260621",
                    "expected_evidence": ["profit_total_abs", "net_after_fee", "profit_factor", "winrate"],
                    "protected": True,
                    "hot_lane": True,
                    "task_source": "macro_campaign_hub"
                },
                "expected_evidence": ["backtest_result", "parameter_comparison"],
                "live_forbidden": True
            })
            idx += 1

payload = {
    "generated_at": now,
    "generated_by": "macro_campaign_param_sweep_generator",
    "campaign_id": "bnb-macro-landscape-v1-20260621",
    "stage": 2,
    "stage_name": "parameter_sweep",
    "asset": "BNB/USDT:USDT",
    "live_forbidden": True,
    "deploy_forbidden": True,
    "task_count": len(tasks),
    "parameter_grid": {
        "entry_threshold": [0.5, 0.6, 0.7, 0.8],
        "exit_threshold": [0.2, 0.3, 0.4, 0.5],
        "weight_factor": [0.6, 0.8, 1.0]
    },
    "tasks": tasks
}

path = "/opt/quant-fabric/04_reports/ENG-BNB-MACRO-STAGE2-PARAM-SWEEP-20260621.json"
with open(path, "w") as f:
    json.dump(payload, f, ensure_ascii=False, indent=2)
print(f"Generated {len(tasks)} tasks to {path}")
print(json.dumps({"task_count": len(tasks), "path": path}))
