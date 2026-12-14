"""Shadow promotion report over fine-analysis requests (#1239 item 1)."""
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").is_file())
sys.path.insert(0, str(ROOT / "tools"))
import research_promotion_shadow as shadow  # noqa: E402


def request(terminal, **change):
    value = dict(schema="qf.fine-analysis-request.v1", experiment_id="e-" + terminal[:4],
                 terminal_record_id=terminal, fee_multiplier=2, trades=51, historical_profit=13.6,
                 historical_drawdown=64.4, lookahead="NOT_EXECUTED", recursive="NOT_EXECUTED",
                 economic_qualification="NOT_GRANTED")
    value.update(change)
    return value


class PromotionShadow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / "freeze/fine-analysis-requests"
        self.folder.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, terminal, value):
        (self.folder / (terminal + ".json")).write_text(json.dumps(value))

    def test_verdicts_and_reasons_come_from_the_criteria_module(self):
        self.put("a" * 64, request("a" * 64))
        self.put("b" * 64, request("b" * 64, trades=12, historical_profit=5))
        self.put("c" * 64, request("c" * 64, trades=40, historical_profit=-1))
        self.put("d" * 64, request("d" * 64, lookahead="PASS", recursive="PASS"))
        r = shadow.report(self.root, minimum_trades=30)
        self.assertEqual(r["verdicts"], {"PENDING": 2, "REJECT": 2})
        self.assertEqual(r["failed"], {"trades 12 < minimum 30": 1, "net after costs not positive": 1})
        self.assertEqual(r["not_executed"], {"drawdown": 4, "lookahead": 3, "out_of_sample": 4})
        self.assertEqual(r["unreadable"], [])
        self.assertTrue(all(row["criteria"] == "promotion-criteria-v1" for row in r["rows"]))

    def test_drawdown_counts_only_with_a_wallet_and_limit(self):
        self.put("a" * 64, request("a" * 64))
        r = shadow.report(self.root, minimum_trades=30, wallet=Decimal(1000), limit=Decimal("0.05"))
        self.assertEqual(r["rows"][0]["failed"], ["max drawdown above limit"])
        r = shadow.report(self.root, minimum_trades=30, wallet=Decimal(1000), limit=Decimal("0.07"))
        self.assertEqual((r["rows"][0]["verdict"], r["rows"][0]["not_executed"]),
                         ("PENDING", ["lookahead", "out_of_sample"]))

    def test_unreadable_requests_are_listed_not_scored(self):
        self.put("a" * 64, request("a" * 64, schema="other"))
        self.put("b" * 64, request("c" * 64))
        self.put("d" * 64, request("d" * 64, trades=True))
        self.put("e" * 64, request("e" * 64, historical_profit="NaN"))
        self.put("f" * 64, request("f" * 64, fee_multiplier=1))
        r = shadow.report(self.root, minimum_trades=30)
        self.assertEqual((r["requests"], len(r["unreadable"])), (0, 5))

    def test_minimum_trades_bounds_and_missing_root(self):
        self.put("a" * 64, request("a" * 64))
        with self.assertRaises(ValueError):
            shadow.report(self.root, minimum_trades=1)
        self.assertEqual(shadow.report(self.root / "absent", minimum_trades=30)["requests"], 0)
        with self.assertRaises(SystemExit):
            shadow.main(["--root", str(self.root), "--wallet", "1000"])


if __name__ == "__main__":
    unittest.main()
