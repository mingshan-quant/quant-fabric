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


if __name__ == "__main__":
    unittest.main()
