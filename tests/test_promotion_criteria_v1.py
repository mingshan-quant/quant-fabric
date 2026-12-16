import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if (Path(__file__).resolve().parents[1] / "qf/research/diagnostics/promotion_criteria_v1.py").is_file():
    from qf.research.diagnostics import promotion_criteria_v1 as P
else:
    from core.producer import promotion_criteria_v1 as P

GOOD = dict(trades=40, net_after_costs="0.02", max_drawdown="0.1", oos_sign_consistent=True,
            lookahead_free=True, minimum_trades=30, max_drawdown_limit="0.2")

class PromotionCriteriaTest(unittest.TestCase):
    def test_score_reads_the_only_local_criteria_module(self):
        from qf.research.diagnostics import promotion_score_v1 as score
        root = Path(__file__).resolve().parents[1]
        paths = [root / "core/producer/promotion_criteria_v1.py",
                 root / "qf/research/diagnostics/promotion_criteria_v1.py"]
        self.assertEqual([p for p in paths if p.is_file()], [Path(P.__file__).resolve()])
        self.assertIs(score.criteria, P)

    def test_good_candidate_is_promoted_with_version(self):
        ok, reasons, version = P.decide(**GOOD)
        self.assertTrue(ok, reasons)
        self.assertEqual(version, "promotion-criteria-v1")

    def test_one_trade_no_longer_passes(self):
        ok, reasons, _ = P.decide(**dict(GOOD, trades=1, minimum_trades=30))
        self.assertFalse(ok)
        self.assertTrue(any("minimum" in r for r in reasons))

    def test_each_criterion_blocks(self):
        for patch in (dict(net_after_costs="0"), dict(max_drawdown="0.3"),
                      dict(oos_sign_consistent=False), dict(lookahead_free=False)):
            ok, _, _ = P.decide(**dict(GOOD, **patch))
            self.assertFalse(ok, patch)

    def test_refuses_unbounded_minimum_and_non_finite_inputs(self):
        with self.assertRaises(ValueError):
            P.decide(**dict(GOOD, minimum_trades=1))
        with self.assertRaises(ValueError):
            P.decide(**dict(GOOD, net_after_costs="nan"))
    def test_minimum_trades_must_be_an_integer(self):
        with self.assertRaises(ValueError):
            P.decide(**dict(GOOD, minimum_trades=30.5))

    def test_non_finite_drawdown_is_refused(self):
        with self.assertRaises(ValueError):
            P.decide(**dict(GOOD, max_drawdown="nan"))
        with self.assertRaises(ValueError):
            P.decide(**dict(GOOD, max_drawdown_limit="inf"))


if __name__ == "__main__":
    unittest.main()
