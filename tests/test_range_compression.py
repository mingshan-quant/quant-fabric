"""Test the registered range-compression strategy and its append-only handoff."""
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core/producer"))
import continuing_plan as C


def strategy(arm):
    path = ROOT / "producer/research_profiles" / f"range_compression_{arm}.json"
    profile = C.research_configuration(json.loads(path.read_bytes()))
    _, param, fast, slow, roi, stop = profile["coordinates"][0]
    row = dict(param_id=param, ema_fast=fast, ema_slow=slow, minimal_roi=roi, stoploss=stop)
    sdk = ModuleType("freqtrade.strategy")
    sdk.IStrategy = object
    namespace = {}
    with patch.dict(sys.modules, {"freqtrade": ModuleType("freqtrade"), "freqtrade.strategy": sdk}):
        exec(C.research_strategy(row, "Test", profile), namespace)
    return namespace["QFThinTest"]()


def sample_bars():
    bars = pd.DataFrame(dict(date=pd.date_range("2025-01-01", periods=54, freq="h", tz="UTC"),
                             open=100., high=101., low=99., close=100., volume=10.))
    bars.loc[:23, ["high", "low"]] = [120., 80.]
    bars.loc[48, ["high", "close"]] = [104., 103.]
    return bars


def signal_at_event(strategy, bars):
    candles = strategy.populate_indicators(bars.copy(), {})
    signals = strategy.populate_entry_trend(candles, {})
    event = signals.loc[signals["date"] == pd.Timestamp("2025-01-03 00:00", tz="UTC")].iloc[0]
    return int(event["enter_long"]), int(event["enter_short"])


class RangeCompression(unittest.TestCase):
    def test_shared_events_and_exit_from_fill_time(self):
        up = sample_bars()
        down = up.copy()
        down.loc[48, ["low", "close"]] = [96., 97.]
        trade = SimpleNamespace(open_date_utc=up.at[49, "date"])
        for arm, rising, falling in (("continuation", (1, 0), (0, 1)), ("fade", (0, 1), (1, 0))):
            with self.subTest(arm=arm):
                algo = strategy(arm)
                self.assertEqual(signal_at_event(algo, up), rising)
                self.assertEqual(signal_at_event(algo, down), falling)
                self.assertEqual(signal_at_event(algo, up.iloc[:49]), rising)
                for elapsed, due in ((timedelta(hours=12, seconds=-1), False), (timedelta(hours=12), True)):
                    self.assertEqual(bool(algo.custom_exit("BTC/USDT:USDT", trade,
                                          trade.open_date_utc + elapsed, 100., 0.)), due)

    def test_incomplete_bars_and_nonbreakouts(self):
        bars = sample_bars()
        algo = strategy("continuation")
        for column, row, value in (("volume", 0, 0.), ("volume", 48, 0.),
                                   ("close", 48, 101.), ("low", 20, -1.), ("high", 48, 99.)):
            with self.subTest(column=column, row=row, value=value):
                changed = bars.copy()
                changed.at[row, column] = value
                self.assertEqual(signal_at_event(algo, changed), (0, 0))
        boundary = bars.copy()
        boundary.loc[:23, ["high", "low"]] = [112.5, 100.]
        boundary.loc[24:47, ["high", "low"]] = [106.25, 100.]
        boundary.loc[48, ["high", "close"]] = [108., 107.]
        self.assertEqual(signal_at_event(algo, boundary), (1, 0))
        uncompressed = bars.copy()
        uncompressed.loc[:23, ["high", "low"]] = [101., 99.]
        self.assertEqual(signal_at_event(algo, uncompressed), (0, 0))
        duplicate = pd.concat([bars.iloc[:15], bars.iloc[14:]], ignore_index=True)
        for changed in (bars.drop(index=14).reset_index(drop=True), duplicate):
            self.assertEqual(signal_at_event(algo, changed), (0, 0))
        for offset, expected in ((pd.Timedelta(hours=1), [1, 0]), (pd.Timedelta(minutes=30), [0, 0])):
            shifted = bars.copy()
            shifted["date"] += offset
            signals = algo.populate_entry_trend(algo.populate_indicators(shifted, {}), {})
            self.assertEqual(signals.loc[48, ["enter_long", "enter_short"]].tolist(), expected)

    def test_cli_append_preserves_last_accepted_cursor(self):
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            slot = root / C.NODE_RESEARCH_PATH
            slot.parent.mkdir()
            previous = root / "old.json"
            cmd = [sys.executable, str(ROOT / "tools/build_research_queue.py")]
            subprocess.run(cmd + [str(previous)], check=True, capture_output=True)
            subprocess.run(cmd + ["--with-range-compression", str(slot)], check=True, capture_output=True)
            self.assertEqual(sha256(previous.read_bytes()).hexdigest(),
                             "240a0d70224c19a0b5d87aeb81002a3b9adf27490bf584aa79c06b0d41f845fc")
            prior = json.loads(previous.read_bytes())["profiles"]
            entries = C.research_queue(root)
            self.assertEqual(prior, entries[:4])
            self.assertEqual(len({entry["sha256"] for entry in entries}), 6)
            cursor = prior[-1]
            for expected in entries[4:]:
                selected = C.next_node_research(root, cursor)
                self.assertEqual(selected, expected)
                self.assertEqual(C.next_node_research(root, cursor), expected)
                frozen = root / C.freeze_node_research(root, selected)
                self.assertEqual(json.loads(frozen.read_bytes()), expected["value"])
                cursor = selected
            self.assertIsNone(C.next_node_research(root, cursor))
