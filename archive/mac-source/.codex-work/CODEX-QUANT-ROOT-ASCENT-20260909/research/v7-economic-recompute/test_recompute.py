"""In-memory negative checks; no exchange, engine, filesystem mutation or task."""
import copy
import io
import json
import unittest
import zipfile
from datetime import datetime, timezone
from decimal import Decimal as D, localcontext

import recompute as r


class RecomputeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capsule = r.checked_file(r.RESEARCH / "v7-native.zip", r.PINS["capsule"])
        cls.members, _ = r.validate_capsule(cls.capsule)
        cls.trade = r.parse(cls.members["stats.json"])["strategy"][r.STRATEGY]["trades"][0]
        task = r.parse(r.checked_file(r.PROGRAM / "baseline.task.json", r.PINS["task"]))
        cls.contract = task["params"]["cashflow_evidence_contract"]
        cls.events = [{"cashflow_short": D("0.049536746475550080"), "funding_rate": D("0.0001")}]

    def test_actual_pinned_full_chain(self):
        result = r.audit()
        self.assertEqual(result["totals"]["native_net"], D("14.91371551"))
        self.assertEqual(result["funding"]["in_position_events"], 130)
        self.assertEqual(result["funding"]["in_position_zero_events"], 56)
        self.assertFalse(result["formal_hermes_acceptance"])
        self.assertFalse(result["production_mutation"])

    def test_source_member_tamper(self):
        members = dict(self.members)
        members["stats.json"] += b" "
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            for name, data in members.items():
                z.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "source_member_hash"):
            r.validate_capsule(archive.getvalue())

    def test_extra_capsule_member(self):
        with self.assertRaisesRegex(ValueError, "zip_members"):
            r.read_members(self.capsule, {"stats.json"}, exact=True)

    def test_duplicate_zip_member(self):
        import warnings
        archive = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("a", b"1")
                z.writestr("a", b"2")
        with self.assertRaisesRegex(ValueError, "duplicate_zip_member"):
            r.read_members(archive.getvalue(), {"a"})

    def test_unsafe_zip_path(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("../a", b"1")
        with self.assertRaisesRegex(ValueError, "unsafe_zip_path"):
            r.read_members(archive.getvalue(), {"../a"})

    def test_json_duplicates_and_nonfinite(self):
        for text in ['{"a":1,"a":2}', '[NaN]', '[Infinity]']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                r.parse(text)

    def test_short_cashflow_and_funding_added_once(self):
        row = r.ledger(self.trade, self.events, self.contract)
        self.assertEqual(row["short_open_economic_price_leg"], D("97.1792"))
        self.assertEqual(row["short_close_economic_price_leg"], D("-95.6144"))
        self.assertEqual(row["reconstructed_net"], D("1.517939946475550080"))
        with self.assertRaisesRegex(ValueError, "funding_reconciliation"):
            r.ledger(self.trade, self.events * 2, self.contract)

    def test_funding_sign_tamper(self):
        with self.assertRaisesRegex(ValueError, "funding_reconciliation"):
            r.ledger(self.trade, [{"cashflow_short": -self.events[0]["cashflow_short"]}], self.contract)

    def test_side_leverage_fee_tamper(self):
        for key, value in [("is_short", False), ("leverage", 2), ("fee_open", D("0")), ("is_open", True)]:
            trade = copy.deepcopy(self.trade)
            trade[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                r.ledger(trade, self.events, self.contract)

    def test_order_and_native_net_tamper(self):
        for kind in ("side", "amount", "net"):
            trade = copy.deepcopy(self.trade)
            if kind == "side":
                trade["orders"][0]["ft_order_side"] = "buy"
            elif kind == "amount":
                trade["orders"][0]["amount"] *= 2
            else:
                trade["profit_abs"] += D("0.0000001")
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                r.ledger(trade, self.events, self.contract)

    def test_row_gap_duplicate_and_boundary(self):
        component = {"expected_cadence_ms": 8, "row_count": 2,
                     "first_timestamp_ms": 0, "last_timestamp_ms": 8}
        r.validate_rows([[0, 1, 1, 1, 1, 0], [8, 1, 1, 1, 1, 0]], component)
        for timestamp in [0, 16, 7]:
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                r.validate_rows([[0, 1, 1, 1, 1, 0], [timestamp, 1, 1, 1, 1, 0]], component)

    def test_ambiguous_funding_boundary_fails(self):
        with self.assertRaisesRegex(ValueError, "unresolved_settlement_boundary"):
            r.funding_events(self.trade, [[self.trade["open_timestamp"], D("0.0001")]], {})

    def test_native1000_not_rescaled(self):
        with self.assertRaisesRegex(ValueError, "native1000"):
            r.metrics([], D(100))

    def test_stress_is_alternative_not_double_slippage(self):
        row = r.ledger(self.trade, self.events, self.contract)
        self.assertEqual(row["net_after_slippage_native_anchor"], D("1.42154315"))
        self.assertEqual(row["stress_net_native_anchor"], D("1.32514635"))
        self.assertEqual(row["stress_additional_fee"], 0)
        self.assertEqual(row["stress_adverse_funding"], 0)


if __name__ == "__main__":
    with localcontext() as context:
        context.prec = 40
        output = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(RecomputeTests)
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
        print(json.dumps({"observed_at_utc": datetime.now(timezone.utc).isoformat(),
                          "tests": result.testsRun, "failures": len(result.failures),
                          "errors": len(result.errors), "passed": result.wasSuccessful(),
                          "scope": "local pure arithmetic and in-memory tamper tests; no backtest or production calls",
                          "recompute_sha256": r.sha((r.HERE / "recompute.py").read_bytes()),
                          "test_sha256": r.sha((r.HERE / "test_recompute.py").read_bytes()),
                          "input_pins": r.PINS, "output": output.getvalue()}, indent=2))
        raise SystemExit(0 if result.wasSuccessful() else 1)
