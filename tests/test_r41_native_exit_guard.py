"""Real Core guard/hooks with synthetic SDK/ORM seams and private SQLite only.

The small callback models cached-amount -> cancellation -> create ordering; it
is not Freqtrade source or a native canary. No SDK installation, exchange, live
keys, worker or Root state is used. Scope is new prepared keyless TEST futures
with stoploss_on_exchange=False. This does not reconcile old runs or establish
ordinary EXIT deduplication across callbacks. Existing SDK-specific tests are
separate evidence; no SDK source/log bundle belongs in this repository test.
"""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import hashlib
import io
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from executor import freqtrade_bootstrap as boot
from executor.daily_native_intents import DailyNativeIntents
from executor.daily_probe_ctl import encoded


PAIR = "ETH/USDT:USDT"
NOW = datetime(2026, 10, 24, tzinfo=timezone.utc)


class NativeExitGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name).resolve()
        self.control = self.state / "entry_gate.json"
        self.binding = dict(mode="DRYRUN", package_sha256="a" * 64,
            run_id="dry-" + "a" * 32, strategy_class="SyntheticExitStrategy",
            pairs=[PAIR], leverage_max=1, expires_at="2026-11-01T00:00:00Z")
        self.good = dict(package_sha256=self.binding["package_sha256"],
            run_id=self.binding["run_id"], observed_at="2026-10-24T00:00:00Z",
            valid_until="2026-10-24T00:00:15Z", reconciliation="PASS",
            new_entries_allowed=True, equity="500", day_start_equity="500", peak_equity="500")
        self.control.write_text(json.dumps(self.good))
        self.guard = boot.EntryGuard(self.binding, self.control, self.state)
        allow = self.guard.allow
        self.guard.allow = lambda **kw: allow(now=kw.get("now") or NOW)
        self.open_trades = []
        self.after_cancel = None
        self.callback_calls = 0
        owner = self

        class Exchange:
            def __init__(self):
                self._config = {"dry_run": True}
                self.calls = []
                self.unknown = False

            def amount_to_precision(self, pair, amount):
                quantity = Decimal(str(amount))
                if not quantity.is_finite():
                    raise InvalidOperation
                return float(quantity.quantize(Decimal("0.001"), rounding=ROUND_DOWN))

            def create_order(self, *, pair, ordertype, side, amount, rate, leverage,
                             time_in_force="GTC", reduceOnly=False, initial_order=True):
                self.calls.append(dict(pair=pair, side=side, amount=amount, rate=rate,
                    leverage=leverage, reduceOnly=reduceOnly, initial_order=initial_order))
                if self.unknown:
                    raise TimeoutError("SYNTHETIC_UNKNOWN_AFTER_CREATE")
                return {"id": "dry_run_synthetic_" + str(len(self.calls))}

        class Bot:
            def __init__(self, config):
                self.config = config

            def process(self):
                return owner.process_hook(self)

            def get_valid_enter_price_and_stake(self, *args, **kwargs):
                return 2400, 24, 1

            def execute_entry(self, *args, **kwargs):
                raise AssertionError("original entry callback is outside this seam")

            def execute_trade_exit(self, trade, limit, exit_check, **kwargs):
                owner.callback_calls += 1
                cached_amount = trade.amount
                if owner.after_cancel is not None:
                    after_cancel, owner.after_cancel = owner.after_cancel, None
                    after_cancel(trade)
                return self.exchange.create_order(pair=trade.pair, ordertype="limit",
                    side=trade.exit_side, amount=cached_amount, rate=limit,
                    leverage=trade.leverage, reduceOnly=True, initial_order=False)

        # Construct before installing the real __init__ hook: successful prepared
        # source/namespace attestation is deliberately not simulated here.
        self.exchange = Exchange()
        self.Bot = Bot
        self.bot = Bot(dict(dry_run=True, trading_mode="futures", exchange={}))
        self.bot.exchange = self.exchange
        self.bot.strategy = NS(timeframe="1m", order_types={"stoploss_on_exchange": False})
        self.bot.dataprovider = NS(get_analyzed_dataframe=lambda *_: (None, None))
        self.DependencyException = type("DependencyException", (Exception,), {})
        modules = {name: types.ModuleType(name) for name in (
            "freqtrade", "freqtrade.freqtradebot", "freqtrade.exchange",
            "freqtrade.enums", "freqtrade.exceptions", "freqtrade.persistence")}
        modules["freqtrade"].__version__ = "2026.9"  # Synthetic import seam, not SDK evidence.
        modules["freqtrade.freqtradebot"].FreqtradeBot = Bot
        modules["freqtrade.exchange"].Exchange = Exchange
        modules["freqtrade.exchange"].timeframe_to_seconds = lambda _: 60
        modules["freqtrade.enums"].State = NS(RUNNING="RUNNING", PAUSED="PAUSED")
        modules["freqtrade.exceptions"].DependencyException = self.DependencyException
        modules["freqtrade.persistence"].Trade = NS(get_open_trades=lambda: self.open_trades)
        imports = patch.dict(sys.modules, modules)
        imports.start(); self.addCleanup(imports.stop)
        writes = patch.object(boot, "atomic", side_effect=AssertionError("unexpected runtime write"))
        writes.start(); self.addCleanup(writes.stop)
        self.original_create_order = Exchange.create_order
        boot.install_hooks(self.binding, self.guard)
        self.trade = self.fresh_trade()

    def test_optional_forecast_scope_does_not_block_dry_run_hooks(self):
        binding = dict(self.binding, account_gate_scope=None)
        previous_process = self.Bot.process
        with patch.object(type(self.exchange), "create_order", self.original_create_order):
            boot.install_hooks(binding, self.guard)
        self.assertIsNot(self.Bot.process, previous_process)

    def test_successful_process_publishes_actual_cached_candle_not_heartbeat_time(self):
        self.process_hook = lambda bot: "original_result"
        frame = NS(empty=False, iloc=[dict(date=NOW, enter_long=0, enter_short=1)])
        self.bot.dataprovider.get_analyzed_dataframe = lambda *_: (frame, None)
        boot.atomic.side_effect = None
        with patch.object(boot, "process_start_ticks", return_value=123):
            self.assertEqual(self.bot.process(), "original_result")
        path, heartbeat = boot.atomic.call_args.args
        self.assertEqual(Path(path), Path("/state/guardian_heartbeat.json"))
        cursor = heartbeat["analysis_cursor"]
        self.assertEqual((cursor["state"], cursor["timeframe"]), ("CACHED_AFTER_PROCESS", "1m"))
        self.assertEqual(cursor["pairs"][PAIR], dict(state="OBSERVED",
            candle_open_at="2026-10-24T00:00:00Z", cache_updated_at=None, enter_long=0, enter_short=1))
        self.assertTrue(heartbeat["new_entries_allowed"])
        self.assertEqual(self.exchange.calls, [])

    def test_outer_cursor_fault_does_not_fail_successful_original_process(self):
        self.process_hook = lambda bot: "original_result"
        boot.atomic.side_effect = None
        with patch.object(boot, "analysis_cursor", side_effect=RuntimeError("telemetry")), \
                patch.object(boot, "process_start_ticks", return_value=123):
            self.assertEqual(self.bot.process(), "original_result")
        heartbeat = boot.atomic.call_args.args[1]
        self.assertEqual(heartbeat["analysis_cursor"]["state"], "CURSOR_UNAVAILABLE")
        self.assertTrue(heartbeat["new_entries_allowed"])
        self.assertEqual(self.exchange.calls, [])

    def test_missing_or_failed_analysis_is_unknown_without_affecting_process(self):
        self.process_hook = lambda bot: "original_result"
        for frame, expected in ((None, "EMPTY"),
                               (NS(empty=False, iloc=[dict(date="bad")]), "UNKNOWN")):
            with self.subTest(expected=expected), patch.object(boot, "process_start_ticks", return_value=123):
                self.bot.dataprovider.get_analyzed_dataframe = lambda *_: (frame, None)
                boot.atomic.side_effect = None
                self.assertEqual(self.bot.process(), "original_result")
                cursor = boot.atomic.call_args.args[1]["analysis_cursor"]
                self.assertEqual(cursor["pairs"][PAIR]["state"], expected)
                self.assertEqual(self.exchange.calls, [])

    def test_failed_process_does_not_relabel_cached_analysis_as_current(self):
        def fail(bot): raise RuntimeError("original_process_failed")
        self.process_hook = fail
        boot.atomic.side_effect = None
        with patch.object(boot, "process_start_ticks", return_value=123):
            with self.assertRaisesRegex(RuntimeError, "original_process_failed"):
                self.bot.process()
        self.assertEqual(boot.atomic.call_args.args[1]["analysis_cursor"], {"state": "PROCESS_FAILED"})
        self.assertEqual(self.exchange.calls, [])

    def fresh_trade(self):
        def order(side, filled, status):
            return NS(ft_trade_id=1, ft_pair=PAIR, ft_is_open=False,
                      ft_order_side=side, filled=filled, status=status)
        return NS(id=1, pair=PAIR, strategy=self.binding["strategy_class"],
            is_open=True, amount="0.009", leverage=1, entry_side="buy", exit_side="sell",
            orders=[order("buy", "0.009", "closed"), order("sell", "0", "canceled")])

    def exit_order(self):
        return dict(pair=PAIR, ordertype="limit", side="sell", amount="0.009",
            rate="2400", leverage=1, reduceOnly=True, initial_order=False)

    def context(self, trade=None, **changes):
        trade = trade or self.trade
        value = dict(kind="EXIT", signal_at="UNKNOWN", trade=trade, trade_id=trade.id,
                     pair=trade.pair, exchange=self.exchange)
        value.update(changes)
        return value

    def test_cancel_closes_same_trade_then_second_create_is_rejected(self):
        def closed(trade):
            self.assertIs(trade, self.trade)
            self.assertIs(self.guard.context.get()["trade"], trade)
            trade.orders[-1].filled = trade.amount
            trade.orders[-1].status = "closed"
            trade.is_open = False
        self.after_cancel = closed
        with self.assertRaisesRegex(self.DependencyException, "exit_trade_binding_or_closed"):
            self.bot.execute_trade_exit(self.trade, 2400, None)
        self.assertEqual(self.exchange.calls, [])
        self.assertEqual(self.callback_calls, 1)
        self.assertIsNone(self.guard.context.get())

    def test_partial_fill_rejects_cached_amount_then_fresh_smaller_exit_passes(self):
        def partial(trade):
            trade.orders[-1].filled = "0.003"
            trade.amount = "0.006"
        self.after_cancel = partial
        with self.assertRaisesRegex(self.DependencyException, "exit_stale_amount_or_remaining"):
            self.bot.execute_trade_exit(self.trade, 2400, None)
        self.assertEqual(self.exchange.calls, [])
        self.assertIsNone(self.guard.context.get())
        self.bot.execute_trade_exit(self.trade, 2400, None)
        self.assertEqual([x["amount"] for x in self.exchange.calls], [0.006])
        self.assertEqual(self.callback_calls, 2)  # A later native callback, no guard retry/clipping.

    def test_zero_fill_terminal_cancel_keeps_reduction_available_under_entry_fault(self):
        self.control.write_text(json.dumps({**self.good, "reconciliation": "FAILED"}))
        self.assertFalse(self.guard.allow()[0])
        self.bot.execute_trade_exit(self.trade, 2400, None)
        self.assertEqual(len(self.exchange.calls), 1)
        self.assertEqual(self.exchange.calls[0]["amount"], 0.009)
        with closing(sqlite3.connect(self.guard.db)) as db:
            self.assertEqual(db.execute("SELECT kind FROM order_bindings").fetchall(), [("EXIT",)])
        self.assertIsNone(self.guard.context.get())

    def test_missing_wrong_kind_exchange_and_trade_context_fail_closed(self):
        for value in (None, self.context(kind="ENTRY"), self.context(exchange=object()),
                      self.context(trade_id=2), self.context(pair="BNB/USDT:USDT")):
            with self.subTest(context=value):
                token = self.guard.context.set(value)
                try:
                    with self.assertRaises(self.DependencyException):
                        self.exchange.create_order(**self.exit_order())
                finally:
                    self.guard.context.reset(token)
        self.assertEqual(self.exchange.calls, [])

    def test_unknown_or_mismatched_orders_and_nonfinite_fields_are_rejected(self):
        cases = [("order", "status", "open"), ("order", "status", "UNKNOWN"),
                 ("order", "ft_is_open", True), ("order", "ft_is_open", 0),
                 ("order", "ft_trade_id", 2), ("order", "ft_pair", "BNB/USDT:USDT"),
                 ("order", "ft_order_side", "unknown"), ("order", "filled", "NaN"),
                 ("order", "filled", "-0.001"), ("trade", "amount", "NaN"),
                 ("trade", "is_open", 1), ("trade", "strategy", "ForeignStrategy"),
                 ("trade", "orders", [])]
        for target, name, value in cases:
            with self.subTest(target=target, field=name, value=value):
                trade = self.fresh_trade()
                native = trade.orders[-1] if target == "order" else trade
                self.after_cancel = lambda _: setattr(native, name, value)
                with self.assertRaises(self.DependencyException):
                    self.bot.execute_trade_exit(trade, 2400, None)
                self.assertIsNone(self.guard.context.get())
        self.assertEqual(self.exchange.calls, [])

    def test_wrong_exit_args_and_tolerance_cannot_expand_order_quantity(self):
        changes = ({"amount": "0.010001"}, {"rate": "NaN"},
                   {"rate": "Infinity"}, {"amount": "0.0009"}, {"leverage": 2},
                   {"initial_order": True}, {"side": "buy"}, {"pair": "BNB/USDT:USDT"})
        token = self.guard.context.set(self.context())
        try:
            for change in changes:
                with self.subTest(change=change), self.assertRaises(self.DependencyException):
                    self.exchange.create_order(**{**self.exit_order(), **change})
            with self.assertRaises(InvalidOperation):
                self.exchange.create_order(**{**self.exit_order(), "amount": "NaN"})
            self.assertEqual(self.exchange.calls, [])
            self.exchange.create_order(**{**self.exit_order(), "amount": "0.009000001"})
        finally:
            self.guard.context.reset(token)
        self.assertEqual([x["amount"] for x in self.exchange.calls], [0.009])

    def test_unknown_original_create_is_single_call_and_clears_context(self):
        self.exchange.unknown = True
        with self.assertRaises(TimeoutError):
            self.bot.execute_trade_exit(self.trade, 2400, None)
        self.assertEqual(len(self.exchange.calls), 1)
        self.assertEqual(self.callback_calls, 1)
        self.assertIsNone(self.guard.context.get())
        # No second callback here: ordinary EXIT has no persistent dedup contract.

    def test_daily_same_request_keeps_unknown_reservation_without_resubmit(self):
        cfg = json.loads((Path(__file__).parent / "fixtures/r40_native_daily.TEST.json").read_bytes())
        cfg["native_run_id"] = self.binding["run_id"]
        binding = {**self.binding, "daily_config_sha256": hashlib.sha256(encoded(cfg).encode()).hexdigest()}
        journal = DailyNativeIntents(self.guard.db, cfg, binding, clock=lambda: NOW)
        # Explicit synthetic prior entry fixture; not a Root/account reconciliation.
        with closing(sqlite3.connect(self.guard.db)) as db, db:
            db.execute("INSERT INTO daily_native_intents VALUES(?,?,?,?,?,?)",
                ("qf-entry", "synthetic-cycle", "ENTRY", "{}", "BOUND", "dry_run_seed"))
        self.trade.is_open = False
        args = dict(request_id="qf-exit", cycle_id="synthetic-cycle", kind="EXIT", pair=PAIR,
            params={"amount": "0.009"}, call_native=lambda: self.bot.execute_trade_exit(self.trade, 2400, None))
        first = journal.dispatch_once(**args)
        self.assertEqual(first["native_callback"], "UNKNOWN_NO_RESUBMIT")
        self.assertEqual(first["state"], "DISPATCHED")
        self.trade.is_open = True
        second = journal.dispatch_once(**args)
        self.assertEqual(second["state"], "DISPATCHED")
        self.assertFalse(second["resubmission"])
        self.assertIsNone(second["original_order_id"])
        self.assertEqual(self.callback_calls, 1)
        self.assertEqual(self.exchange.calls, [])
        self.assertIsNone(journal.context.get())
        self.assertIsNone(self.guard.context.get())

    def test_original_entry_caps_and_aggregate_risk_still_apply(self):
        order = {**self.exit_order(), "side": "buy", "amount": "0.01",
                 "reduceOnly": False, "initial_order": True}
        self.assertTrue(self.guard.validate_order(order, now=NOW)[0])
        for change in ({"amount": "1"}, {"rate": "NaN"}, {"leverage": 2}):
            with self.subTest(change=change):
                self.assertFalse(self.guard.validate_order({**order, **change}, now=NOW)[0])
        self.open_trades = [NS(stake_amount="99", pair=PAIR, amount="0.01", open_rate="2400")]
        with self.assertRaisesRegex(self.DependencyException, "aggregate_position_limit"):
            self.exchange.create_order(**order)
        self.assertEqual(self.exchange.calls, [])

    def test_live_or_keyed_init_and_nondry_exchange_are_rejected(self):
        for config in ({"dry_run": False}, {"dry_run": True, "exchange": {"key": "synthetic"}}):
            with self.subTest(config=config), self.assertRaisesRegex(RuntimeError, "keyless_dryrun_required"):
                self.Bot(config)
        self.exchange._config["dry_run"] = False
        with self.assertRaisesRegex(self.DependencyException, "live_path_forbidden"):
            self.bot.execute_trade_exit(self.trade, 2400, None)
        self.assertEqual(self.exchange.calls, [])


class EntryObservationLogTests(unittest.TestCase):
    def test_observation_only_uses_existing_rotating_runtime_log(self):
        console_bytes = io.StringIO()
        console = logging.StreamHandler(console_bytes)
        with tempfile.TemporaryDirectory() as directory:
            logfile = Path(directory) / "freqtrade.log"
            handler = RotatingFileHandler(logfile, maxBytes=260, backupCount=1, encoding="utf-8")
            self.addCleanup(handler.close)
            with patch.object(boot, "FREQTRADE_LOG", str(logfile)), \
                 patch.object(logging.getLogger(), "handlers", [console, handler]):
                for i in range(20):
                    boot.write_entry_observation({"kind": "CALLBACK", "number": i})
                lines = logfile.read_text().splitlines()
                self.assertEqual(json.loads(lines[-1].split("qf_entry_observation ", 1)[1])["number"], 19)
                self.assertEqual(len(list(Path(directory).glob("freqtrade.log*"))), 2)
                self.assertEqual(console_bytes.getvalue(), "")
                with logfile.open(encoding="utf-8") as readonly, \
                     patch.object(handler, "stream", readonly), patch("sys.stderr", new=io.StringIO()) as stderr:
                    self.assertIsNone(boot.write_entry_observation({"kind": "ANALYSIS"}))
                    self.assertEqual(stderr.getvalue(), "")
                    self.assertEqual(console_bytes.getvalue(), "")

    def test_observed_candle_exposes_commission_suppression(self):
        frame = NS(empty=False, iloc=[dict(date=NOW, enter_long=0, enter_short=0,
                                           qf_commission_quote_status="ValueError")])
        bot = NS(strategy=NS(timeframe="1m"), dataprovider=NS(
            get_analyzed_dataframe=lambda *_: (frame, NOW)))
        row = boot.analysis_cursor(bot, [PAIR])["pairs"][PAIR]
        self.assertEqual(row["commission_signal_suppression"], "ValueError")
        self.assertEqual((row["enter_long"], row["enter_short"]), (0, 0))

    def test_unfilled_forecast_is_captured_without_changing_the_heartbeat_cursor(self):
        column = "&-return_60m"
        row = {"date": NOW, "enter_long": 0, "enter_short": 0, column: -0.0002,
               "qf_frozen_model_version": "frozen_eth_test", "do_predict": 1,
               "qf_commission_quote_status": "commission_quote_expired"}
        frame = NS(empty=False, iloc=[row])
        bot = NS(strategy=NS(timeframe="1m"), dataprovider=NS(
            get_analyzed_dataframe=lambda *_: (frame, NOW)))
        original = boot.analysis_cursor(bot, [PAIR])
        forecasts = {}
        self.assertEqual(boot.analysis_cursor(bot, [PAIR], forecast_capture=(column, forecasts)), original)
        self.assertEqual(forecasts, {PAIR: dict(model_version="frozen_eth_test",
            target=column, prediction=-0.0002, do_predict=1)})
        row[column] = float("nan")
        self.assertEqual(boot.analysis_cursor(bot, [PAIR], forecast_capture=(column, forecasts)), original)
        self.assertIsNone(forecasts[PAIR])

    def test_reason_records_code_without_appending_upstream_details(self):
        self.assertEqual(boot.entry_observation_reason("ordinary_incident_request_rejected:private detail"),
                         "ordinary_incident_request_rejected")
        self.assertEqual(boot.entry_observation_reason("WAIT_ROOT_ACCOUNT_PERMIT"), "WAIT_ROOT_ACCOUNT_PERMIT")
        self.assertEqual(boot.entry_observation_reason("unrecognized detail"), "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
