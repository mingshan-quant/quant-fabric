import sys, unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor import net_edge as N  # noqa: E402


class NetEdgeTest(unittest.TestCase):
    def test_round_trip_charges_fee_twice_plus_funding_and_slippage(self):
        self.assertEqual(N.round_trip_cost("0.0004", "0.0001", 3, "0.0002"), Decimal("0.0013"))

    def test_prediction_below_cost_is_negative(self):
        # 0.1% predicted edge against 0.08% fees alone plus slippage: survives only if costs are small
        self.assertLess(N.net_edge("0.001", "0.0004", "0", 0, "0.0005"), 0)

    def test_negative_funding_is_a_rebate(self):
        self.assertEqual(N.round_trip_cost("0.0004", "-0.0001", 2, "0"), Decimal("0.0006"))

    def test_rejects_non_finite_and_bad_ranges(self):
        for bad in (("nan", "0", 0, "0"), ("0.0004", "inf", 1, "0"), ("1", "0", 0, "0"), ("0.0004", "0", -1, "0"), ("0.0004", "0", 1, "-0.1")):
            with self.assertRaises(ValueError, msg=str(bad)):
                N.round_trip_cost(*bad)
        with self.assertRaises(ValueError):
            N.net_edge("inf", "0.0004", "0", 0, "0")



class ForecastFundingTest(unittest.TestCase):
    def forecast(self, events, **overrides):
        clock = dict(entry_ms=1000, holding_ms=2000, grace_ms=0, next_ms=2000, interval_ms=1000)
        args = dict(strength='0.0015', fee_rate='0.0005', slippage='0.0002', side='long')
        return N.forecast_cost(events=events, **(clock | args | overrides))

    def test_no_settlement_and_unknown_are_distinct(self):
        no = self.forecast([], next_ms=3001, interval_ms=None)
        self.assertEqual(no.status, 'NO_SETTLEMENT_IN_HOLD')
        self.assertEqual((no.periods, no.signed_funding, no.sizing_funding, no.net_strength),
                         (0, 0, 0, Decimal('0.0003')))
        for data in (dict(next_ms=None), dict(next_ms=999), dict(interval_ms=None),
                     dict(holding_ms=None), dict(grace_ms=None), dict(interval_ms=0),
                     dict(next_ms=True), dict(entry_ms=-1), dict(grace_ms=-1)):
            with self.subTest(data=data):
                cost = self.forecast([], **data)
                self.assertEqual(cost.status, 'UNKNOWN')
                self.assertIsNone(cost.signed_funding)
                self.assertIsNone(cost.sizing_funding)
                self.assertIsNone(cost.net_strength)

    def test_left_open_right_closed_including_grace(self):
        at_entry = self.forecast([(2000, '0.0001'), (3000, '0.0002')], next_ms=1000)
        self.assertEqual(at_entry.periods, 2)
        self.assertEqual(at_entry.net_strength, 0)
        end = self.forecast([(3001, '0.0004')], next_ms=3001, interval_ms=3000, grace_ms=1)
        self.assertEqual(end.periods, 1)
        self.assertEqual(end.net_strength, Decimal('-0.0001'))
        self.assertEqual(self.forecast([], next_ms=3002, interval_ms=3000, grace_ms=1).periods, 0)

    def test_skipped_first_settlement_is_unknown_even_beyond_the_window(self):
        for side, rate in (('long', '.0003'), ('short', '-.0003')):
            valid = self.forecast([(2000, rate), (3000, rate)], side=side)
            self.assertEqual((valid.periods, valid.net_strength), (2, Decimal('-.0003')))
            for next_ms, events in ((2001, [(2001, rate)]), (3000, [(3000, rate)]), (4000, [])):
                with self.subTest(side=side, next_ms=next_ms):
                    cost = self.forecast(events, side=side, next_ms=next_ms)
                    self.assertEqual(cost, N.ForecastCost('UNKNOWN', None, None, None, None))

    def test_bad_interval_cannot_prove_zero_settlements(self):
        for interval in (0, -1, True, False, 3000.0, '3000'):
            with self.subTest(interval=interval):
                cost = self.forecast([], next_ms=3001, interval_ms=interval)
                self.assertEqual(cost.status, 'UNKNOWN')
                self.assertIsNone(cost.net_strength)

    def test_direction_and_rebate_do_not_inflate_budget(self):
        events = [(2000, '.003'), (3000, '-.002')]
        long = self.forecast(events)
        short = self.forecast(events, side='short')
        self.assertEqual(long.signed_funding, Decimal('.001'))
        self.assertEqual(short.signed_funding, Decimal('-.001'))
        self.assertEqual(long.net_strength, Decimal('-.0007'))
        self.assertEqual(short.net_strength, Decimal('.0003'))
        self.assertEqual(short.sizing_funding, 0)
        self.assertEqual(N.net_edge('.0015', '.0005', short.signed_funding, 1, '.0002'),
                         Decimal('.0013'))

    def test_sum_before_clipping(self):
        for side in ('long', 'short'):
            cost = self.forecast([(2000, '.003'), (3000, '-.003')], side=side)
            self.assertEqual(cost.status, 'ESTIMATED')
            self.assertEqual((cost.periods, cost.signed_funding, cost.sizing_funding), (2, 0, 0))
            self.assertEqual(cost.net_strength, Decimal('.0003'))

    def test_unknown_rates_never_repeat_or_move_a_quote(self):
        for events in (None, [], [(2000, '.001')], [(2000, 0), (2000, 0)],
                       [(2000, 0), (3001, 0)], [(3000, 0), (2000, 0)],
                       [(2000, 0), (3000, 0), (4000, 0)], [(2000.0, 0), (3000, 0)],
                       [(2000, 0), (3000, None)], [(2000, 0), (3000, 'NaN')],
                       [(2000, 'Infinity'), (3000, 0)], [(2000, False), (3000, 0)]):
            with self.subTest(events=events):
                cost = self.forecast(events)
                self.assertEqual((cost.status, cost.net_strength), ('UNKNOWN', None))
        with self.assertRaises(ValueError):
            self.forecast([], side='buy')

    def test_signed_counterexample_and_unverified_peer_bound(self):
        from itertools import product
        bp = Decimal('0.0001')
        rates = [-30, -5, 0, 5, 30]
        excess = 0
        for side, a, b, edge in product(('long', 'short'), rates, rates, (5, 15, 40)):
            gross = edge * bp
            cost = self.forecast([(2000, a * bp), (3000, b * bp)], side=side, strength=gross)
            signed = (1 if side == 'long' else -1) * (a + b) * bp
            self.assertEqual(cost.signed_funding, signed)
            excess += N.net_edge(gross, 5 * bp, signed, 1, 2 * bp) > gross
            self.assertEqual(cost.net_strength, gross - 12 * bp - max(0, signed))
            self.assertLessEqual(cost.net_strength, gross)
            # With the same positive risk denominator the largest peer budget
            # weight must minimize the selected target, including excluded peers.
            def target(peer):
                return 1000 * (20 * bp) / (1 + 20 * bp + peer) / (1 + 5 * bp)
            self.assertLessEqual(target(gross), target(max(0, cost.net_strength)))
        self.assertEqual(excess, 42)


if __name__ == "__main__":
    unittest.main()
