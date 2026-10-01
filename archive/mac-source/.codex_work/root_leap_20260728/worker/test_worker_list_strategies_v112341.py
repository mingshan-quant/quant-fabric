#!/usr/bin/env python3
import importlib.util
from pathlib import Path


SOURCE = Path(__file__).with_name("local_worker_client.py")
spec = importlib.util.spec_from_file_location("worker_v112341", SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

worker = object.__new__(module.LocalWorker)
long_name = "BNBPositioningFlowConfirmationPositioningConfirmedContinuation1888C4D2F7V2"

exact = {"returncode": 0, "stdout": f"QuantFabricSampleStrategy\n{long_name}\n", "stderr": ""}
truncated = {"returncode": 0, "stdout": f"{long_name[:50]}...\n", "stderr": ""}
error = {"returncode": 1, "stdout": f"{long_name}\n", "stderr": "load failed"}

assert worker._strategy_is_listed(exact, long_name)
assert not worker._strategy_is_listed(truncated, long_name)
assert not worker._strategy_is_listed(error, long_name)
worker._freqtrade_command = lambda layout, *args: list(args)
command = worker._list_strategies_command({}, "--userdir", "D:/freqtrade/user_data")
assert command[:2] == ["list-strategies", "--one-column"]
assert module.VERSION == "1.1.23.41"

print("PASS worker_list_strategies_one_column_exact_v112341")
