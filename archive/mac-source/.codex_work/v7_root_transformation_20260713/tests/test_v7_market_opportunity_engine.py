#!/usr/bin/env python3

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "working" / "scripts" / "v7_market_opportunity_engine.py"
NOW = "2026-07-13T10:00:00+00:00"


class V7MarketOpportunityEngineTest(unittest.TestCase):
    def fixture(self, version: str, with_recent_btc_task: bool = False) -> Path:
        root = Path(tempfile.mkdtemp(prefix="qf-v7-engine-"))
        (root / "00_root_seed").mkdir(parents=True)
        (root / "14_ledgers").mkdir(parents=True)
        (root / "04_reports").mkdir(parents=True)
        (root / "00_root_seed" / "current_root_package.json").write_text(
            json.dumps({"current_root_package_version": version}), encoding="utf-8"
        )
        (root / "14_ledgers" / "level_gate_v2.json").write_text(
            json.dumps({
                "verified_positive": 0,
                "forward_candidate": 0,
                "live_small_readiness": "NOT_READY",
            }),
            encoding="utf-8",
        )
        (root / "14_ledgers" / "execution_quality_ledger.jsonl").write_text(
            json.dumps({
                "pair": "BNB/USDT:USDT",
                "net_pnl": 1.0,
                "profit_factor": 1.1,
                "timestamp": NOW,
            }) + "\n",
            encoding="utf-8",
        )
        tasks = []
        if with_recent_btc_task:
            tasks.append({
                "task_id": "btc-coverage",
                "source_metric": "v7_asset_data_coverage",
                "status": "completed",
                "timestamp": NOW,
                "params": {"pair": "BTC/USDT:USDT", "purpose": "v7_asset_data_coverage"},
            })
        (root / "14_ledgers" / "tasks.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in tasks), encoding="utf-8"
        )
        symbols = {}
        for pair, symbol in (
            ("BNB/USDT:USDT", "BNBUSDT"),
            ("BTC/USDT:USDT", "BTCUSDT"),
            ("ETH/USDT:USDT", "ETHUSDT"),
        ):
            symbols[pair] = {
                "pair": pair,
                "symbol": symbol,
                "identity_ok": True,
                "status": "TRADING",
                "contract_type": "PERPETUAL",
                "quote_asset": "USDT",
                "margin_asset": "USDT",
            }
        (root / "04_reports" / "binance_usdm_market_capability_v7.json").write_text(
            json.dumps({"fetched_at": NOW, "symbols": symbols}), encoding="utf-8"
        )
        return root

    def run_engine(self, root: Path) -> dict:
        env = dict(os.environ, QF_ROOT=str(root), V7_NOW=NOW)
        completed = subprocess.run(
            ["python3", str(ENGINE), "--cached-market"],
            check=True,
            text=True,
            capture_output=True,
            env=env,
        )
        return json.loads(completed.stdout)

    def test_v6_is_shadow_and_emits_no_candidate(self):
        state = self.run_engine(self.fixture("V6.0"))
        self.assertEqual(state["mode"], "SHADOW")
        self.assertEqual(state["opportunity_candidates"], [])

    def test_v7_emits_only_low_cost_challenger_coverage(self):
        state = self.run_engine(self.fixture("V7.0"))
        self.assertEqual(state["mode"], "ACTIVE")
        self.assertEqual(state["hot_asset"], "BNB/USDT:USDT")
        bnb_coverage = state["asset_roles"]["BNB/USDT:USDT"]["data_coverage"]
        self.assertEqual(
            bnb_coverage["status"],
            "CANONICAL_EVIDENCE_PRESENT_COVERAGE_NOT_RECHECKED",
        )
        self.assertEqual(bnb_coverage["coverage_assertion"], "UNKNOWN_NOT_RECHECKED")
        self.assertFalse(bnb_coverage["terminal_observed"])
        self.assertEqual(
            {row["target_pair"] for row in state["opportunity_candidates"]},
            {"BTC/USDT:USDT", "ETH/USDT:USDT"},
        )
        self.assertTrue(all(row["research_only"] for row in state["opportunity_candidates"]))
        self.assertEqual(state["hard_gates"]["verified_positive"], 0)

    def test_recent_terminal_task_enforces_24_hour_cooldown(self):
        state = self.run_engine(self.fixture("V7.0", with_recent_btc_task=True))
        self.assertEqual(
            [row["target_pair"] for row in state["opportunity_candidates"]],
            ["ETH/USDT:USDT"],
        )


if __name__ == "__main__":
    unittest.main()
