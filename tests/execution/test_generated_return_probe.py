"""CPU-only calls to the same hourly rule methods; no keys, exchange or order API."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from producer import frozen_return_paper_strategy, generated_return_probe as probe
from producer.historical_return_strategy import from_candidate
from producer.freqai_research import digest


# Original callbacks from the registered v2 paper strategy (a2774131).
# Its historical and forward clocks are independent of subsequent research revisions.
FROZEN_HISTORICAL_CALLBACKS = '''class QFHistoricalReturn:
    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(dataframe["date"])
        if dates.tz is None or dates.has_duplicates or not dates.is_monotonic_increasing:
            raise ValueError("historical_return_candle_clock")
        close = pd.to_numeric(dataframe["close"], errors="coerce")
        # Volume is absent from the frozen price expression, including on
        # a valid closed bar whose volume is zero.
        recent, past = close.shift(1), close.shift(1 + self.lookback_hours)
        clocks = dataframe["date"]
        contiguous = (clocks - clocks.shift(1)).eq(pd.Timedelta(hours=1))
        contiguous &= (clocks.shift(1) - clocks.shift(1 + self.lookback_hours)).eq(
            pd.Timedelta(hours=self.lookback_hours))
        valid = contiguous & np.isfinite(recent) & np.isfinite(past) & recent.gt(0) & past.gt(0)
        dataframe["closed_return"] = (recent / past - 1).where(valid)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        # Freqtrade consumes the signal on the next bar. An opportunity whose
        # fixed exit cannot be observed inside the window is censored.
        known_exit = dataframe["date"] + pd.Timedelta(hours=1 + self.hold_hours) < self.end
        dataframe["enter_long"] = (known_exit & dataframe["closed_return"].gt(self.threshold)).astype(int)
        dataframe["enter_tag"] = "historical_delayed_closed_return"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        if current_time >= trade.open_date_utc + timedelta(hours=self.hold_hours):
            return "historical_return_duration"
        return None
'''


class GeneratedReturnProbe(unittest.TestCase):
    def test_reading_the_strategy_identity_does_not_load_exchange_or_signing_libraries(self):
        import subprocess
        import sys
        source = """
import sys
from producer.generated_return_probe import STRATEGY_CLASS
assert STRATEGY_CLASS == "QFFrozenReturnCostProbe"
assert not {"freqtrade.strategy", "ccxt", "cryptography"}.intersection(sys.modules)
"""
        subprocess.run([sys.executable, '-B', '-c', source], check=True,
                       cwd=Path(__file__).resolve().parents[1])

    def setUp(self):
        base = FROZEN_HISTORICAL_CALLBACKS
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


class RegisteredFeePolicy(unittest.TestCase):
    def test_signed_fee_contract_uses_exact_plan_bytes_and_three_execution_inputs(self):
        from executor.current_commission import read_policy
        from executor.live_first_entry_v1 import holdout_candidate_sha256, probe_plan
        from producer.contract_v1 import canonical, sha256
        files = {"strategy.py": b"class Frozen: pass", "params.json": b"{}\n",
                 "config_fragment.json": b'{"pairs":["ETH/USDT:USDT"]}'}
        file_pins = {name: sha256(body) for name, body in files.items()}
        sampling = dict(start="2026-11-30T16:00:00Z", end="2027-02-28T06:00:00Z",
                        purpose="OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC", entry_sizing="VENUE_MINIMUM",
                        authorization_source="isolated")
        pairs = ["ETH/USDT:USDT"]
        row = dict(record_id="a"*64, experiment_id="fixture", result=dict(pairs=pairs, execution_cost_sampling=sampling))
        prereg = canonical(row)
        plan = dict(sampling, schema="qf.live.cost-probe-plan.v1", experiment_id=row["experiment_id"],
                    origin_trial_record_id=row["record_id"], prereg_sha256=sha256(prereg),
                    candidate_sha256=holdout_candidate_sha256(files), pairs=pairs)
        plan["start"] = "2026-12-02T00:00:00Z"
        query = dict(account_scope=["LIVE","binance","fixture"], reader_source_commit="b"*40)
        def bind(raw, pin=None):
            return probe.registered_fee_policy(raw, pin or sha256(raw), prereg, file_pins, query, "research-01")
        # Root checks the original bytes, including any legitimate whitespace.
        raw = json.dumps(plan, indent=1).encode()
        self.assertEqual(probe_plan(raw), plan)
        result = bind(raw)
        self.assertEqual(read_policy(result, scope=query["account_scope"], pairs=pairs, producer="research-01"),result)
        self.assertEqual((result["plan_sha256"],result["plan_valid_until"]), (sha256(raw),plan["end"]))
        for reason, changes in (("binding", {"prereg_sha256":"d"*64}), ("binding", {"candidate_sha256":"0"*64}),
                                ("binding", {"pairs":[]}), ("binding", {"package_sha256":"e"*64}),
                                ("window", {"start":"2020-01-01T00:00:00Z"})):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "fee_plan_"+reason):
                bind(canonical(dict(plan, **changes)))
        with self.assertRaisesRegex(ValueError,"fee_plan_original"):
            bind(raw, sha256(canonical(plan)))
        with self.assertRaisesRegex(ValueError,"utc_z_required"):
            bind(canonical(dict(plan, start="2026-12-02 00:00:00Z")))


    def test_ft11_registered_fee_plan_requires_the_new_engine_in_both_originals(self):
        from producer.contract_v1 import canonical, sha256
        scope = dict(start="2026-12-02T00:00:00Z", end="2026-12-03T00:00:00Z",
                     purpose="OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC",
                     authorization_source="fixture", entry_sizing="VENUE_MINIMUM")
        pins = {k: sha256(k.encode()) for k in ("strategy.py", "params.json", "config_fragment.json")}
        row = dict(record_id="a"*64, experiment_id="test", result=dict(parent_paper={"engine":"2026.11"},
                   pairs=["ETH/USDT:USDT"], execution_cost_sampling=scope))
        prereg = canonical(row)
        plan = dict(scope, schema="qf.live.cost-probe-plan.v2", engine="2026.11", experiment_id="test",
                    origin_trial_record_id=row["record_id"], prereg_sha256=sha256(prereg),
                    candidate_sha256=sha256(canonical(pins)), pairs=row["result"]["pairs"])
        query = dict(account_scope=["LIVE","binance","fixture"], reader_source_commit="b"*40)
        def bind(value, registration):
            blob = canonical(value)
            return probe.registered_fee_policy(blob, sha256(blob), registration, pins, query, "research-01")
        self.assertEqual(bind(plan, prereg)["plan_sha256"],sha256(canonical(plan)))
        for version, registration in (("2026.10", prereg), ("2026.11", canonical(dict(row, result={
                k:v for k,v in row["result"].items() if k!="parent_paper"})))):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError,"fee_plan_binding"):
                bind(dict(plan, engine=version, prereg_sha256=sha256(registration)), registration)
        legacy = dict(plan, schema="qf.live.cost-probe-plan.v1")
        legacy.pop("engine")
        with self.assertRaisesRegex(ValueError,"fee_plan_binding"):
            bind(legacy, prereg)

    def test_capture_identifies_the_new_independent_official_arm_from_frozen_bytes(self):
        from producer.node_runtime_v1 import LOCAL_IMAGE, LOCAL_IMAGE_11
        self.assertEqual(probe.original_paper_engine({}), ("2026.10", LOCAL_IMAGE))
        transition = dict(engine="2026.11", image=LOCAL_IMAGE_11, scope="NEW_INDEPENDENT_NATIVE_BOOK",
                          predecessor_freeze="1"*64)
        self.assertEqual(probe.original_paper_engine({"engine_transition":transition}), ("2026.11", LOCAL_IMAGE_11))
        for changed in ({"image": LOCAL_IMAGE}, {"engine": "2026.10"}, {"scope": "HOLDOUT"},
                        {"predecessor_freeze": ""}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError,"paper_engine_transition"):
                probe.original_paper_engine({"engine_transition":dict(transition, **changed)})


class ParentMembership(unittest.TestCase):
    def setUp(self):
        # The four registered parents omit the interval list. This BNB example
        # keeps the actual content pin, split, clock and expression from its parent.
        self.pair = 'BNB/USDT:USDT'
        self.window = dict(start='2024-02-01T00:00:00Z', end='2024-12-23T00:00:00Z')
        self.context = dict(split=dict(windows=[self.window]),
            universe_content_sha256='06a7dba7097171df44b9b2c059ca1efe6f82502fce9fa19c74936b2db944ab3b')
        self.interval = dict(symbol='BNBUSDT', start='2024-01-04T00:00:00Z', end='2024-12-27T01:00:00Z')
        self.settings = dict(lookback_hours=672, hold_hours=96, threshold=.15)
        self.candidate = dict(grammar_version='typed_expression/v1', cross_sectional=False, baseline='flat',
            observation_clock_seconds=3600, decision_delay_seconds=3600,
            data_visibility_policy='closed_and_available_at_decision_no_future_revisions',
            expression=dict(op='gt', args=[
                dict(op='past_return', duration_seconds=672*3600, args=[dict(op='field', name='close')]),
                dict(op='const', type='ratio', value=.15)]),
            holding_rule=dict(kind='elapsed_duration', duration_seconds=96*3600, label_window_seconds=96*3600,
                              expiry_policy='censor', unfilled_exit_policy='unresolved'),
            symbol='BNBUSDT', trial_id='synthetic-trial', candidate_id='synthetic-candidate',
            frozen_context=self.context)

    def verify(self, candidate):
        def pin(text):
            return dict(sha256=digest(text.encode()), bytes=len(text.encode()))
        text = json.dumps(candidate)
        candidate_ref = pin(text)
        plan = json.dumps(dict(generated_candidate=candidate_ref, recipe_identity=dict(
            generator_mechanism=candidate['candidate_id'], strategy='QFHistoricalReturn',
            timeframe='1h', pair=self.pair, return_settings=self.settings)))
        member = dict(parent_plan=pin(plan), parent_candidate=candidate_ref,
                      parent_trial_id=candidate['trial_id'], candidate_id=candidate['candidate_id'])
        probe._verify_pair(self.pair, member, plan, text, self.settings)

    def test_full_dependency_window_requires_original_content_pin(self):
        with self.assertRaisesRegex(ValueError, 'historical_return_entry_membership_missing'):
            from_candidate(self.candidate)
        self.verify(self.candidate)
        self.verify(dict(self.candidate, dependency_membership_intervals=[self.interval]))
        self.assertNotIn('dependency_membership_intervals', self.candidate)
        self.context['universe_content_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'historical_return_entry_membership_identity'):
            self.verify(self.candidate)
        del self.context['universe_content_sha256']
        with self.assertRaisesRegex(ValueError, 'return_cost_probe_parent_membership_pin'):
            self.verify(self.candidate)

    def test_partial_membership_cannot_render_as_full_even_if_content_is_repinned(self):
        partial = dict(self.interval, end='2024-07-01T00:00:00Z')
        content = dict(membership_intervals=[partial], coverage='UNKNOWN')
        self.context['universe_content_sha256'] = digest(json.dumps(
            content, sort_keys=True, separators=(',', ':')).encode())
        complete = dict(self.candidate, dependency_membership_intervals=[partial])
        self.assertIn('entry_windows_ms', from_candidate(complete))
        with self.assertRaisesRegex(ValueError, 'return_cost_probe_parent_rule'):
            self.verify(complete)
        with self.assertRaisesRegex(ValueError, 'historical_return_entry_membership_identity'):
            self.verify(self.candidate)
