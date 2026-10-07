"""Offline regression of fixed upstream nodes plus the project patch.

No Freqtrade package import/constructor, live DB, credentials, exchange, or network.
ORM/exchange/RPC and CLI/environment boundaries are explicit test doubles.
"""
from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
import hashlib
import logging
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def original(path):
    import json
    pins = json.loads((ROOT / "upstream.json").read_text())["test_sources"]
    data = (FIXTURES / path).read_bytes()
    assert hashlib.sha256(data).hexdigest() == pins[path]["sha256"], path
    return data.decode()


def functions(source, names, class_name=None, namespace=None):
    tree = ast.parse(source)
    nodes = tree.body
    if class_name:
        nodes = next(n for n in nodes if isinstance(n, ast.ClassDef) and n.name == class_name).body
    selected = [n for n in nodes if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in selected} == set(names)
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), *selected], type_ignores=[])
    env = {} if namespace is None else namespace
    exec(compile(ast.fix_missing_locations(module), "<fixed-upstream-nodes>", "exec"), env)
    return env


def patched(source, patch_path):
    with tempfile.TemporaryDirectory(prefix="qf-ft-offline-") as directory:
        p = Path(directory) / "freqtrade" / "freqtradebot.py"
        p.parent.mkdir()
        p.write_text(source)
        result = subprocess.run(["git", "apply", "--check", str(patch_path)], cwd=directory, capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        subprocess.run(["git", "apply", str(patch_path)], cwd=directory, check=True, capture_output=True)
        return p.read_text()


class ReconciliationRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Block accidental Python-level network attempts throughout these tests.
        cls.network = patch.object(socket.socket, "connect", side_effect=AssertionError("offline test forbids network"))
        cls.network.start()
        cls.addClassCleanup(cls.network.stop)
        cls.raw = original("new/freqtradebot.py")
        cls.source = patched(cls.raw, ROOT / "project.patch")
        original("old-project.patch")
        cls.legacy = patched(original("old/freqtradebot.py"), FIXTURES / "old-project.patch")
        cls.exceptions = {}
        exec(compile(original("new/exceptions.py"), "<fixed-upstream-exceptions>", "exec"), cls.exceptions)

    def setUp(self):
        self.order = SimpleNamespace(order_id="order-1", ft_pair="BTC/USDT", ft_order_side="buy", amount="1", filled="0.2", trade=Mock(), order_date_utc=datetime(2000,1,1,tzinfo=UTC))
        self.observed = dict(id="order-1", symbol="BTC/USDT", side="buy", status="open", amount="1", filled="0.4", remaining="0.6")
        self.orders = [self.order]
        self.trade = SimpleNamespace(session=object(), commit=Mock(), stoploss_reinitialization=Mock())
        self.env = dict(self.exceptions, logger=logging.getLogger("isolated-ft-test"), Trade=self.trade)
        from decimal import Decimal, InvalidOperation
        self.env.update(Decimal=Decimal, InvalidOperation=InvalidOperation)
        functions(self.source, ["validate_order_observation"], namespace=self.env)
        functions(self.source, ["startup_update_open_orders", "cleanup", "startup", "update_trade_state"], "FreqtradeBot", self.env)
        self.bot = SimpleNamespace(config={"dry_run":False, "exchange":{}, "cancel_open_orders_on_exit":True}, exchange=Mock(), update_trade_state=Mock(), cancel_all_open_orders=Mock(), handle_cancel_order=Mock(), check_for_open_trades=Mock())
        self.bot.exchange.fetch_order_or_stoploss_order.return_value = self.observed
        for name in ["startup_update_open_orders", "cleanup", "startup"]:
            setattr(self.bot, name, self.env[name].__get__(self.bot))
        exceptions = ModuleType("freqtrade.exceptions")
        exceptions.__dict__.update(self.exceptions)
        persistence = ModuleType("freqtrade.persistence")
        persistence.Order = SimpleNamespace(get_open_orders=lambda: self.orders)
        package = ModuleType("freqtrade")
        package.__path__ = []
        self.modules = patch.dict(sys.modules, {"freqtrade":package, "freqtrade.exceptions":exceptions, "freqtrade.persistence":persistence})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def assert_pending_without_cancel(self):
        self.assertTrue(self.bot._startup_reconciliation_pending)
        self.bot.cleanup()
        self.bot.cancel_all_open_orders.assert_not_called()
        self.bot.handle_cancel_order.assert_not_called()
        self.bot.exchange.create_order.assert_not_called()
        self.bot.exchange.cancel_order.assert_not_called()

    def test_port_keeps_legacy_validator_and_reconciliation_ast(self):
        def node(src, name, cls=None):
            tree = ast.parse(src)
            nodes = tree.body if cls is None else next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
            return ast.dump(next(n for n in nodes if isinstance(n, ast.FunctionDef) and n.name == name), include_attributes=False)
        self.assertEqual(node(self.source,"validate_order_observation"),node(self.legacy,"validate_order_observation"))
        self.assertEqual(node(self.source,"startup_update_open_orders","FreqtradeBot"),node(self.legacy,"startup_update_open_orders","FreqtradeBot"))
        before = ast.parse(self.raw)
        after = ast.parse(self.source)
        cls = next(n for n in after.body if isinstance(n,ast.ClassDef) and n.name=="FreqtradeBot")
        original_cls = next(n for n in before.body if isinstance(n,ast.ClassDef) and n.name=="FreqtradeBot")
        for n in cls.body:
            if isinstance(n,ast.FunctionDef) and n.name=="cleanup":
                guard = next(x for x in ast.walk(n) if isinstance(x,ast.If) and isinstance(x.test,ast.BoolOp) and "_startup_reconciliation_pending" in ast.dump(x.test))
                guard.test = guard.test.values[0]
            if isinstance(n,ast.FunctionDef) and n.name=="startup_update_open_orders":
                cls.body[cls.body.index(n)] = next(x for x in original_cls.body if isinstance(x,ast.FunctionDef) and x.name==n.name)
        after.body = [n for n in after.body if not (isinstance(n,ast.FunctionDef) and n.name=="validate_order_observation") and not (isinstance(n,ast.ImportFrom) and n.module=="decimal")]
        self.assertEqual(ast.dump(before,include_attributes=False),ast.dump(after,include_attributes=False))

    def test_valid_statuses_and_partial_cancel_keep_observed_quantities(self):
        for status,filled,remaining in [("open","0.4","0.6"),("closed","1","0"),("canceled","0.4","0.6"),("expired","0.4","0.6"),("rejected","0","1")]:
            with self.subTest(status=status):
                self.order.filled = "0" if status=="rejected" else "0.2"
                self.observed.update(status=status,filled=filled,remaining=remaining)
                self.bot.startup_update_open_orders()
                self.assertFalse(self.bot._startup_reconciliation_pending)
                self.bot.update_trade_state.assert_called_with(self.order.trade,"order-1",self.observed,stoploss_order=False)
        self.bot.handle_cancel_order.assert_not_called()

    def test_stoploss_routing_keeps_side_exception_only(self):
        self.order.ft_order_side="stoploss"
        self.observed["side"]="sell"
        self.bot.startup_update_open_orders()
        self.bot.exchange.fetch_order_or_stoploss_order.assert_called_once_with("order-1","BTC/USDT",True)
        self.bot.update_trade_state.assert_called_once_with(self.order.trade,"order-1",self.observed,stoploss_order=True)

    def test_invalid_observations_fail_closed(self):
        changes = [None, {}, {"id":"wrong"},{"symbol":"ETH/USDT"},{"side":"sell"},{"status":"unknown"},{"amount":"2"},{"filled":"0.1"},{"filled":"1.1"},{"filled":"NaN"},{"remaining":"Infinity"},{"remaining":"-1"},{"remaining":"0.5"},{"status":"closed"},{"status":"rejected"},{"amount":None}]
        for delta in changes:
            with self.subTest(delta=delta):
                observed = delta if delta is None or delta=={} else self.observed | delta
                self.bot.exchange.fetch_order_or_stoploss_order.return_value=observed
                with self.assertRaises(self.exceptions["OperationalException"]):
                    self.bot.startup_update_open_orders()
                self.bot.update_trade_state.assert_not_called()
                self.assert_pending_without_cancel()

    def test_missing_quantity_and_nonfinite_intent_rejected(self):
        for field in ["amount","filled","remaining"]:
            with self.subTest(field=field):
                observed=dict(self.observed);del observed[field]
                with self.assertRaises(ValueError): self.env["validate_order_observation"](self.order,observed)
        for amount,prior in [("0","0"),("NaN","0"),("1","Infinity"),("1","-0.1")]:
            with self.subTest(amount=amount,prior=prior):
                self.order.amount=amount;self.order.filled=prior
                with self.assertRaises(ValueError): self.env["validate_order_observation"](self.order,self.observed)

    def test_float_tolerance_does_not_allow_material_conflict(self):
        self.observed["remaining"]="0.6000000000001"
        self.env["validate_order_observation"](self.order,self.observed)
        self.observed["remaining"]="0.600000001"
        with self.assertRaises(ValueError): self.env["validate_order_observation"](self.order,self.observed)

    def test_unknown_old_order_is_not_inferred_canceled_or_exception_leaked(self):
        for name in ["InvalidOrderException","ExchangeError","TemporaryError"]:
            with self.subTest(name=name):
                self.bot.exchange.fetch_order_or_stoploss_order.side_effect=self.exceptions[name]("SYNTHETIC_PRIVATE_RESPONSE")
                with self.assertRaises(self.exceptions["OperationalException"]) as failure:
                    self.bot.startup_update_open_orders()
                self.assertNotIn("SYNTHETIC_PRIVATE_RESPONSE",str(failure.exception))
                self.bot.update_trade_state.assert_not_called()
                self.assert_pending_without_cancel()

    def test_skip_or_orphan_refuses_before_exchange_or_updates(self):
        for mode in ["skip","orphan"]:
            with self.subTest(mode=mode):
                self.bot.config["exchange"]["skip_open_order_update"]=mode=="skip"
                self.order.trade=None if mode=="orphan" else Mock()
                with self.assertRaises(self.exceptions["OperationalException"]): self.bot.startup_update_open_orders()
                self.bot.exchange.fetch_order_or_stoploss_order.assert_not_called()
                self.assert_pending_without_cancel()

    def test_dry_run_performs_no_order_lookup(self):
        self.bot.config["dry_run"]=True
        self.bot.startup_update_open_orders()
        self.bot.exchange.fetch_order_or_stoploss_order.assert_not_called()
        self.bot.update_trade_state.assert_not_called()

    def test_empty_inventory_completes_and_success_cleanup_keeps_upstream_behavior(self):
        self.orders=[]
        self.bot.startup_update_open_orders()
        self.assertFalse(self.bot._startup_reconciliation_pending)
        self.bot.cleanup()
        self.bot.cancel_all_open_orders.assert_called_once()

    def test_update_failure_keeps_pending_and_never_refetches_or_recreates(self):
        self.bot.update_trade_state.side_effect=RuntimeError("SYNTHETIC_DB_FAILURE")
        with self.assertRaises(RuntimeError): self.bot.startup_update_open_orders()
        self.assert_pending_without_cancel()
        self.bot.exchange.fetch_order_or_stoploss_order.assert_called_once()

    def test_partial_progress_is_not_rolled_back_or_completed_on_later_failure(self):
        second=SimpleNamespace(**vars(self.order));second.order_id="order-2"
        self.orders.append(second)
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect=[self.observed,self.exceptions["InvalidOrderException"]("unknown")]
        with self.assertRaises(self.exceptions["OperationalException"]): self.bot.startup_update_open_orders()
        self.bot.update_trade_state.assert_called_once()
        self.assert_pending_without_cancel()

    def test_cleanup_without_session_preserves_new_upstream_guard(self):
        del self.trade.session
        self.bot.cleanup()
        self.bot.cancel_all_open_orders.assert_not_called()
        self.bot.check_for_open_trades.assert_not_called()
        self.trade.commit.assert_not_called()
        self.bot.exchange.close.assert_called_once()

    def test_real_update_trade_state_consumes_validated_response_without_refetch(self):
        self.bot.update_trade_state=self.env["update_trade_state"].__get__(self.bot)
        self.order.trade.select_order_by_order_id.return_value=self.order
        self.bot.exchange.check_order_canceled_empty.return_value=False
        self.bot.order_obj_or_raise=Mock(return_value=self.order)
        self.bot.handle_order_fee=Mock()
        self.bot._update_trade_after_fill=Mock(return_value=self.order.trade)
        self.bot.order_close_notify=Mock()
        self.bot.startup_update_open_orders()
        self.order.trade.update_order.assert_called_once_with(self.observed)
        self.bot.exchange.fetch_order_or_stoploss_order.assert_called_once()
        self.trade.commit.assert_called_once()
        self.assertFalse(self.bot._startup_reconciliation_pending)

    def test_cli_worker_failure_exits_two_and_cleanup_cannot_cancel(self):
        from enum import Enum
        class State(Enum):
            RUNNING=1; PAUSED=2; STOPPED=3; RELOAD_CONFIG=4
        self.bot.state=State.RUNNING
        self.bot.notify_status=Mock()
        self.bot.wallets=Mock()
        self.bot.rpc=Mock()
        self.bot.pairlists=Mock()
        self.bot.protections=Mock()
        self.bot.strategy=Mock()
        self.bot.startup_backpopulate_precision=Mock()
        self.bot.update_all_liquidation_prices=Mock()
        self.bot.update_funding_fees=Mock()
        self.env.update(migrate_live_content=Mock(),set_startup_time=Mock())
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect=self.exceptions["InvalidOrderException"]("unknown")
        worker_env={"State":State,"logger":self.env["logger"]}
        functions(original("new/worker.py"),["_worker","run","exit"],"Worker",worker_env)
        worker=SimpleNamespace(freqtrade=self.bot,_notify=Mock(),_throttle=Mock())
        for name in ["_worker","run","exit"]: setattr(worker,name,worker_env[name].__get__(worker))
        worker_module=ModuleType("freqtrade.worker");worker_module.Worker=Mock(return_value=worker)
        with patch.dict(sys.modules,{"freqtrade.worker":worker_module}), patch.object(signal,"signal"):
            cli_env={"signal":signal,"logger":self.env["logger"]}
            functions(original("new/trade_commands.py"),["start_trading"],namespace=cli_env)
            main_env=dict(self.exceptions,sys=sys,logger=self.env["logger"],__version__="2026.9",DOCS_LINK="OFFLINE",setup_logging_pre=Mock(),asyncio_setup=Mock(),gc_set_threshold=Mock(),set_mp_start_method=Mock())
            main_env["Arguments"]=Mock(return_value=SimpleNamespace(get_parsed_arg=lambda:{"func":cli_env["start_trading"]}))
            functions(original("new/main.py"),["main"],namespace=main_env)
            with self.assertRaises(SystemExit) as failure: main_env["main"]([])
        self.assertEqual(failure.exception.code,2)
        worker._throttle.assert_not_called()
        self.bot.update_all_liquidation_prices.assert_not_called()
        self.bot.update_funding_fees.assert_not_called()
        self.bot.cancel_all_open_orders.assert_not_called()
        self.assertTrue(self.bot._startup_reconciliation_pending)

    def test_new_upstream_without_patch_still_has_disabled_reconciliation_gap(self):
        env=dict(self.env)
        functions(self.raw,["startup_update_open_orders"],"FreqtradeBot",env)
        self.bot.config["exchange"]["skip_open_order_update"]=True
        env["startup_update_open_orders"](self.bot)
        self.assertFalse(hasattr(self.bot,"_startup_reconciliation_pending"))
        self.bot.exchange.fetch_order_or_stoploss_order.assert_not_called()

    def test_new_upstream_unknown_old_order_counterexample_infers_cancel(self):
        env=dict(self.env,Order=SimpleNamespace(get_open_orders=lambda:self.orders),datetime=datetime,UTC=UTC,timedelta=timedelta,constants=SimpleNamespace(CANCEL_REASON={"TIMEOUT":"synthetic_timeout"}))
        functions(self.raw,["startup_update_open_orders"],"FreqtradeBot",env)
        self.order.to_ccxt_object=Mock(return_value=dict(self.observed))
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect=self.exceptions["InvalidOrderException"]("synthetic_missing")
        env["startup_update_open_orders"](self.bot)
        self.bot.handle_cancel_order.assert_called_once()
        self.assertEqual(self.bot.handle_cancel_order.call_args.args[0]["status"],"canceled")


if __name__ == "__main__":
    unittest.main(verbosity=2)
