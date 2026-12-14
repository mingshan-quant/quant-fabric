"""#1265 D3: per-trade slippage re-estimate is causal, monotone and never fills gaps with 0."""
from decimal import Decimal
import importlib.util
import math
from pathlib import Path
import unittest

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('slip', ROOT / 'tools/research_slippage_reestimate.py')
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

H = S.HOUR_MS
T0 = 1_768_435_200_000


def candles(n=48, start=T0, base=100.0, volume=1000.0, wiggle=0.004):
    rows = []
    for i in range(n):
        close = base * (1 + wiggle * math.sin(i))
        rows.append((start + i * H, close, close * 1.002, close * 0.998, close, volume))
    return rows


def trade(open_i=30, close_i=40, amount=1.0, profit=0.5, pair='BTC/USDT:USDT'):
    return dict(pair=pair, open_timestamp=T0 + open_i * H, close_timestamp=T0 + close_i * H,
                amount=amount, open_rate=100.0, close_rate=100.5, profit_abs=profit)


class Reestimate(unittest.TestCase):
    def test_spread_estimator_matches_hand_value_and_clamps_negative_pairs(self):
        # One pair: c=ln 100, eta0=ln sqrt(101*99), eta1=ln sqrt(102*100).
        c, e0, e1 = math.log(100), (math.log(101) + math.log(99)) / 2, (math.log(102) + math.log(100)) / 2
        expect = math.sqrt(max(0.0, 4 * (c - e0) * (c - e1)))
        self.assertAlmostEqual(S.abdi_ranaldo_spread([(101, 99, 100), (102, 100, 101)]), expect)
        # Close above its own midpoint and below the next one: negative product clamps to 0.
        self.assertEqual(S.abdi_ranaldo_spread([(101, 99, 100.5), (102, 101, 101.5)]), 0.0)
        self.assertIsNone(S.abdi_ranaldo_spread([(101, 99, 100)]))
        self.assertIsNone(S.abdi_ranaldo_spread([(99, 101, 100), (101, 99, 100)]))

    def test_slippage_is_causal_monotone_and_floored_by_tick(self):
        rows = candles()
        at = T0 + 30 * H
        base = S.per_side_slippage(rows, at, 100.0)
        # Candles at or after the decision cannot move the estimate.
        future = rows[:30] + [(t, o, h * 5, l / 5, c * 3, v * 100) for t, o, h, l, c, v in rows[30:]]
        self.assertEqual(S.per_side_slippage(future, at, 100.0), base)
        bigger = S.per_side_slippage(rows, at, 10_000.0)
        self.assertGreater(bigger, base)
        self.assertEqual(S.per_side_slippage(rows, at, 100.0, impact=0.0, tick=1.0), 0.5)
        self.assertGreaterEqual(S.per_side_slippage(rows, at, 100.0, tick=1e-9), base)

    def test_missing_short_gapped_or_stale_history_is_unknown_not_zero(self):
        rows = candles()
        self.assertIsNone(S.per_side_slippage(rows, T0 + 10 * H, 100.0))       # < 24 prior candles
        gapped = rows[:20] + rows[21:]
        self.assertIsNone(S.per_side_slippage(gapped, T0 + 30 * H, 100.0))
        self.assertIsNone(S.per_side_slippage(rows[:25], T0 + 30 * H, 100.0))  # last close 4h old
        dry = [r[:5] + (0.0,) for r in rows]
        self.assertIsNone(S.per_side_slippage(dry, T0 + 30 * H, 100.0))

    def test_totals_subtract_both_legs_and_stay_unknown_with_any_gap(self):
        rows = candles()
        good = trade()
        result, totals = S.reestimate([good], {good['pair']: rows})
        entry = S.per_side_slippage(rows, good['open_timestamp'], 100.0) * 100.0
        exit_ = S.per_side_slippage(rows, good['close_timestamp'], 100.5) * 100.5
        slip = Decimal(repr(entry)) + Decimal(repr(exit_))
        self.assertEqual(totals['status'], 'MODEL')
        self.assertEqual(Decimal(totals['slippage_usdt']), slip.quantize(Decimal('1e-8')))
        self.assertEqual(Decimal(totals['net_after_slippage_usdt']),
                         Decimal('0.5') - slip.quantize(Decimal('1e-8')))
        self.assertLess(Decimal(totals['net_after_slippage_usdt']), Decimal(totals['net_usdt']))
        early = trade(open_i=5, close_i=35, pair='ETH/USDT:USDT')
        result, totals = S.reestimate([good, early], {good['pair']: rows, early['pair']: rows})
        self.assertEqual([r['status'] for r in result], ['MODEL', 'UNKNOWN'])
        self.assertEqual((totals['status'], totals['unknown_trades']), ('UNKNOWN', 1))
        self.assertNotIn('net_after_slippage_usdt', totals)
        self.assertEqual(totals['net_usdt'], '1.0')

    def test_duplicates_disordered_candles_and_bad_impact_are_refused(self):
        rows = candles()
        good = trade()
        with self.assertRaisesRegex(ValueError, 'slippage_duplicate_trade'):
            S.reestimate([good, dict(good)], {good['pair']: rows})
        with self.assertRaisesRegex(ValueError, 'slippage_candles_order'):
            S.reestimate([good], {good['pair']: rows[::-1]})
        for impact in (-1.0, float('nan'), True):
            with self.subTest(impact=impact), self.assertRaisesRegex(ValueError, 'slippage_impact'):
                S.reestimate([good], {good['pair']: rows}, impact=impact)


if __name__ == '__main__':
    unittest.main()
