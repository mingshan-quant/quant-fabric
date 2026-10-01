"""Offline arithmetic mutations and static dependency tests; no economic execution."""
import argparse
import copy
from decimal import Decimal
import io
import json
from pathlib import Path
import unittest
import zipfile

import verify_actual as review


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        program = ROOT / "11_packages/research_programs" / review.PROGRAM
        cls.contract = json.loads((program / "trial.task.json").read_text())["params"]["cashflow_evidence_contract"]
        with zipfile.ZipFile(next((ROOT / "03_evidence/inbox").glob("*.zip"))) as capsule:
            cls.trades = json.loads(capsule.read("stats.json"))["strategy"][review.STRATEGY]["trades"]
            cls.dsl = review.extract_dsl(capsule.read("strategy.py"))
        cls.cashflow = json.loads(next((ROOT / "03_evidence/inbox").glob("*.json")).read_text())[
            "structured_backtest_result"]["trade_cashflow_evidence"]

    def toy(self, funding=-0.1, profit=19.69):
        return dict(pair="BTC/USDT:USDT", is_short=False, is_open=False, amount=2,
                    open_rate=100, close_rate=110, leverage=5, stake_amount=40,
                    fee_open=0.0005, fee_close=0.0005, funding_fees=funding, profit_abs=profit,
                    open_timestamp=1, close_timestamp=2, orders=[
                        dict(amount=2, safe_price=100, ft_order_side="buy", ft_is_entry=True,
                             order_filled_timestamp=1),
                        dict(amount=2, safe_price=110, ft_order_side="sell", ft_is_entry=False,
                             order_filled_timestamp=2)])

    def test_decimal_uses_str_not_binary_float(self):
        self.assertEqual(review.dec(0.1), Decimal("0.1"))
        self.assertNotEqual(review.dec(0.1), Decimal(0.1))

    def test_nonfinite_and_boolean_rejected(self):
        for value in (True, None, "NaN", "Infinity"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review.dec(value)

    def test_known_long_costs_and_no_extra_leverage_multiplier(self):
        row = review.calculate(self.toy(), self.contract)
        for key, expected in dict(open_notional="200", close_notional="220", gross_price_pnl="20",
                                  fee_open="0.1", fee_close="0.11", funding_cashflow="-0.1",
                                  reconstructed_net_profit="19.69").items():
            self.assertEqual(row[key], Decimal(expected))

    def test_positive_funding_added_once(self):
        self.assertEqual(review.calculate(self.toy(0.4, 20.19), self.contract)[
            "reconstructed_net_profit"], Decimal("20.19"))

    def test_stress_replaces_not_stacks_baseline_slippage(self):
        row = review.calculate(self.toy(), self.contract)
        self.assertEqual(row["net_after_slippage"], Decimal("19.48"))
        self.assertEqual(row["stress_net"], Decimal("19.27"))

    def test_native_export_rounding_allowed_not_zeroed(self):
        row = review.calculate(self.toy(-0.100000004, 19.69), self.contract)
        self.assertEqual(row["native_reconciliation_delta"], Decimal("-0.000000004"))

    def test_native_profit_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "native profit"):
            review.calculate(self.toy(profit=19.68), self.contract)

    def test_fee_mismatch_rejected(self):
        trade = self.toy()
        trade["fee_close"] = 0.001
        with self.assertRaisesRegex(ValueError, "fee contract"):
            review.calculate(trade, self.contract)

    def test_order_amount_mismatch_rejected(self):
        trade = self.toy()
        trade["orders"][1]["amount"] = 1
        with self.assertRaisesRegex(ValueError, "order/trade"):
            review.calculate(trade, self.contract)

    def test_stake_notional_mismatch_rejected(self):
        trade = self.toy()
        trade["stake_amount"] = 41
        with self.assertRaisesRegex(ValueError, "stake/notional"):
            review.calculate(trade, self.contract)

    def test_all_actual_rows_and_transactions(self):
        rows, totals = review.reconcile(self.trades, self.contract, self.cashflow)
        self.assertEqual(len(rows), 846)
        self.assertLess(totals["gross_price_pnl"], 0)

    def test_cashflow_mutation_detected(self):
        mutated = copy.deepcopy(self.cashflow)
        mutated["trades"][123]["fee_close"] = "999"
        with self.assertRaisesRegex(ValueError, "cashflow field mismatch: 123/fee_close"):
            review.reconcile(self.trades, self.contract, mutated)

    def test_transaction_duplicate_detected(self):
        mutated = copy.deepcopy(self.cashflow)
        mutated["transactions"][-1] = mutated["transactions"][0]
        with self.assertRaisesRegex(ValueError, "duplicate transaction"):
            review.reconcile(self.trades, self.contract, mutated)

    def test_wrong_count_detected(self):
        with self.assertRaisesRegex(ValueError, "846 trades"):
            review.reconcile(self.trades[:-1], self.contract, self.cashflow)

    def test_actual_dependency_graph(self):
        self.assertEqual(review.dependencies(self.dsl), {
            "enter_long": ["close"], "exit_long": ["close"], "enter_short": [], "exit_short": []})
        self.assertIn("mark_close", self.dsl["runtime_inputs"]["informative_columns"])

    def test_mark_source_mutation_changes_graph(self):
        mutated = copy.deepcopy(self.dsl)
        mutated["features"][0]["source"]["column"] = "mark_close"
        self.assertEqual(review.dependencies(mutated)["enter_long"], ["mark_close"])

    def test_unknown_transform_fails_closed(self):
        mutated = copy.deepcopy(self.dsl)
        mutated["features"][0]["transforms"][0]["op"] = "new_operator"
        with self.assertRaisesRegex(ValueError, "unreviewed transform"):
            review.dependencies(mutated)

    def test_archive_source_material_and_native_binding(self):
        report, rows = review.verify(ROOT, ARCHIVE)
        self.assertEqual(report["archive"]["members"], 37)
        self.assertEqual(report["strategy"]["sha256"], review.STRATEGY_SHA)
        self.assertEqual(len(rows), 846)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    ROOT, ARCHIVE = args.root, args.archive
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReviewTests)
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    directory = Path(__file__).resolve().parent
    (directory / "test-results.txt").write_text(stream.getvalue())
    (directory / "test-results.json").write_text(json.dumps({
        "scope": "non-economic offline unit/mutation/static/arithmetic checks",
        "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "skipped": len(result.skipped), "successful": result.wasSuccessful(),
        "test_script_sha256": review.sha(Path(__file__).read_bytes()),
        "verifier_sha256": review.sha((directory / "verify_actual.py").read_bytes()),
        "input_archive_sha256": review.ARCHIVE_SHA,
    }, indent=2) + "\n")
    print(stream.getvalue())
    raise SystemExit(0 if result.wasSuccessful() else 1)
