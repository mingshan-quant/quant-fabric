import json
import unittest
from unittest.mock import patch

from tools import account_report_source as source


START = "2026-11-17T22:00:00Z"
END = "2026-11-18T22:00:00Z"
LEFT = source._millisecond(source._stamp(START))


def income(kind, txn, amount, *, asset="USDT", time=LEFT):
    return dict(incomeType=kind, tranId=txn, asset=asset, time=time, income=amount)


class Reader:
    def __init__(self, pages):
        self.calls = []
        self.pages = iter(pages)

    def read(self, endpoint, params):
        self.calls.append((endpoint, params))
        return next(self.pages)


class AccountIncomeTest(unittest.TestCase):
    def setUp(self):
        pp = patch.object(source, "PAGE_SIZE", 3)
        pp.start()
        self.addCleanup(pp.stop)

    def test_signed_costs_transfer_other_asset_and_duplicate(self):
        fee = income("COMMISSION", 7, "-0.30")
        reader = Reader([
            [income("REALIZED_PNL", 7, "1.00"), fee, income("FUNDING_FEE", 8, "-0.25")],
            [dict(fee, tranId="007"), income("TRANSFER", 9, "10"), income("COMMISSION", 10, "-0.02", asset="BNB")],
            [income("NEW_TYPE", 11, "3")],
        ])
        report = source.read_window(reader, START, END)
        self.assertEqual(report["usdt_realized_trade_cashflow"], "0.45")
        self.assertEqual(report["usdt_transfer"], "10")
        self.assertEqual(len(report["rows"]), 6)
        self.assertIn(dict(asset="BNB", type="COMMISSION", amount="-0.02", count=1), report["totals"])
        self.assertIn(dict(asset="USDT", type="NEW_TYPE", amount="3", count=1), report["totals"])
        self.assertEqual(reader.calls, [(source.INCOME, dict(startTime=LEFT, endTime=LEFT+86_400_000-1,
                                                             page=i, limit=3)) for i in (1, 2, 3)])
        json.dumps(report)

    def test_duplicate_identity_with_different_amount_fails(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_CONFLICT"):
            source.read_window(Reader([[income("COMMISSION", 1, "-0.5"),
                                        income("COMMISSION", 1, "-0.6")]]), START, END)

    def test_exact_right_edge_fails_instead_of_counting_on_both_days(self):
        with self.assertRaisesRegex(ValueError, "INCOME_ROW"):
            row = income("FUNDING_FEE", 11, "1", time=LEFT+86_400_000)
            source.read_window(Reader([[row]]), START, END)

    def test_full_final_page_cannot_be_reported_as_complete(self):
        with patch.object(source, "PAGE_LIMIT", 1):
            with self.assertRaisesRegex(ValueError, "PAGE_LIMIT"):
                source.read_window(Reader([[income("COMMISSION", i, "-0.1") for i in range(3)]]), START, END)


if __name__ == "__main__":
    unittest.main()
