"""Manufactured observations only, no candidate or venue data."""
from dataclasses import replace
from decimal import Decimal as D
import unittest

from qf.research.diagnostics import promotion_score_v1 as m

A, B, C, H = [str(x) * 64 for x in range(1, 5)]
DEV = m.Window(1, 5, 1, D("100"))
FWD = m.Window(5, 9, 1, D("100"))
PLAN = m.Trial(A, B, 5, DEV, 3, D("0.20"), 30)
LOOK = m.Analysis(A, B, DEV, "lookahead-analysis", C, True, True)
REC = m.Analysis(A, B, DEV, "recursive-analysis", H, True, True)
BOOK = dict(registration_record_ids=(A,), cumulative_search_count=1,
            frozen_at=5, window=FWD, candidate_by_id={A: B})


def samples(w, gains):
    return tuple(m.Interval(w.start+i, D(str(g)), D(0), D(0), D(0), D(0), 8)
                 for i, g in enumerate(gains, 1))


GOOD = samples(DEV, [1, 3, -1, 2])
HOLD = samples(FWD, [1, 3, -1, 2])


class TestOfflineScore(unittest.TestCase):
    def test_development_needs_no_future_data_or_permission(self):
        out = m.development(PLAN, GOOD, LOOK, REC)
        self.assertTrue(out["research_pass"])
        self.assertEqual(out["net"], D("0.05"))
        self.assertEqual(out["economic_qualification"], "NOT_GRANTED")

    def test_evidence_bound_to_strategy_registration_window_command(self):
        for r in (replace(REC, registration=C), replace(REC, candidate=A), replace(REC, window=FWD),
                  replace(REC, command=LOOK.command), replace(REC, passed="PASS"),
                  replace(REC, report_sha256=C), replace(REC, authenticated=False)):
            with self.assertRaises(ValueError):
                m.development(PLAN, GOOD, LOOK, r)
        for l, r in [(LOOK, replace(REC, passed=False)), (replace(LOOK, passed=False), REC)]:
            self.assertFalse(m.development(PLAN, GOOD, l, r)["research_pass"])

    def test_dev_rejections_and_circuit_equality(self):
        for p in (samples(DEV, [-20, 22, 3, 1]), samples(DEV, [10, 1, 1, -5]),
                  tuple(replace(v, completed_trades=4) for v in GOOD),
                  tuple(replace(v, commission=D("2")) for v in GOOD)):
            self.assertFalse(m.development(PLAN, p, LOOK, REC)["research_pass"])
        for plan in (replace(PLAN, frozen_at=4), replace(PLAN, risk_limit=D(".21")),
                     replace(PLAN, trade_floor=29), replace(PLAN, validation_start=5)):
            with self.assertRaises(ValueError):
                m.development(plan, GOOD, LOOK, REC)

    def test_funding_signed_and_components_deducted_once(self):
        for f in (-1, 1):
            first = replace(GOOD[0], gross=D(4), commission=D(1), funding=D(f),
                            slippage=D("0.5"), unfilled=D("0.25"))
            _, net, _, _, _ = m.path(DEV, (first, *GOOD[1:]))
            self.assertEqual(net, (D("6.25") + f) / 100)

    def test_unknown_or_invalid_costs_are_never_zero(self):
        for bad in (None, D("NaN"), D(-1), D("Infinity"), 0., True):
            with self.assertRaises(ValueError):
                m.path(DEV, (replace(GOOD[0], commission=bad), *GOOD[1:]))

    def test_late_or_duplicated_observations_and_single_trial(self):
        result = m.forward(PLAN, FWD, BOOK, {A: (B, HOLD)})
        self.assertEqual(result["net"], D("0.05"))
        self.assertFalse(result["forward_statistical_pass"])
        self.assertEqual(result["economic_qualification"], "NOT_GRANTED")
        for rows in (GOOD, HOLD[1:], (HOLD[1], *HOLD[1:]), samples(FWD, [0]*4)):
            with self.assertRaises(ValueError):
                m.forward(PLAN, FWD, BOOK, {A: (B, rows)})

    def test_ledger_cannot_lose_trials_or_change_identity(self):
        family = dict(BOOK, registration_record_ids=(A, C), cumulative_search_count=2,
                      candidate_by_id={A: B, C: H})
        all_rows = {A: (B, HOLD), C: (H, samples(FWD, [-3, -2, 1, -1]))}
        single = m.forward(PLAN, FWD, BOOK, {A: (B, HOLD)})
        two = m.forward(PLAN, FWD, family, all_rows)
        self.assertLess(two["adjusted_probability"], single["adjusted_probability"])
        for bad in (dict(family, cumulative_search_count=1), dict(family, registration_record_ids=(A,A)),
                    dict(family, candidate_by_id={A: B, C: B}), dict(family, frozen_at=6)):
            with self.assertRaises(ValueError):
                m.forward(PLAN, FWD, bad, all_rows)
        with self.assertRaises(ValueError):
            m.forward(PLAN, FWD, family, {A: (B, HOLD)})

    def test_development_cannot_be_forward(self):
        with self.assertRaises(ValueError):
            m.forward(PLAN, DEV, dict(BOOK, window=DEV), {A: (B, GOOD)})

    def test_dsr_oracle_and_short_sample(self):
        # Exactly alternating +1%, -1%, +1%, -1% from starting equity 100.
        rows = samples(FWD, ["1", "-1.01", "0.9999", "-1.009899"])
        self.assertAlmostEqual(m.forward(PLAN, FWD, BOOK, {A: (B, rows)})["adjusted_probability"], .5)
        high = m.forward(PLAN, FWD, BOOK, {A: (B, samples(FWD, [1,2,1,2]))})
        self.assertGreater(high["adjusted_probability"], .95)
        self.assertFalse(high["forward_statistical_pass"])

    def test_positive_and_negative_scaling_controls(self):
        grid = m.Window(5, 45, 1, D(100))
        def calculate(gains):
            return m.forward(PLAN, grid, dict(BOOK, window=grid), {A: (B, samples(grid, gains))})
        good = calculate([1,2]*20)
        self.assertTrue(good["forward_statistical_pass"])
        self.assertEqual(good["economic_qualification"], "NOT_GRANTED")
        self.assertFalse(calculate([-1,0]*20)["forward_statistical_pass"])
        with_loss = calculate([-20] + [5]*39)
        self.assertGreater(with_loss["net"], 0)
        self.assertFalse(with_loss["forward_statistical_pass"])

    def test_legacy_accepts_exact_circuit_limit_new_score_does_not(self):
        rows = samples(DEV, [-20, 22, 3, 1])
        current = m.development(PLAN, rows, LOOK, REC)
        self.assertEqual((current["net"], current["drawdown"]), (D(".06"), D(".20")))
        old, _, version = m.criteria.decide(
            trades=32, net_after_costs=current["net"], max_drawdown=current["drawdown"],
            oos_sign_consistent=True, lookahead_free=True,
            minimum_trades=PLAN.trade_floor, max_drawdown_limit=PLAN.risk_limit)
        self.assertTrue(old)
        self.assertEqual(version, current["criteria"])
        self.assertFalse(current["research_pass"])
        self.assertIn("drawdown circuit threshold", current["reasons"])
        self.assertEqual(current["economic_qualification"], "NOT_GRANTED")

    def test_registry_correction_does_not_set_execution_authority(self):
        grid = m.Window(5, 45, 1, D(100))
        rows = samples(grid, [1, 2] * 20)
        single = m.forward(PLAN, grid, dict(BOOK, window=grid), {A: (B, rows)})
        book = dict(BOOK, window=grid, cumulative_search_count=2,
                    registration_record_ids=(A, C), candidate_by_id={A: B, C: H})
        family = {A: (B, rows), C: (H, samples(grid, [-1, -2] * 20))}
        multiple = m.forward(PLAN, grid, book, family)
        self.assertLess(multiple["adjusted_probability"], single["adjusted_probability"])
        self.assertEqual(multiple["net"], single["net"])
        self.assertEqual(multiple["economic_qualification"], "NOT_GRANTED")
        self.assertEqual(multiple, m.forward(
            PLAN, grid, dict(book, registration_record_ids=(C, A)), family))
