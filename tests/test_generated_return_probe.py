"""CPU-only calls to the same hourly rule methods; no keys, exchange or order API."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from producer import frozen_return_paper_strategy, generated_return_probe as probe, historical_return_strategy
from producer.freqai_research import digest


class GeneratedReturnProbe(unittest.TestCase):
    def setUp(self):
        base = Path(historical_return_strategy.__file__).read_text()
        paper = Path(frozen_return_paper_strategy.__file__).read_text()
        # Reuse the paper generator's v2 membership change for this synthetic callback fixture.
        self.assertEqual(paper.count("pair != self._pair"), 1)
        source = base + "\n" + paper.replace("pair != self._pair", "pair not in self._pairs")
        self.pair = "ETH/USDT:USDT"
        self.start = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.sample_end = self.start + timedelta(hours=10)
        self.paper_end = self.start + timedelta(hours=20)
        binding = dict(parents={self.pair: {}}, start=self.start.isoformat(),
                       sample_end=self.sample_end.isoformat(), paper_end=self.paper_end.isoformat())
        rendered = probe._source(source, {"lookback_hours": 2, "hold_hours": 2, "threshold": .15}, binding)
        namespace = {}
        exec(compile(rendered, "<synthetic-frozen-rule>", "exec"), namespace)
        self.rule = namespace[probe.STRATEGY_CLASS]({})

    def signals(self, closes, asof):
        df = pd.DataFrame({"date": pd.date_range(end=asof-timedelta(hours=1), periods=4, freq="h"),
                           "close": closes, "volume": np.zeros(4)})
        return self.rule.populate_entry_trend(self.rule.populate_indicators(df, {}), {"pair": self.pair})

    def test_closed_return_delays_current_close_and_requires_correct_clock_and_pair(self):
        before = self.signals([100, 100, 116, 50], self.start - timedelta(hours=1))
        yes = self.signals([100, 100, 116, 50], self.start)
        no = self.signals([100, 100, 114, 150], self.start)
        self.assertEqual([int(df.enter_long.iloc[-1]) for df in (before, yes, no)], [0, 1, 0])
        self.rule.dp = SimpleNamespace(get_analyzed_dataframe=lambda *args: (yes, None))

        def allowed(pair, side, at):
            return self.rule.confirm_trade_entry(pair, "limit", 1, 100, "GTC", at, None, side)

        self.assertTrue(allowed(self.pair, "long", self.start))
        self.assertFalse(allowed("OTHER/USDT:USDT", "long", self.start))
        self.assertFalse(allowed(self.pair, "short", self.start))
        self.assertFalse(allowed(self.pair, "long", self.start + timedelta(hours=1)))
        self.assertNotIn("do_predict", yes)
        self.assertNotIn("&-return_60m", yes)

    def test_earlier_sampling_cutoff_preserves_existing_trade_exit(self):
        self.assertEqual(int(self.signals([100, 100, 116, 100], self.sample_end).enter_long.iloc[-1]), 0)
        self.assertFalse(self.rule.check_entry_timeout(self.pair, None, None,
                                                      self.sample_end - timedelta(seconds=1)))
        self.assertTrue(self.rule.check_entry_timeout(self.pair, None, None, self.sample_end))
        trade = SimpleNamespace(open_date_utc=self.sample_end - timedelta(hours=1))
        self.assertIsNone(self.rule.custom_exit(self.pair, trade, self.sample_end, 100, 0))
        self.assertEqual(self.rule.custom_exit(self.pair, trade, self.sample_end + timedelta(hours=1), 100, 0),
                         "historical_return_duration")

    def test_wrong_registration_pin_rejected_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "return_cost_probe_prereg_pin"):
            probe.render(b"not a record", {}, expected_prereg_sha256="0" * 64,
                         authorization_source="SYNTHETIC")

    def test_rehashing_an_unreviewed_strategy_does_not_make_it_executable(self):
        originals = {name: b"unreviewed" for name in probe.ORIGINAL_PINS}
        parent = {pin: digest(originals[name]) for name, pin in probe.ORIGINAL_PINS.items()}
        purpose = "OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC"
        trial = dict(experiment_id="SYNTHETIC", classification="FORWARD_PREREGISTRATION",
                     family="GENERATED_PAST_RETURN_1H", purpose=purpose, economic_qualification="NOT_GRANTED",
                     at="2026-12-31T00:00:00Z", parent_paper=parent,
                     execution_cost_sampling=dict(purpose=purpose, authorization_source="SYNTHETIC",
                         entry_sizing="VENUE_MINIMUM", start="2027-01-01T00:00:00Z", end="2027-01-02T00:00:00Z"))
        row = dict(experiment_id="SYNTHETIC", classification="FREQAI_EXPERIMENT", result=trial)
        row["record_id"] = digest(row)
        raw = json.dumps(row, sort_keys=True).encode()
        with self.assertRaisesRegex(ValueError, "return_cost_probe_unsupported_paper_source"):
            probe.render(raw, originals, expected_prereg_sha256=digest(raw), authorization_source="SYNTHETIC")
