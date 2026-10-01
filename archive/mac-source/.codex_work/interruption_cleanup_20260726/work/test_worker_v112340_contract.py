#!/usr/bin/env python3
import importlib.util
from pathlib import Path


source = Path(__file__).with_name("local_worker_client.py")
spec = importlib.util.spec_from_file_location("local_worker_client_v112340", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

worker = module.LocalWorker
assert module.VERSION == "1.1.23.40"
assert worker._date_list_for_range(None, "2026-07-10", "20260712") == [
    "2026-07-10",
    "2026-07-11",
    "2026-07-12",
]
assert worker._is_backtest_result_file(None, "backtest-result-canary.zip")
assert not worker._is_backtest_result_file(
    None, "feature-sidecar-binance_usdm_daily_metrics.json"
)
assert "*.json" not in worker._backtest_result_patterns(None)

print("worker V1.1.23.40 input/export contract: PASS")
