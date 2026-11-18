import json
import re
from datetime import timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import account_report_source as source
from tools import r55_current_report_assemble as assembly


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


class AccountReportCompositionTest(unittest.TestCase):
    def test_current_capture_uses_old_report_and_same_window_only(self):
        from hashlib import sha256
        from subprocess import CompletedProcess

        selected = "a" * 64
        window = {"start": START, "end": END}
        original = br"""def collect_research_operating_v1(root, **kwargs):
    return {'current_mini_hub_v1': {}, 'window': window, 'observed_at': kwargs['observed_at']}
def _owner_scale_markdown(report, current, view, test_draft):
    return 'header\nold report\n'
"""
        source_bytes = assembly.ACCOUNT_SOURCE.read_bytes()
        compiled = assembly.compose_account_readout(original, assembly.ACCOUNT_READOUT.read_bytes(), source_bytes)
        self.assertTrue(compiled.startswith(original))
        ns = {
            "Path": Path, "re": re, "hashlib": __import__("hashlib"), "window": window,
            "_ri_time": source._stamp, "_ri_json": lambda data, **_: json.loads(data),
            "_ri_dump": lambda obj: json.dumps(obj, sort_keys=True).encode(),
            "_current_document": lambda path, bound: ({"selected_package_sha256": selected}, {}),
        }
        exec(compile(compiled, "actual-composer-fixture", "exec"), ns)
        observed = source._stamp(END) + timedelta(seconds=8)
        payload = {"schema": "qf.report-account-source.v1", "status": "READ",
                   "selected_package_sha256": selected,
                   "sample": {"at": observed.isoformat(), "equity": "10"},
                   "cashflow": {"start": START, "end_exclusive": END,
                                "usdt_realized_trade_cashflow": "-0.30", "usdt_transfer": "1"}}
        with patch("subprocess.run", return_value=CompletedProcess([], 0, json.dumps(payload).encode())) as command:
            view = ns["collect_research_operating_v1"](source.ROOT, observed_at=observed.isoformat())
            current = view["current_mini_hub_v1"]
            self.assertEqual(current["owner_account_v1"], payload)
            self.assertEqual(command.call_args.args[0][-3:], [START, END, selected])
            digest = view.pop("projection_sha256")
            self.assertEqual(digest, sha256(ns["_ri_dump"](view)).hexdigest())
            report = ns["_owner_scale_markdown"]({}, current, view, False)
            self.assertIn("交易已实现净现金流 -0.30", report)
            self.assertIn("净划转 1", report)
            self.assertIn("old report\n", report)
            self.assertEqual(ns["_owner_scale_markdown"]({}, {}, view, False), "header\nold report\n")
            missed = ns["_account_window_readout"](source.ROOT, window, observed + timedelta(minutes=5))
            self.assertEqual(missed["reason"], "ACCOUNT_SAMPLE_MISSED_NATURAL_WINDOW")
            command.assert_called_once()


if __name__ == "__main__":
    unittest.main()
