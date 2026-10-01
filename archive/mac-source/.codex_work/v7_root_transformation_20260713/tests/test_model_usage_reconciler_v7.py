#!/usr/bin/env python3

import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "working" / "scripts" / "model_actual_usage_reconciler.py"


class ModelUsageReconcilerV7Test(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="qf-model-usage-"))
        db = self.root / "09_configs" / "hermes" / "state.db"
        db.parent.mkdir(parents=True)
        connection = sqlite3.connect(db)
        connection.execute(
            """CREATE TABLE sessions (
            id TEXT, source TEXT, model TEXT, started_at REAL, ended_at REAL,
            message_count INTEGER, tool_call_count INTEGER, input_tokens INTEGER,
            output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
            reasoning_tokens INTEGER, billing_provider TEXT, billing_mode TEXT,
            estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT,
            cost_source TEXT, title TEXT, api_call_count INTEGER)"""
        )
        connection.execute(
            "INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "s1", "test", "deepseek-v4-pro", time.time(), None,
                1, 1, 1000, 200, 2000, 0, 100, "deepseek", "token",
                None, None, "estimated", "test", "diagnosis", 1,
            ),
        )
        connection.commit()
        connection.close()
        ledgers = self.root / "14_ledgers"
        ledgers.mkdir(parents=True)
        (ledgers / "deepseek_pricing_snapshot_v6.json").write_text(json.dumps({
            "models": {
                "deepseek-v4-pro": {
                    "input_cache_hit": 0.025,
                    "input_cache_miss": 3.0,
                    "output": 6.0,
                }
            }
        }), encoding="utf-8")

    def run_reconcile(self) -> dict:
        completed = subprocess.run(
            ["python3", str(SCRIPT)],
            check=True,
            text=True,
            capture_output=True,
            env=dict(os.environ, QF_ROOT=str(self.root)),
        )
        return json.loads(completed.stdout)

    def test_long_session_counter_growth_is_not_permanently_deduped(self):
        first = self.run_reconcile()
        self.assertEqual(first["new_trace_rows"], 1)
        self.assertAlmostEqual(first["estimated_cost_cny"], 0.00425)

        connection = sqlite3.connect(self.root / "09_configs" / "hermes" / "state.db")
        connection.execute(
            "UPDATE sessions SET input_tokens=2000, cache_read_tokens=4000, output_tokens=500 WHERE id='s1'"
        )
        connection.commit()
        connection.close()
        second = self.run_reconcile()
        self.assertEqual(second["new_trace_rows"], 1)
        self.assertAlmostEqual(second["estimated_cost_cny"], 0.0091)

        lines = (self.root / "14_ledgers" / "model_value_trace.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        delta = json.loads(lines[-1])["delta"]
        self.assertEqual(delta["input_tokens"], 1000)
        self.assertEqual(delta["cache_read_tokens"], 2000)
        self.assertEqual(delta["output_tokens"], 300)


if __name__ == "__main__":
    unittest.main()
