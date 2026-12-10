import sys, unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor import net_edge as N  # noqa: E402


def _data():
    # a model whose predictions are shrunk: realized return is about 0.3 * prediction
    pred = [Decimal("0.002") * (i - 15) for i in range(31)]
    realized = [Decimal("0.3") * p for p in pred]
    return pred, realized


class CalibrationTest(unittest.TestCase):
    def test_recovers_the_slope_and_intercept(self):
        pred, realized = _data()
        a, b, n = N.calibrate_linear(pred, realized)
        self.assertEqual(n, 31)
        self.assertAlmostEqual(float(b), 0.3, places=9)
        self.assertAlmostEqual(float(a), 0.0, places=9)

    def test_raw_prediction_would_pass_cost_but_calibrated_does_not(self):
        # raw |pred| = 0.004 beats the 0.0016 fee; the calibrated expected edge 0.0012 does not
        pred, realized = _data()
        a, b, _ = N.calibrate_linear(pred, realized)
        raw_net = N.net_edge(Decimal("0.004"), "0.0008", "0", 0, "0")
        cal_net = N.calibrated_edge(Decimal("0.004"), a, b, "0.0008", "0", 0, "0")
        self.assertGreater(raw_net, 0)
        self.assertLess(cal_net, 0)

    def test_refuses_too_few_or_non_finite_samples(self):
        with self.assertRaises(ValueError):
            N.calibrate_linear([Decimal("0.1")] * 5, [Decimal("0.1")] * 5)
        pred, realized = _data()
        pred[3] = Decimal("NaN")
        with self.assertRaises(ValueError):
            N.calibrate_linear(pred, realized)

    def test_refuses_constant_prediction(self):
        with self.assertRaises(ValueError):
            N.calibrate_linear([Decimal("0.01")] * 31, [Decimal("0.01")] * 31)

    def test_non_positive_slope_cannot_support_a_trade(self):
        pred, _ = _data()
        flat = [Decimal("0.001")] * 31
        a, b, _ = N.calibrate_linear(pred, flat)      # a flat realized series measures b == 0; that is a fact
        self.assertEqual(b, Decimal("0"))
        with self.assertRaises(ValueError):           # but it must not be used to open a position
            N.calibrated_edge(Decimal("0.004"), a, b, "0", "0", 0, "0")
        with self.assertRaises(ValueError):
            N.calibrated_edge(Decimal("0.004"), Decimal("0"), Decimal("-0.5"), "0", "0", 0, "0")

    def test_overflow_is_refused(self):
        # Decimal has a huge exponent range; past it the default context raises (no silent Infinity)
        with self.assertRaises((ValueError, ArithmeticError)):
            N.calibrated_edge(Decimal("1e999999"), Decimal("0"), Decimal("1e999999"), "0", "0", 0, "0")

    def test_infinity_is_refused_even_with_overflow_trap_off(self):
        from decimal import localcontext, Overflow
        with localcontext() as ctx:
            ctx.traps[Overflow] = False
            with self.assertRaises(ValueError):
                N.round_trip_cost("0.5", "1e999999", 999999, "0")          # cost overflows to Infinity
            with self.assertRaises(ValueError):
                N.net_edge("-9e999999", "0", "0", 0, "9e999999")           # final subtraction overflows the exponent range
            with self.assertRaises(ValueError):
                N.calibrated_edge("1e999999", "0", "1e999999", "0", "0", 0, "0")


if __name__ == "__main__":
    unittest.main()
