"""Deterministic L0 kernels/capacity; synthetic prices are never real research."""
from collections import Counter
from copy import deepcopy
from dataclasses import FrozenInstanceError
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import l0_vectorized_v1 as L
try:
    import numpy as np
except ImportError:
    np = None


def prices(start, count):
    rows = []
    for i in range(count):
        close = 100 + i * .003 + math.sin(i / 9) * 3 + math.sin(i / 3) * .7
        opening = close + math.sin(i) * .2
        rows.append([start + i * L.HOUR_MS, opening, max(opening, close) + .8,
                     min(opening, close) - .6, close, 0 if i % 73 == 0 else 20 + i % 7])
    return rows


def fixture(limit=21, mode="REAL_HISTORY_FIXTURE"):
    first = L._ms("2026-09-01T00:00:00Z")
    plan = L.freeze_plan(limit=limit, mode=mode, start_at="2026-09-05T00:00:00Z", end_at="2026-09-10T00:00:00Z")
    raw = json.dumps(prices(first, 216), separators=(",", ":")).encode()
    inputs = {p: L.input_rows(raw, pair=p, source_kind=mode, source_ref="SYNTHETIC_TEST_PRICES",
                            as_of_ms=first + 216 * L.HOUR_MS) for p in L.PAIRS}
    return plan, inputs


class PlanTests(unittest.TestCase):
    def test_10000_unique_semantics_frozen_equal_pair_quotas_small_plan(self):
        plan = L.freeze_plan()
        rows = list(L.candidates(plan))
        self.assertEqual(len(rows), 10_000)
        self.assertEqual(len({c["candidate_id"] for c in rows}), 10_000)
        self.assertEqual(Counter(c["pair"] for c in rows), dict(zip(L.PAIRS, (3334, 3333, 3333))))
        self.assertEqual(set(c["family"] for c in rows), set(L.FAMILIES))
        self.assertEqual(rows, list(L.candidates(L.freeze_plan())))
        self.assertLess(len(L._raw(plan)), 2048)
        self.assertEqual(plan["plan"]["mode"], "SYNTHETIC_CAPACITY")
        self.assertFalse(plan["plan"]["current_continuing_plan_changed"])

    def test_alias_or_warmup_change_is_not_new_semantics(self):
        row = next(L.candidates(L.freeze_plan(limit=3)))
        self.assertEqual(row["candidate_id"], L.candidate_identity({**row, "label": "NewAlias", "warmup": 999}))
        for field, value in (("timeframe", "5m"), ("pair", "SOL/USDT:USDT"), ("first", True), ("first", 1000)):
            with self.assertRaises(ValueError): L.candidate_identity({**row, field: value})

    def test_old_final_oos_and_forged_plan_or_rule_rejected(self):
        with self.assertRaisesRegex(ValueError, "old_final_oos"):
            L.freeze_plan(mode="REAL_HISTORY_FIXTURE", start_at="2026-04-01T00:00:00Z", end_at="2026-04-10T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "production_is_scope"):
            L.freeze_plan(mode="PRODUCTION_HISTORY", start_at="2026-09-01T00:00:00Z", end_at="2026-09-10T00:00:00Z")
        plan = L.freeze_plan(); plan["plan"]["domains"]["trend"][0][0] = 1
        with self.assertRaisesRegex(ValueError, "plan_identity"): list(L.candidates(plan))
        plan["plan_sha256"] = L._hash(plan["plan"])
        with self.assertRaisesRegex(ValueError, "plan_rule_changed"): list(L.candidates(plan))

    def test_limits_no_infinite_counter_or_padding(self):
        for value in (0, -1, True, 20_001):
            with self.assertRaises(ValueError): L.freeze_plan(limit=value)
        plan = L.freeze_plan(limit=L.freeze_plan()["plan"]["available_semantic_candidates"])
        self.assertEqual(len(list(L.candidates(plan))), plan["plan"]["candidate_limit"])

    def test_raw_hash_and_immutable_input_classification(self):
        first = L._ms("2026-09-01T00:00:00Z"); raw = L._raw(prices(first, 120))
        data = L.input_rows(raw, pair=L.PAIRS[0], source_kind="SYNTHETIC_CAPACITY", source_ref="SYNTHETIC", as_of_ms=first+120*L.HOUR_MS)
        self.assertEqual(data.raw_sha256, hashlib.sha256(raw).hexdigest())
        self.assertIsInstance(data.values, tuple)
        with self.assertRaises(FrozenInstanceError): data.pair = L.PAIRS[1]

    def test_invalid_gap_duplicate_unclosed_nonfinite_ohlcv_rejected(self):
        first = L._ms("2026-09-01T00:00:00Z"); rows = prices(first, 120)
        variants = []
        bad = deepcopy(rows); bad[1][0] = bad[0][0]; variants.append(bad)
        bad = deepcopy(rows); bad[1][0] += L.HOUR_MS; variants.append(bad)
        bad = deepcopy(rows); bad[4][4] = "NaN"; variants.append(bad)
        bad = deepcopy(rows); bad[4][5] = -1; variants.append(bad)
        bad = deepcopy(rows); bad[4][2] = bad[4][4] - 1; variants.append(bad)
        for bad in variants:
            with self.assertRaises(ValueError):
                L.input_rows(json.dumps(bad).encode(), pair=L.PAIRS[0], source_kind="SYNTHETIC_CAPACITY", source_ref="SYNTHETIC", as_of_ms=first+120*L.HOUR_MS)
        with self.assertRaisesRegex(ValueError, "unclosed"):
            L.input_rows(L._raw(rows), pair=L.PAIRS[0], source_kind="SYNTHETIC_CAPACITY", source_ref="SYNTHETIC", as_of_ms=rows[-1][0])


@unittest.skipIf(np is None, "NumPy unavailable; no automatic installation")
class Kernels(unittest.TestCase):
    def test_synthetic_10000_are_calculated_in_blocks_not_native_research(self):
        plan = L.freeze_plan(limit=10000)
        start = L.IS_START - 240 * L.HOUR_MS
        count = (L.IS_END - start) // L.HOUR_MS
        raw = L._raw(prices(start, count))
        inputs = {p: L.input_rows(raw, pair=p, source_kind="SYNTHETIC_CAPACITY",
                  source_ref="SYNTHETIC_CAPACITY_NOT_HISTORY", as_of_ms=L.IS_END) for p in L.PAIRS}
        seen, calculated = set(), 0
        for block in L.scan_blocks(plan, inputs, block_size=64, admit=lambda: True):
            self.assertEqual(block["source_kind"], "SYNTHETIC_CAPACITY")
            self.assertLessEqual(len(block["results"]), 64)
            self.assertLessEqual(block["numpy_workspace_estimate_bytes"], L.DEFAULT_WORKSPACE)
            self.assertEqual(block["processed_before_block"], calculated)
            for row in block["results"]:
                self.assertNotIn(row["candidate_id"], seen); seen.add(row["candidate_id"])
                self.assertEqual(row["native_research_runs"], 0)
                self.assertEqual(row["qualification"], "NOT_GRANTED")
            calculated += len(block["results"])
        self.assertEqual((calculated, len(seen)), (10000, 10000))

    def test_ema_and_rsi_match_independent_scalar_recurrence(self):
        close = np.asarray([r[4] for r in prices(0, 216)])
        expected = [float(close[0])]
        for value in close[1:]: expected.append(float(value) * .25 + expected[-1] * .75)
        np.testing.assert_allclose(L._ema(np, close, 7), expected, rtol=1e-13)
        changes = [float(close[i] - close[i-1]) for i in range(1, len(close))]
        up = sum(max(x, 0) for x in changes[:14]) / 14
        down = sum(max(-x, 0) for x in changes[:14]) / 14
        rsi = [float("nan")] * 14
        for i in range(14, len(close)):
            if i != 14:
                up = (13 * up + max(changes[i-1], 0)) / 14
                down = (13 * down + max(-changes[i-1], 0)) / 14
            rsi.append(100 * up / (up + down) if up + down else 0)
        np.testing.assert_allclose(L._rsi(np, close), rsi, rtol=1e-13, equal_nan=True)

    def test_all_three_signal_operators_match_scalar_and_block_size(self):
        plan, inputs = fixture(57)
        a = [r for block in L.scan_blocks(plan, inputs, block_size=1) for r in block["results"]]
        b = [r for block in L.scan_blocks(plan, inputs, block_size=7) for r in block["results"]]
        self.assertEqual(a, b)
        values = np.asarray(inputs[L.PAIRS[0]].values)
        f = L._features(np, values)
        indices = range(96, len(values))
        for row in a[:19]:
            first, second = row["first"], row["second"]
            entered = exited = 0
            for i in indices:
                close = values[i, 3]
                if row["family"] == "trend":
                    entered += bool(f["ema", first][i] > f["ema", second][i] and values[i, 4] > 0)
                    exited += bool(f["ema", first][i] < f["ema", second][i] and values[i, 4] > 0)
                elif row["family"] == "mean_reversion":
                    window = [values[j, 3] for j in range(i-19, i+1)]
                    mean = sum(window)/20; sigma = (sum((v-mean)**2 for v in window)/20)**.5
                    entered += bool(f["rsi"][i] < first and close < mean - 2*sigma)
                    exited += bool(f["rsi"][i] > second)
                else:
                    entered += bool(close > max(values[j, 1] for j in range(i-first, i)))
                    exited += bool(close < min(values[j, 2] for j in range(i-second, i)))
            self.assertEqual((row["entry_signal_bars"], row["exit_signal_bars"]), (entered, exited))
            self.assertEqual(row["native_research_runs"], 0)
            self.assertEqual(row["costs"], "NOT_MODELLED_IN_L0")

    def test_bbands_uses_close_population_variance_not_typical_or_sample(self):
        values = np.asarray([r[1:6] for r in prices(0, 216)])
        values[:, 1] += 100
        f = L._features(np, values)
        for i in range(19, 216):
            window = values[i-19:i+1, 3]
            expected = sum(window)/20 - 2 * (sum((v-sum(window)/20)**2 for v in window)/20)**.5
            self.assertAlmostEqual(f["bb_lower"][i], expected, places=10)

    def test_no_future_indicator_leakage(self):
        values = np.asarray([r[1:6] for r in prices(0, 216)])
        a = L._features(np, values)
        altered = values.copy(); altered[160:, :4] *= 1.5
        b = L._features(np, altered)
        for key in a:
            np.testing.assert_allclose(a[key][:160], b[key][:160], equal_nan=True)

    def test_guard_precedes_feature_compute_and_can_pause_between_blocks(self):
        plan, inputs = fixture()
        with patch.object(L, "_features", side_effect=AssertionError("no resource admission")):
            rows = list(L.scan_blocks(plan, inputs, admit=lambda: False))
        self.assertEqual(rows[0]["state"], "WAIT_EXISTING_RESOURCE_GUARD")
        decisions = iter((True, True, False))
        rows = list(L.scan_blocks(plan, inputs, block_size=2, admit=lambda: next(decisions)))
        self.assertEqual(sum(len(row["results"]) for row in rows), 2)
        self.assertEqual(rows[-1]["state"], "WAIT_EXISTING_RESOURCE_GUARD")
        self.assertEqual(rows[-1]["processed_before_block"], 2)

    def test_binding_budget_old_oos_and_production_guard_fail_closed(self):
        plan, inputs = fixture()
        with self.assertRaisesRegex(ValueError, "workspace_budget"):
            list(L.scan_blocks(plan, inputs, workspace_bytes=1_048_576))
        with self.assertRaisesRegex(ValueError, "workspace_or_block"):
            list(L.scan_blocks(plan, inputs, block_size=65))
        with self.assertRaisesRegex(ValueError, "three_pair_input"):
            list(L.scan_blocks(plan, {L.PAIRS[0]: inputs[L.PAIRS[0]]}))
        production = L.freeze_plan(limit=3, mode="PRODUCTION_HISTORY")
        with self.assertRaisesRegex(ValueError, "existing_resource_guard"):
            list(L.scan_blocks(production, inputs))
        synthetic = L.freeze_plan(limit=3)
        with self.assertRaisesRegex(ValueError, "source_classification"):
            list(L.scan_blocks(synthetic, inputs))

    def test_finite_but_overflowing_prices_are_not_zero_signal_results(self):
        plan, _ = fixture(9)
        start = L._ms("2026-09-01T00:00:00Z")
        rows = prices(start, 216)
        for row in rows:
            for i in range(1, 5): row[i] *= 1e200
        raw = L._raw(rows)
        inputs = {p: L.input_rows(raw, pair=p, source_kind="REAL_HISTORY_FIXTURE",
                  source_ref="SYNTHETIC_OVERFLOW", as_of_ms=start+216*L.HOUR_MS) for p in L.PAIRS}
        with self.assertRaisesRegex(ValueError, "derived_numeric_overflow"):
            list(L.scan_blocks(plan, inputs))


if __name__ == "__main__":
    unittest.main()
