"""Shared-opportunity study on two immutable native catalogue profiles."""
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core/producer"))
import continuing_plan as C


class LiquidityWickTest(unittest.TestCase):
    def test_same_opportunities_and_independent_recipe_ids(self):
        dates = pd.date_range("2025-01-01", periods=54, freq="h", tz="UTC")
        bars = pd.DataFrame(dict(date=dates, open=100., close=100., high=101., low=99., volume=10.))
        bars.loc[24, ["low", "volume"]] = [90., 20.]
        bars.loc[48, ["high", "volume"]] = [110., 20.]
        identities = set()
        methods = []
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / C.NODE_RESEARCH_PATH
            path.parent.mkdir()
            previous = None
            for name in ("absorption", "continuation"):
                path.write_bytes((ROOT / "producer/research_profiles" / f"liquidity_wick_{name}.json").read_bytes())
                configuration = C.next_node_research(root, previous)
                frozen = root/C.freeze_node_research(root, configuration)
                method = json.loads(frozen.read_bytes())["comparison_sprint"]
                self.assertEqual(method.pop("arm"), f"liquidity_wick_{name}")
                methods.append(method)
                self.assertIsNone(C.next_node_research(root, configuration))
                previous = configuration
                members = C.research_catalogue(root, dict(research_configuration=configuration["value"],
                    manifest={"identity": {"research_configuration": configuration}}, input_version="fixture"))["identity"]["members"]
                self.assertEqual(len(members), 1)
                self.assertEqual(members[0]["execution_pairs"], ["BTC/USDT:USDT", "ETH/USDT:USDT"])
                identities.add(members[0]["mechanism_semantic_sha256"])
                namespace = {}
                sdk = ModuleType("freqtrade.strategy")
                sdk.IStrategy = object
                with patch.dict(sys.modules, {"freqtrade": ModuleType("freqtrade"), "freqtrade.strategy": sdk}):
                    exec(C.research_strategy(members[0]["row"], "Test", configuration["value"]), namespace)
                strategy = namespace["QFThinTest"]()
                def signals(data):
                    frame = strategy.populate_indicators(data.copy(), {})
                    frame = strategy.populate_entry_trend(frame, {})
                    return strategy.populate_exit_trend(frame, {})
                result = signals(bars)
                self.assertEqual(result.enter_long.sum(), 1)
                self.assertEqual(result.enter_short.sum(), 1)
                self.assertEqual(result.at[24, "enter_long"], int(name == "absorption"))
                self.assertEqual(result.at[48, "enter_long"], int(name == "continuation"))
                self.assertEqual(result.at[26, "exit_long"], 1)
                # A confirmed bar is acted on at the following open. The fee
                # conclusion depends on actual fills and settlement times.
                shifted = bars.copy()
                shifted["date"] += pd.Timedelta(hours=4)
                def holding_hours(market):
                    sig = signals(market).reset_index(drop=True)
                    event = sig.index[sig["lower_wick"]][0]
                    exit_bar = sig.index[(sig.index > event) & sig.exit_long.eq(1)][0]
                    return (sig.date[event + 1].hour, sig.date[exit_bar + 1].hour)
                self.assertEqual(holding_hours(shifted), (5, 7))
                # If the 06:00 exit signal is missing, the 08:00 settlement
                # falls inside the simulated holding interval.
                self.assertEqual(holding_hours(shifted.drop(index=26)), (5, 11))
                self.assertEqual(signals(bars.iloc[:25]).at[24, "enter_long"], result.at[24, "enter_long"])
                self.assertFalse(signals(bars.drop(index=12)).at[24, "lower_wick"])
                broken = bars.copy()
                broken.loc[20, "volume"] = 0
                self.assertFalse(signals(broken).at[24, "lower_wick"])
                with_duplicate = pd.concat([bars.iloc[:12], bars.iloc[11:]], ignore_index=True)
                self.assertFalse(signals(with_duplicate).at[25, "lower_wick"])
                self.assertTrue(signals(with_duplicate).at[49, "upper_wick"])
                config = json.loads(path.read_text())
                config["liquidity_wick"] = "RETUNE"
                with self.assertRaisesRegex(ValueError, "liquidity_wick_profile"):
                    C.research_configuration(config)
        self.assertEqual(len(identities), 2)
        self.assertEqual(methods[0], methods[1])
