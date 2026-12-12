"""Six dynamic-policy cases on Main's verified Linux amd64 FT2026.10 TEST lane.

No ARM component fallback, fake SDK, account client or live credentials. The
base supplies the original clock/network boundary, ORM and public metadata.
Every case uses real FreqtradeBot.__init__ and unchanged engine verification.
653 is a synthetic simulator input, never a production allocation or limit.
"""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN
import hashlib
import inspect
import json
import os
from pathlib import Path
import platform
import sqlite3
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_multicoin_official_ft10 as official
from executor.position_policy import dynamic_policy, liquidation_outside_stop
from executor.daily_probe_ctl import encoded
from tools.build_input_support import build as build_support

ETH, SOL, BNB = official.ETH, official.SOL, official.BNB
DYNAMIC_CASES = (
    "test_dynamic_first_coin_open_second_coin_enters",
    "test_dynamic_amount_leverage_and_liquidation",
    "test_dynamic_insufficient_available_balance",
    "test_dynamic_partial_fill_cancel_retains_exposure",
    "test_dynamic_restart_recovers_original_order_id",
    "test_dynamic_diagnostic_avoids_owned_pairs_and_ordinary_coexists",
)


class DynamicOfficialFT10(official.OfficialMultiCoin):
    # Reuse the fixtures and helpers. The legacy-policy cases run in their own suite.
    test_eth_open_then_sol_and_no_duplicate_stack_or_overspend = None
    test_frozen_limit_plan_survives_point_one_percent_price_rise = None
    test_frozen_market_plan_waits_without_consuming_signal_then_expires = None
    test_frozen_market_waits_below_official_minimum_then_uses_same_plan = None
    test_partial_native_order_keeps_original_writer_after_reopen = None
    test_partial_cancel_recovers_original_id_without_zero_fill_release = None
    test_diagnostic_avoids_ordinary_pair_and_unknown_intent_blocks_new_entry = None
    test_verified_full_init_loads_config_strategy_and_sidecar = None
    test_signed_two_coin_package_prepares_then_loads_same_input = None

    def setUp(self):
        self.assertEqual(platform.system(), "Linux")
        self.assertIn(platform.machine(), ("x86_64", "amd64"))
        self._building_fixture = True
        real_ordinary, real_wallets = official.OrdinaryAccount, official.Wallets

        def dynamic_ordinary(binding, *args, **kwargs):
            # Before the first real account adapter, create a distinct TEST
            # fixture policy. No observed legacy basis or order is rewritten.
            scope = binding["account_gate_scope"]
            scope.update(account_policy=dynamic_policy(), simulation_wallet="653",
                         signal_ttl_seconds=dynamic_policy()["signal_ttl_seconds"])
            for key in ("max_order_notional", "target_order_notional", "leverage"):
                scope.pop(key, None)
            binding.pop("leverage_max", None)
            binding["account_gate_config_sha256"] = official.h(scope)
            with self.consumer.connect() as conn:
                conn.execute("UPDATE runs SET record=? WHERE run_id=?",
                             (json.dumps(binding), binding["run_id"]))
            return real_ordinary(binding, *args, **kwargs)

        def dynamic_wallets(config, exchange):
            config.pop("available_capital", None)
            config.update(dry_run_wallet=653, stake_amount=.0001,
                          max_open_trades=float("inf"), tradable_balance_ratio=1.)
            exchange._config.pop("available_capital", None)
            exchange._config.update(config)
            for tiers in exchange._leverage_tiers.values():
                for tier in tiers:
                    tier["maxLeverage"] = 8
            return real_wallets(config, exchange)

        # Patch only fixture constructors, calling their real implementations.
        with patch.object(official, "OrdinaryAccount", dynamic_ordinary), \
                patch.object(official, "Wallets", dynamic_wallets):
            super().setUp()
        self._restore_hooks()
        self._prepare_dynamic_input()
        self._load_dynamic_bot()
        self._building_fixture = False
        self.poll()

    def poll(self):
        if not getattr(self, "_building_fixture", False):
            return super().poll()

    def _restore_hooks(self):
        for cls, name, original in self.official_hooks:
            setattr(cls, name, original)

    def _public_prices(self, exchange):
        exchange.fetch_l2_order_book = lambda pair, limit: {
            "bids": [[self.rates[pair], 1000.]], "asks": [[self.rates[pair], 1000.]]}
        exchange.get_rate = lambda pair, **kwargs: self.rates[pair]
        exchange.get_funding_fees = lambda **kwargs: 0.

    def _prepare_dynamic_input(self):
        input_root, receipt_root = Path("/input"), Path("/state")
        self.assertTrue(input_root.is_dir() and receipt_root.is_dir(),
                        "Main must supply the existing private TEST /input and /state")
        strategy_dir = input_root / "strategies"
        support = input_root / "qf_daily_support"
        self.config_path = input_root / "config.json"
        self.receipt_path = receipt_root / "loaded_runtime.json"
        for path in (strategy_dir, support, self.config_path, self.receipt_path):
            self.assertFalse(path.exists(), "Refuse to overwrite existing TEST input: " + str(path))
        strategy_dir.mkdir()
        self.addCleanup(official.shutil.rmtree, strategy_dir)
        self.source_path, self.params_path = strategy_dir / "strategy.py", strategy_dir / "strategy.json"
        source = "from freqtrade.strategy import IStrategy\n\n" + inspect.getsource(official.EntryStrategy)
        source = source.replace("timeframe = '1m'", "timeframe = '1m'\n    startup_candle_count = 4")
        self.source_path.write_text(source)
        self.sidecar = dict(strategy_name="EntryStrategy", params=dict(
            roi={"0": .1}, stoploss={"stoploss": -.035}, max_open_trades={"max_open_trades": -1}),
            ft_stratparam_v=1, export_time=official.stamp(self.now))
        self.params_path.write_text(json.dumps(self.sidecar, sort_keys=True))
        self.public_markets = deepcopy(self.exchange.markets)
        self.public_tiers = deepcopy(self.exchange._leverage_tiers)
        raw = dict(self.bot.config)
        raw.pop("runmode")
        raw.pop("available_capital", None)
        # Docker Freqtrade can recursively chown user_data_dir during configuration.
        # Keep the consumer database and control files outside that subtree.
        user_data = self.root / "ft_user_data"
        user_data.mkdir()
        raw.update(user_data_dir=str(user_data), strategy="EntryStrategy", strategy_path=str(strategy_dir),
            dry_run_wallet=653, stake_amount=.0001, tradable_balance_ratio=1., max_open_trades=-1,
            position_adjustment_enable=False, db_url="sqlite:///" + str(self.state / "trades.dryrun.sqlite"),
            pairlists=[{"method": "StaticPairList"}],
            entry_pricing=dict(price_side="other", use_order_book=True, order_book_top=1),
            exit_pricing=dict(price_side="other", use_order_book=True, order_book_top=1),
            unfilledtimeout=dict(entry=1, exit=1, unit="minutes"), initial_state="running",
            bot_name="DYNAMIC_OFFLINE_OFFICIAL_TEST", cancel_open_orders_on_exit=False,
            internals={"process_throttle_secs": 5})
        self.config_path.write_text(json.dumps(raw, sort_keys=True))
        self.addCleanup(self.config_path.unlink, missing_ok=True)
        hashes = build_support(official.ROOT, support, dynamic=True)
        self.addCleanup(official.shutil.rmtree, support)
        self.record.update(config_sha256=hashlib.sha256(self.config_path.read_bytes()).hexdigest(),
            strategy_sha256=hashlib.sha256(self.source_path.read_bytes()).hexdigest(),
            params_sha256=hashlib.sha256(self.params_path.read_bytes()).hexdigest(),
            params_mode="OFFICIAL_SIDECAR", daily_support_sha256=hashes)
        with self.consumer.connect() as conn:
            conn.execute("UPDATE runs SET record=? WHERE run_id=?",
                         (json.dumps(self.record), self.record["run_id"]))
        # Recreate the same adapters with the final TEST binding before any
        # observation or intent, so the source/parameter pins are not stale.
        self.guard = official.boot.EntryGuard(self.record, self.control / "entry_gate.json", self.state)
        self.ordinary = official.OrdinaryAccount(self.record, self.guard, self.lock,
            control_owner=os.getuid(), clock=lambda: self.now)
        self.peer = official.NativeAccountRoot(self.consumer, self.record,
            worker_uid=os.getuid(), clock=lambda: self.now)
        self._observe_before_create()
        official.boot.install_hooks(self.record, self.guard, ordinary=self.ordinary)

    def _observe_before_create(self):
        original = self.ordinary.before_create
        def observed(kwargs):
            self.order_evidence.append(dict(kwargs=dict(kwargs), context=self.guard.context.get()))
            return original(kwargs)
        self.ordinary.before_create = observed

    def _cleanup_bot(self, bot):
        if not getattr(bot, "_dynamic_test_cleaned", False):
            bot.cleanup()
            bot._dynamic_test_cleaned = True

    def _load_dynamic_bot(self):
        config = official.Configuration({"config": [str(self.config_path)]}, official.RunMode.DRY_RUN).get_config()
        self.assertEqual(self.consumer.db.stat().st_uid, self.peer.owner)
        def public_markets(exchange, *args, **kwargs):
            markets = deepcopy(self.public_markets)
            exchange._api.set_markets(markets)
            exchange._api_async.set_markets(markets)
            if exchange._ws_async is not None:
                exchange._ws_async.set_markets(markets)
            exchange._markets = markets
            exchange._api.options["timeDifference"] = 0
            exchange._api.fetch_time = lambda *a, **k: int(self.now.timestamp() * 1000)
        def public_tiers(exchange, *args, **kwargs):
            exchange._leverage_tiers = deepcopy(self.public_tiers)
        with patch.object(official.Binance, "reload_markets", public_markets), \
                patch.object(official.Binance, "fill_leverage_tiers", public_tiers), \
                patch("freqtrade.freqtradebot.RPCManager", return_value=Mock()), \
                patch.object(official.boot, "atomic", official.atomic):
            self.bot = official.FreqtradeBot(config)
        self.exchange, self.bot_init = self.bot.exchange, True
        self.addCleanup(self._cleanup_bot, self.bot)
        self._public_prices(self.exchange)
        self.bot.dataprovider = official.SimpleNamespace(get_analyzed_dataframe=self._causal_frame)
        self.bot.strategy.dp = self.bot.dataprovider
        self.init_receipt = json.loads(self.receipt_path.read_bytes())
        self.addCleanup(self.receipt_path.unlink, missing_ok=True)
        self.assertTrue(self.hooks)
        self.assertEqual(self.bot.config["max_open_trades"], float("inf"))
        self.assertNotIn("available_capital", self.bot.config)
        self.assertEqual(self.bot.config["dry_run_wallet"], 653)
        self.assertEqual(self.bot.config["stake_amount"], .0001)
        self.assertEqual(Decimal(self.init_receipt["capital_usdt"]), Decimal("653"))
        self.assertEqual(self.init_receipt["engine_image"], official.OFFICIAL_AMD64_IMAGES[self.engine_version])
        self.assertTrue(self.init_receipt["dry_run"])
        self.assertFalse(self.init_receipt["exchange_credentials_present"])
        self.assertEqual(self.bot.strategy.custom_stake_amount(), 0.)
        self.save_evidence("loaded_dynamic_runtime.json", self.init_receipt)

    def _causal_frame(self, pair, timeframe):
        import pandas as pd
        # Latest open timestamp is one timeframe before the declared close.
        frame = pd.DataFrame({"date": [self.signal_at - timedelta(minutes=n) for n in (5, 4, 3, 2, 1)],
            "close": [self.rates[pair] * x for x in (.0625, .125, .25, .5, 1.)],
            "enter_long": [0, 0, 0, 0, 1], "enter_short": [0] * 5,
            "exit_long": [0] * 5, "exit_short": [0] * 5})
        return frame, self.now

    def enter(self, pair):
        self.assertTrue(self.hooks, "No ARM component path is allowed")
        return self.bot.execute_entry(pair, .0001, self.rates[pair], enter_tag="DYNAMIC_OFFICIAL_FT10")

    def _open(self, pair):
        self.assertFalse(self.enter(pair))
        self.poll()
        self.assertTrue(self.enter(pair))
        self.poll()

    def report_evidence(self):
        trades = [dict(id=t.id, pair=t.pair, open=t.is_open, amount=str(t.amount),
            stake=str(t.stake_amount), leverage=str(t.leverage), orders=[dict(id=o.order_id,
                status=o.status, amount=str(o.amount), filled=str(o.filled)) for o in t.orders])
            for t in official.Trade.get_open_trades()]
        value = dict(environment="TEST", engine=official.freqtrade.__version__,
            phase="verified-dynamic-hooks", bot_init=self.bot_init, simulation_wallet=653,
            simulation_wallet_source="FIXED_SYNTHETIC_TEST_INPUT_ONLY", market_data="MOCK_PUBLIC_CAUSAL_CLOSED_ROWS",
            policy=self.record["account_gate_scope"]["account_policy"],
            available=self.bot.wallets.get_available_stake_amount(), trades=trades,
            initialization_receipt=self.init_receipt, before_create=self.order_evidence,
            full_process_restart=False)
        self.save_evidence("dynamic_case.json", value)
        print(json.dumps(value, sort_keys=True, default=str), flush=True)

    def test_dynamic_first_coin_open_second_coin_enters(self):
        self._open(ETH)
        first = {o.order_id for t in official.Trade.get_open_trades() for o in t.orders}
        self.assertFalse(self.enter(ETH))
        self._open(SOL)
        trades = official.Trade.get_open_trades()
        self.assertEqual({t.pair for t in trades}, {ETH, SOL})
        self.assertTrue(all(t.is_open and t.nr_of_successful_entries == 1 for t in trades))
        ids = {o.order_id for t in trades for o in t.orders}
        self.assertEqual(len(ids), 2)
        self.assertTrue(first <= ids)
        self.assertGreater(self.bot.wallets.get_available_stake_amount(), 0)

    def test_dynamic_amount_leverage_and_liquidation(self):
        self._open(ETH)
        with sqlite3.connect(self.guard.db) as conn:
            body = json.loads(conn.execute("SELECT body FROM account_native_requests WHERE order_id IS NOT NULL").fetchone()[0])
        p = body["position_plan"]
        trade = official.Trade.get_open_trades()[0]
        self.assertGreater(Decimal(p["notional"]), Decimal("50"))
        self.assertGreater(Decimal(p["leverage"]), Decimal(1))
        self.assertEqual(Decimal(str(trade.leverage)), Decimal(p["leverage"]))
        self.assertEqual(Decimal(p["margin"]), Decimal(p["notional"]) / Decimal(p["leverage"]))
        self.assertTrue(liquidation_outside_stop(price=p["price"], stop=p["stop_price"],
            liquidation=p["liquidation_price"], side=p["side"]))
        spent = Decimal(p["margin"]) + Decimal(p["notional"]) * Decimal(p["fee_rate"])
        self.assertLessEqual(spent, Decimal(p["available_before"]) - Decimal(p["unreflected_reservations"]))
        self.save_evidence("dynamic_allocation.json", dict(position_plan=p, original_body=body))

    def test_dynamic_insufficient_available_balance(self):
        self._open(ETH)
        before = {o.order_id for t in official.Trade.get_open_trades() for o in t.orders}
        # A legitimate public minimum whose margin cannot fit the remaining wallet.
        minimum = 10000
        market = self.exchange.markets[SOL]
        market["limits"]["cost"]["min"] = minimum
        next(f for f in market["info"]["filters"] if f["filterType"] == "MIN_NOTIONAL")["notional"] = str(minimum)
        self.exchange._api.set_markets(self.exchange.markets)
        self.assertLess(self.bot.wallets.get_available_stake_amount() * 8, minimum)
        self.assertFalse(self.enter(SOL))
        self.poll()
        self.assertFalse(self.enter(SOL))
        self.assertEqual({o.order_id for t in official.Trade.get_open_trades() for o in t.orders}, before)
        self.assertEqual({t.pair for t in official.Trade.get_open_trades()}, {ETH})

    def test_dynamic_partial_fill_cancel_retains_exposure(self):
        self.bot.strategy.order_types = {**self.bot.strategy.order_types, "entry": "limit"}
        self.exchange.fetch_l2_order_book = lambda pair, limit: {
            "bids": [[self.rates[pair] * .99, 1000.]], "asks": [[self.rates[pair] * 1.05, 1000.]]}
        self._open(ETH)
        trade = official.Trade.get_open_trades()[0]
        oid = trade.orders[0].order_id
        order = self.exchange.fetch_dry_run_order(oid)
        self.assertEqual(order["status"], "open")
        partial = (Decimal(str(order["amount"])) / 2).quantize(Decimal(".001"), rounding=ROUND_DOWN)
        self.assertGreater(partial, 0)
        order.update(filled=float(partial), remaining=order["amount"] - float(partial), cost=float(partial) * order["price"])
        self.exchange.add_dry_order_fee(ETH, order, "maker")
        self.bot.update_trade_state(trade, oid, action_order=dict(order), send_msg=False)
        self.poll()
        canceled = dict(self.exchange.cancel_order(oid, ETH))
        self.exchange._dry_run_open_orders.clear()
        recovered = dict(self.exchange.fetch_dry_run_order(oid))
        self.assertEqual(recovered["id"], oid)
        self.assertEqual(Decimal(str(recovered["filled"])), partial)
        self.peer = official.NativeAccountRoot(self.consumer, self.record, worker_uid=os.getuid(), clock=lambda: self.now)
        self.poll()
        self.assertFalse(self.enter(ETH))
        self.assertEqual({o.order_id for t in official.Trade.get_open_trades() for o in t.orders}, {oid})
        with self.consumer.connect() as conn:
            states = conn.execute("SELECT state,order_id FROM account_gate_intents").fetchall()
        self.assertTrue(states)
        self.assertTrue(all(state != "SETTLED" and original == oid for state, original in states))
        self.save_evidence("dynamic_partial_cancel.json", dict(partial_fill="SYNTHETIC_EVENT_IN_REAL_DRY_CACHE",
            original_id=oid, canceled=canceled, recovered=recovered, root_states=states))

    def test_dynamic_restart_recovers_original_order_id(self):
        self._open(ETH)
        oid = official.Trade.get_open_trades()[0].orders[0].order_id
        with sqlite3.connect(self.guard.db) as conn:
            before = conn.execute("SELECT client_id,body,phase,order_id FROM account_native_requests").fetchall()
        self._cleanup_bot(self.bot)
        self._restore_hooks()
        self.receipt_path.unlink()
        self.guard = official.boot.EntryGuard(self.record, self.control / "entry_gate.json", self.state)
        self.ordinary = official.OrdinaryAccount(self.record, self.guard, self.lock,
            control_owner=os.getuid(), clock=lambda: self.now)
        self.peer = official.NativeAccountRoot(self.consumer, self.record, worker_uid=os.getuid(), clock=lambda: self.now)
        self._observe_before_create()
        official.boot.install_hooks(self.record, self.guard, ordinary=self.ordinary)
        self._load_dynamic_bot()
        recovered = self.exchange.fetch_dry_run_order(oid)
        self.assertEqual(recovered["id"], oid)
        self.poll()
        self.assertFalse(self.enter(ETH))
        self.assertEqual({o.order_id for t in official.Trade.get_open_trades() for o in t.orders}, {oid})
        with sqlite3.connect(self.guard.db) as conn:
            self.assertEqual(conn.execute("SELECT client_id,body,phase,order_id FROM account_native_requests").fetchall(), before)
        self.save_evidence("dynamic_restart.json", dict(original_id=oid, recovered=recovered,
            real_bot_init=True, same_SQLite=True, full_process_restart=False, requests=before))

    def test_dynamic_diagnostic_avoids_owned_pairs_and_ordinary_coexists(self):
        from executor.daily_native_bridge import DailyNativeRuntime
        from executor.daily_native_ctl import publish
        from freqtrade.enums import ExitCheckTuple, ExitType

        self._open(ETH)
        eth = official.Trade.get_open_trades()[0]
        eth_id, eth_orders = eth.id, {o.order_id for o in eth.orders}
        # Future slot and matching issued_at go through the actual command
        # validator. No direct controller state, cycle, HOLD or permit writes.
        slot = self.now.replace(second=0, microsecond=0) + timedelta(minutes=1)
        self.now = self.signal_at = slot
        day = (slot + timedelta(hours=9)).date().isoformat()
        config = json.loads((official.ROOT / "tests/fixtures/r40_native_daily.TEST.json").read_bytes())
        config.update(account_id=self.record["account_gate_scope"]["account_id"], native_run_id=self.record["run_id"],
            capital_usdt="ACCOUNT", leverage="DYNAMIC", account_policy=dynamic_policy(),
            slot_jst=(slot + timedelta(hours=9)).strftime("%H:%M"))
        config["window"].update(first_date_jst=day, last_date_jst=day, slot_jst=config["slot_jst"],
            slot_utc=slot.strftime("%H:%M"), valid_from=official.stamp(slot), valid_until=official.stamp(slot + timedelta(days=1)))
        self.record.update(daily_execution_role="OWNER_DAILY_DIAGNOSTIC",
            daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
        with self.consumer.connect() as conn:
            conn.execute("UPDATE runs SET record=? WHERE run_id=?", (json.dumps(self.record), self.record["run_id"]))
        self.state.chmod(0o700)
        command_path = self.control / "daily_enable.json"
        daily = DailyNativeRuntime(config, self.record, self.guard, self.lock,
            command_path=command_path, clock=lambda: self.now, control_owner=os.getuid())
        daily.attach_bot(self.bot, collect=official.collect_native, quotes=self.quotes,
            trade_get=lambda tid: official.Trade.session.get(official.Trade, tid), commit=official.Trade.commit,
            exit_check=lambda: ExitCheckTuple(exit_type=ExitType.FORCE_EXIT, exit_reason="DYNAMIC_OFFICIAL_DIAGNOSTIC"))
        self._restore_hooks()
        from executor.daily_native_bridge import install_before_original_hooks, install_after_original_hooks
        from freqtrade.exceptions import DependencyException
        install_before_original_hooks(daily, official.Exchange, official.FreqtradeBot)
        official.boot.install_hooks(self.record, self.guard, daily=daily, ordinary=self.ordinary)
        install_after_original_hooks(daily, official.FreqtradeBot, blocked_error=DependencyException)
        enabled = publish(config, command_path, enabled=True, owner_confirm=True, now=slot - timedelta(seconds=1))
        self.assertFalse(enabled["order_sent"])
        self.assertEqual(enabled["next_slot"], official.stamp(slot))
        self.poll()

        planned = daily.step()
        self.assertEqual(planned["status"], "PLANNED", planned)
        self.assertEqual(planned.get("reason"), "WAIT_ROOT_ACCOUNT_PERMIT", planned)
        self.assertEqual(planned["pair"], SOL)  # Signed order, ETH owned; never bypass by picking BNB.
        entry_id = planned["entry_id"]

        def original_request():
            with sqlite3.connect(self.guard.db) as conn:
                row = conn.execute("SELECT body,phase,order_id FROM account_native_requests WHERE client_id=?",
                                   (entry_id,)).fetchone()
            self.assertIsNotNone(row)
            return row

        requested_raw, requested_phase, requested_order = original_request()
        requested = json.loads(requested_raw)
        self.assertEqual((requested_phase, requested_order), ("REQUESTED", None))
        self.assertEqual({t.pair for t in official.Trade.get_open_trades()}, {ETH})
        self.poll()  # Real Root observes the request, reserves and authorizes it.
        self.poll()  # Publish own unreflected reservation before the worker retry.
        permit = json.loads((self.control / "account_permit.json").read_bytes())
        self.assertEqual(permit["state"], "AUTHORIZED", permit)
        self.assertEqual(permit["intent_id"], requested["intent_id"])
        account = json.loads((self.control / "entry_gate.json").read_bytes())["account_gate"]
        self.assertGreater(Decimal(account["unreflected_reservations"]), 0)
        self.assertEqual(original_request()[0], requested_raw)

        dispatched = daily.step()
        self.assertEqual(dispatched["status"], "ENTRY_INTENT", dispatched)
        self.assertNotIn("native_request_result", dispatched)
        self.assertEqual(dispatched["entry_id"], entry_id)
        self.assertEqual(original_request()[0], requested_raw)
        self.assertEqual(Decimal(dispatched["request"]["amount"]), Decimal(requested["order_plan"]["amount"]))
        self.poll()
        held = daily.step()  # Attach original ORM order; no synthetic HOLD row.
        self.assertEqual(held["status"], "ENTRY_INTENT", held)
        entry_native = daily.journal.lookup(entry_id)
        self.assertEqual(entry_native["state"], "BOUND", entry_native)
        entry_oid = entry_native["original_order_id"]
        diagnostic = next(t for t in official.Trade.get_open_trades() if t.enter_tag == entry_id)
        diagnostic_id = diagnostic.id
        self.assertEqual(diagnostic.pair, SOL)
        self.assertTrue(diagnostic.is_open)
        self.assertGreater(Decimal(str(diagnostic.amount)), 0)
        self.assertIn(entry_oid, {o.order_id for o in diagnostic.orders})
        due = official.datetime.fromisoformat(held["exit_due"].replace("Z", "+00:00"))
        self.assertLess(self.now, due)
        self.assertFalse(held.get("exit_dispatched", False))
        reservations_held = daily.controller.status()["reservations"]
        self.assertEqual(len(reservations_held), 1)
        self.assertEqual(reservations_held[0][0], held["cycle"])

        # A real diagnostic position remains open while the ordinary strategy
        # takes another free signed coin via the same boot/daily hooks.
        self.assertFalse(self.enter(SOL))
        self.assertTrue(daily.ordinary_entry_allowed())
        self._open(BNB)
        held_again = daily.step()
        self.assertEqual(held_again["entry_id"], entry_id)
        self.assertEqual(held_again["status"], "ENTRY_INTENT", held_again)
        self.assertEqual({t.pair for t in official.Trade.get_open_trades()}, {ETH, SOL, BNB})
        self.assertEqual(daily.journal.lookup(entry_id)["original_order_id"], entry_oid)
        self.assertEqual(original_request()[0], requested_raw)
        self.assertEqual(daily.controller.status()["reservations"], reservations_held)

        self.now = due + timedelta(seconds=1)
        self.signal_at = self.now  # Fresh closed public history; no new daily cycle.
        self.poll()
        exited = daily.step()
        self.assertEqual(exited["status"], "EXIT_INTENT", exited)
        self.assertNotIn("native_request_result", exited)
        self.poll()
        complete = daily.step()
        self.assertEqual(complete["status"], "COMPLETE", complete)
        self.assertEqual(complete["entry_id"], entry_id)
        self.assertEqual(complete["entry_order_id"], entry_oid)
        exit_native = daily.journal.lookup(complete["exit_id"])
        self.assertEqual(exit_native["state"], "BOUND", exit_native)
        self.assertEqual(complete["exit_order_id"], exit_native["original_order_id"])
        self.assertNotEqual(complete["exit_order_id"], entry_oid)
        self.assertFalse(official.Trade.session.get(official.Trade, diagnostic_id).is_open)
        self.assertEqual(daily.controller.status()["reservations"], [])
        self.assertEqual(len(daily.controller.status()["cycles"]), 1)
        self.poll()  # Actual Root reconciles the closed original SOL trade/order.
        with self.consumer.connect() as conn:
            root_row = conn.execute("SELECT state,order_id,receipt FROM account_gate_intents WHERE intent_id=?",
                                    (requested["intent_id"],)).fetchone()
        self.assertIsNotNone(root_row)
        self.assertEqual(root_row[:2], ("SETTLED", entry_oid))
        self.assertEqual({t.pair for t in official.Trade.get_open_trades()}, {ETH, BNB})
        eth_after = official.Trade.session.get(official.Trade, eth_id)
        self.assertTrue(eth_after.is_open)
        self.assertEqual({o.order_id for o in eth_after.orders}, eth_orders)
        self.save_evidence("dynamic_diagnostic_lifecycle.json", dict(
            config=config, command=enabled, planned=planned, original_request=requested,
            root_permit=permit, unreflected_before_retry=account["unreflected_reservations"],
            dispatched=dispatched, holding=held, holding_with_ordinary=held_again,
            held_source="REAL_BOUND_ENTRY_AND_OPEN_ORM_BEFORE_EXIT_DUE", exited=exited,
            complete=complete, root_terminal=dict(state=root_row[0], order_id=root_row[1], receipt=json.loads(root_row[2])),
            diagnostic_entry_order=entry_oid, diagnostic_exit_order=complete["exit_order_id"],
            ordinary_pairs_still_open=[ETH, BNB], diagnostic_HOLD_executed=True, full_process_restart=False))


def load_tests(loader, tests, pattern):
    names = loader.getTestCaseNames(DynamicOfficialFT10)
    if names != sorted(DYNAMIC_CASES):
        raise RuntimeError("Exactly six dynamic cases required, never inherited legacy tests: " + repr(names))
    return unittest.TestSuite(DynamicOfficialFT10(name) for name in DYNAMIC_CASES)


if __name__ == "__main__":
    unittest.main()
