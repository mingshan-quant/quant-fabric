"""Deterministic paper-only risk regression with a synthetic quote, no network."""
from decimal import Decimal as D
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor.paper_bot import PaperBot

Q = {"bid": D("100"), "ask": D("101"), "exchange_ms": 1,
     "source": "SYNTHETIC-fake-market-not-a-live-receipt"}


class PaperRisk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "paper.sqlite3"
        self.b = PaperBot(self.path)

    def tearDown(self): self.tmp.cleanup()

    def test_open_close_cancel_reconcile_real_paper_state(self):
        self.assertEqual(self.b.action("limit", "PLACE_LIMIT", Q)["status"], "OPEN_ORDER")
        self.assertEqual(self.b.action("cancel", "CANCEL", Q)["status"], "CANCELED")
        self.assertTrue(self.b.action("open", "OPEN", Q)["filled"])
        self.assertEqual(self.b.action("check", "RECONCILE", Q)["status"], "RECONCILED")
        out = self.b.action("close", "CLOSE", Q)
        self.assertTrue(out["filled"]); self.assertEqual(out["quantity_after"], "0")

    def test_idempotent_after_restart_and_flat_close_never_reverses(self):
        first = self.b.action("once", "OPEN", Q)
        b = PaperBot(self.path)
        again = b.action("once", "OPEN", Q)
        self.assertEqual(first["quantity"], again["quantity"]); self.assertTrue(again["duplicate"])
        b.action("close", "CLOSE", Q)
        self.assertEqual(b.action("again", "CLOSE", Q)["status"], "ALREADY_FLAT")

    def test_fault_stops_entries_but_allows_position_management(self):
        self.b.action("open", "OPEN", Q)
        self.b.action("fault", "RISK", Q, fault="reconciliation_mismatch")
        self.assertEqual(self.b.action("no-open", "OPEN", Q)["status"], "REJECTED")
        self.assertTrue(self.b.action("close", "CLOSE", Q)["filled"])
        self.assertEqual(self.b.action("post", "RECONCILE", Q)["halt_new_entries"], "reconciliation_mismatch")

    def test_daily_loss_and_drawdown_include_funding(self):
        out = self.b.action("loss", "RISK", Q, funding="-6")
        self.assertEqual(out["halt_new_entries"], "DAILY_LOSS_5_PERCENT")
        out = self.b.action("loss2", "RISK", Q, funding="-15")
        self.assertEqual(out["halt_new_entries"], "DRAWDOWN_20_PERCENT")

    def test_risk_caps_and_database_separation(self):
        for margin, leverage in (("21", 1), ("1", 4), ("0", 1)):
            self.assertEqual(self.b.action(f"reject-{margin}-{leverage}", "OPEN", Q, margin=margin, leverage=leverage)["status"], "REJECTED")
        with self.assertRaises(ValueError): PaperBot(self.path, capital="200")
        with self.assertRaises(ValueError): PaperBot(self.path.parent / "live.sqlite3")


if __name__ == "__main__": unittest.main()
