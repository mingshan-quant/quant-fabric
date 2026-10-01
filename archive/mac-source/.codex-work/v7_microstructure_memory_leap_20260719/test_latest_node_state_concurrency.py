#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Isolated concurrency regression for latest_node_state read/merge/write."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SOURCE = Path(
    "/opt/quant-fabric/04_reports/"
    "CODEX-V7-MICROSTRUCTURE-MEMORY-LEAP-20260719/"
    "staging_cloud_hub_api_main.py"
)

spec = importlib.util.spec_from_file_location("cloud_hub_api_concurrency_test", SOURCE)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

rounds = 100
with tempfile.TemporaryDirectory(prefix="qf-node-state-lock-") as tmp:
    root = Path(tmp)
    module.LATEST_NODE_STATE = root / "latest_node_state.json"
    module.LATEST_NODE_STATE_LOCK = root / "latest_node_state.json.lock"
    module.NODES_LEDGER = root / "nodes.jsonl"
    module.HEARTBEATS_LEDGER = root / "heartbeats.jsonl"
    module.NODES_LEDGER.write_text("", encoding="utf-8")
    module.HEARTBEATS_LEDGER.write_text("", encoding="utf-8")

    for index in range(rounds):
        module.LATEST_NODE_STATE.write_text(
            json.dumps({"workers": {}}),
            encoding="utf-8",
        )
        module._NODE_STATE_CACHE = {}
        module._NODE_STATE_CACHE_STAT = None
        barrier = threading.Barrier(2)

        def update(node_id: str) -> None:
            barrier.wait(timeout=5)
            module.update_latest_node_state(
                node_id,
                {
                    "event": "heartbeat",
                    "node_id": node_id,
                    "sequence": index,
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(update, "local-01"),
                pool.submit(update, "local-02"),
            ]
            for future in futures:
                future.result(timeout=5)

        workers = module.load_latest_node_state_file()
        assert set(workers) == {"local-01", "local-02"}, workers
        assert workers["local-01"]["sequence"] == index
        assert workers["local-02"]["sequence"] == index

print(
    json.dumps(
        {
            "status": "PASS",
            "rounds": rounds,
            "expected_workers": ["local-01", "local-02"],
            "lost_updates": 0,
        },
        sort_keys=True,
    )
)
