"""Fake exchange only. No keys/network; this is not a live-money receipt."""
import copy
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from executor.live_once import Halt, once, quantity

FILTERS = [{"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001", "maxQty": "1000"},
           {"filterType": "MARKET_LOT_SIZE", "stepSize": "0.002", "minQty": "0.002", "maxQty": "100"},
           {"filterType": "MIN_NOTIONAL", "notional": "5"}]
LIMITS = {"enable_once": True, "enable_continuous": False, "withdrawal_disabled_confirmed": True,
          "day_utc": datetime.now(timezone.utc).date().isoformat(),
          "owner_rule_system_receipt": "SYNTHETIC-Owner-system", "simulated_chain_receipt": "SYNTHETIC-paper",
          "capital_usdt": "100", "notional_usdt": "6", "max_leverage": 1,
          "day_start_equity_usdt": "100", "peak_equity_usdt": "100"}


class FakeExchange:
    def __init__(self, amount="0", timeout=False, query_fails=False):
        self.amount = amount; self.timeout = timeout; self.query_fails = query_fails
        self.posts = []; self.order = {}; self.calls = []; self.equity = "100"
    def call(self, method, path, params=None, **kwargs):
        self.calls.append((method, path))
        if path == "/fapi/v1/order" and method == "POST":
            self.posts.append(dict(params)); self.order = dict(params, status="FILLED", clientOrderId=params["newClientOrderId"])
            if params.get("reduceOnly") == "true": self.amount = "0"
            else: self.amount = params["quantity"]
            if self.timeout: raise TimeoutError("SYNTHETIC")
            return self.order
        if path == "/fapi/v1/order":
            if self.query_fails: raise TimeoutError("SYNTHETIC")
            return self.order
        if path == "/fapi/v1/time": return {"serverTime": int(time.time()*1000)}
        if path == "/fapi/v1/symbolConfig": return [{"symbol": "BNBUSDT", "marginType": "ISOLATED", "leverage": "1"}]
        if path == "/fapi/v1/positionSide/dual": return {"dualSidePosition": False}
        if path == "/fapi/v3/positionRisk": return [{"symbol": "BNBUSDT", "positionAmt": self.amount}]
        if path == "/fapi/v1/openOrders": return []
        if path == "/fapi/v3/account": return {"totalMarginBalance": self.equity, "availableBalance": "100"}
        if path == "/fapi/v1/exchangeInfo": return {"symbols": [{"symbol": "BNBUSDT", "status": "TRADING", "contractType": "PERPETUAL", "filters": FILTERS}]}
        if path == "/fapi/v1/ticker/bookTicker": return {"askPrice": "100", "time": int(time.time()*1000)}
        raise AssertionError("unexpected fake request")


class UserLivePreparation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.db = Path(self.tmp.name).resolve() / "live.sqlite3"
    def tearDown(self): self.tmp.cleanup()
    def run_once(self, ex, action="open", limits=None, ident="qf-offline-test"):
        return once(ex, limits or copy.deepcopy(LIMITS), self.db, ident, "BNBUSDT", action)

    def test_default_command_does_not_read_keys_or_network(self):
        q = subprocess.run([sys.executable, "-I", str(ROOT/"executor/live_once.py")], capture_output=True)
        self.assertEqual(q.returncode, 0); self.assertIn(b"LIVE_DISABLED", q.stdout)

    def test_runtime_steps_minimum_and_safe_integer_not_float_quantity(self):
        self.assertEqual(quantity("6", "100", FILTERS), "0.06")
        with self.assertRaises(Halt): quantity("4", "100", FILTERS)
        unusual = [{"filterType": "LOT_SIZE", "stepSize": "0.003", "minQty": "0.001", "maxQty": "100"},
                   {"filterType": "MARKET_LOT_SIZE", "stepSize": "0.002", "minQty": "0.001", "maxQty": "100"}]
        self.assertEqual(quantity("6.5", "100", unusual), "0.060")

    def test_single_post_then_exit_and_restart_only_reconciles(self):
        ex = FakeExchange(); self.assertEqual(self.run_once(ex)["status"], "SINGLE_ORDER_RETURNED")
        out = self.run_once(ex); self.assertEqual(out["status"], "RECONCILED_PREVIOUS_INTENT")
        self.assertEqual(len(ex.posts), 1)

    def test_timeout_queries_once_and_never_resubmits(self):
        for fail in (False, True):
            with self.subTest(query_fails=fail):
                ex = FakeExchange(timeout=True, query_fails=fail)
                result = self.run_once(ex, ident="qf-timeout-"+str(fail))
                self.assertIn(result["status"], ("RECONCILED_AFTER_UNKNOWN", "UNKNOWN_NO_RESUBMIT"))
                self.assertEqual(len(ex.posts), 1)

    def test_request_id_binding_and_stale_risk_day_rejected(self):
        ex = FakeExchange(); self.run_once(ex)
        with self.assertRaisesRegex(Halt, "request_id_binding_changed"):
            self.run_once(ex, "close")
        limits = copy.deepcopy(LIMITS); limits["day_utc"] = "2000-01-01"
        with self.assertRaisesRegex(Halt, "current_frozen_utc_day_required"):
            self.run_once(FakeExchange(), limits=limits, ident="qf-stale-day")

    def test_close_is_reduce_only_and_flat_never_reverses(self):
        for amount, side in (("0.2", "SELL"), ("-0.2", "BUY")):
            with self.subTest(amount=amount):
                ex=FakeExchange(amount); self.run_once(ex, "close", ident="qf-close-"+side)
                self.assertEqual(ex.posts[0]["reduceOnly"], "true"); self.assertEqual(ex.posts[0]["side"], side)
        ex=FakeExchange(); self.assertEqual(self.run_once(ex, "close")["status"], "ALREADY_FLAT"); self.assertFalse(ex.posts)

    def test_closed_gate_continuous_mode_and_drawdown_do_not_post(self):
        for patch in ({"enable_once": False}, {"enable_continuous": True}, {"withdrawal_disabled_confirmed": False},
                      {"capital_usdt": "501"}, {"notional_usdt": "11"}, {"max_leverage": 4}):
            limits=copy.deepcopy(LIMITS);limits.update(patch);ex=FakeExchange()
            with self.subTest(patch=patch),self.assertRaises(Halt):self.run_once(ex,limits=limits)
            self.assertFalse(ex.posts)
        ex=FakeExchange();ex.equity="94"
        with self.assertRaises(Halt):self.run_once(ex)
        self.assertFalse(ex.posts)


if __name__ == "__main__": unittest.main()
