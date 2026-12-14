"""Deflated Sharpe ratio: the paper's worked example and the edges that must stay UNKNOWN (#1239 item 4)."""
import math
import random
import sys
import unittest
from pathlib import Path

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "deflated_sharpe.py").is_file())
sys.path.insert(0, str(_ROOT / "tools"))
import deflated_sharpe as D  # noqa: E402


class PaperExample(unittest.TestCase):
    # Bailey and Lopez de Prado (2014), section 4: annualised SR 2.5 over 1,250 days,
    # 100 trials with annualised V[SR] 0.5, skew -3, kurtosis 10 -> DSR about 0.9004.
    def test_worked_example(self):
        sr, var = 2.5 / math.sqrt(250), 0.5 / 250
        sr0 = D.expected_max_sharpe(100, var)
        self.assertAlmostEqual(sr0 * math.sqrt(250), 1.7894, places=3)
        self.assertAlmostEqual(D.probabilistic_sharpe(sr, sr0, 1250, -3, 10), 0.9004, places=4)

    def test_more_trials_never_help(self):
        values = [D.expected_max_sharpe(n, 0.01) for n in (1, 2, 10, 100, 10_000)]
        self.assertEqual(values[0], 0.0)
        self.assertEqual(values, sorted(values))


class FromReturns(unittest.TestCase):
    def setUp(self):
        rng = random.Random(7)
        self.returns = [rng.gauss(0.001, 0.01) for _ in range(500)]

    def test_moments_of_a_normal_series(self):
        m = D.moments(self.returns)
        self.assertEqual(m["periods"], 500)
        self.assertLess(abs(m["skew"]), 0.4)
        self.assertLess(abs(m["kurtosis"] - 3), 0.8)

    def test_deflation_lowers_the_probability(self):
        one = D.deflated(self.returns, 1, var_sharpe=0.002)
        many = D.deflated(self.returns, 1000, var_sharpe=0.002)
        self.assertEqual((one["status"], many["status"]), ("COMPUTED", "COMPUTED"))
        self.assertAlmostEqual(one["dsr"], one["psr_vs_zero"], places=12)
        self.assertLess(many["dsr"], one["dsr"])

    def test_trial_sharpes_give_the_sample_variance(self):
        out = D.deflated(self.returns, 3, trial_sharpes=[0.01, 0.03, 0.05])
        self.assertAlmostEqual(out["var_sharpe"], 0.0004)
        with self.assertRaises(ValueError):
            D.deflated(self.returns, 3, trial_sharpes=[0.01, 0.03], var_sharpe=0.1)

    def test_missing_inputs_stay_unknown(self):
        no_n = D.deflated(self.returns, None, var_sharpe=0.002)
        no_var = D.deflated(self.returns, 50)
        self.assertEqual((no_n["status"], no_n["reason"], no_n["dsr"]), ("UNKNOWN", "n_trials_not_counted", None))
        self.assertEqual((no_var["status"], no_var["reason"]), ("UNKNOWN", "trial_variance_missing"))
        self.assertIsNotNone(no_n["psr_vs_zero"])

    def test_bad_inputs_are_refused(self):
        for bad in ([0.1, 0.2], [0.1, float("nan"), 0.2], [True, 0.1, 0.2], "abc", [0.01] * 10):
            with self.assertRaises(ValueError):
                D.moments(bad)
        for n in (0, -1, 2.0, True):
            with self.assertRaises(ValueError):
                D.expected_max_sharpe(n, 0.01)
        with self.assertRaises(ValueError):
            D.expected_max_sharpe(10, -0.1)

    def test_non_positive_variance_term_is_unknown(self):
        self.assertIsNone(D.probabilistic_sharpe(1.0, 0.0, 100, 3.0, 3.0))


if __name__ == "__main__":
    unittest.main()
