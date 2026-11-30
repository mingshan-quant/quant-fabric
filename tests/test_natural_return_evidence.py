"""Cold, keyless native process/entry boundaries on a future frozen paper identity."""
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import pandas as pd
from freqtrade.enums import State
from freqtrade.freqtradebot import FreqtradeBot
from freqtrade.persistence import init_db

import test_generated_return_paper as fixture


PAIR = "BTC/USDT:USDT"
AT = datetime(2027, 1, 1, 10, 5, tzinfo=timezone.utc)


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return AT if tz is None else AT.astimezone(tz)


class NaturalReturnEvidence(unittest.TestCase):
    def setUp(self):
        case = fixture.GeneratedReturnPaper()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.case = case

    def setup_book(self):
        result = self.case.prepare(observe_entries=True)
        config, strategy = self.case.load(result)
        self.addCleanup(strategy._book_writer.close)
        init_db(config["db_url"])
        strategy.ft_bot_start()
        self.db = Path(result["config_path"]).parent / "trades.dryrun.sqlite"
        return result, strategy

    def rows(self):
        with closing(sqlite3.connect(self.db)) as db:
            return [(key, json.loads(raw)) for key, raw in db.execute(
                'SELECT key,string_value FROM "KeyValueStore" WHERE key LIKE ? ORDER BY id', ("qfop1:%",))]

    def fixture_dp(self, strategy):
        dates = pd.date_range(end="2027-01-01T09:00:00Z", periods=18, freq="h")
        prices = list(range(100, 118))
        frame = pd.DataFrame(dict(date=dates, open=prices, high=prices, low=prices,
                                  close=prices, volume=1))
        cache = {}
        def set_df(pair, timeframe, analyzed, **kwargs):
            cache[pair] = analyzed
        strategy.dp = SimpleNamespace(ohlcv=lambda *a, **kw: frame.copy(), _set_cached_df=set_df,
                                      _emit_df=lambda *a: None, refresh=lambda *a: None,
                                      _msg_queue=[], get_analyzed_dataframe=lambda pair, tf: (cache[pair], AT))
        return cache

    def test_process_at_zero_slots_and_confirm_at_actual_sdk_boundaries(self):
        result, strategy = self.setup_book()
        cache = self.fixture_dp(strategy)
        bot = object.__new__(FreqtradeBot)
        noop = lambda *a, **kw: None
        # Only exchange/input IO, unrelated services, time, and venue are replaced.
        # process -> IStrategy.analyze -> strategy callbacks and execute_entry are real.
        bot.strategy = strategy
        bot.dataprovider = strategy.dp
        bot.exchange = SimpleNamespace(reload_markets=noop, create_order=Mock(side_effect=StopIteration))
        bot.update_trades_without_assigned_fees = noop
        bot._refresh_active_whitelist = lambda trades: [PAIR]
        bot.pairlists = SimpleNamespace(create_pair_list=lambda pairs: [])
        bot._measure_execution = bot._exit_lock = nullcontext()
        bot.manage_open_orders = bot.exit_positions = bot.check_liquidation_warnings = noop
        bot._schedule = SimpleNamespace(run_pending=noop)
        bot.rpc = SimpleNamespace(process_msg_queue=noop)
        bot.state = State.RUNNING
        bot.get_free_open_trades = lambda: 0
        bot.enter_positions = Mock(side_effect=AssertionError("zero-slot cycle"))
        bot.get_valid_enter_price_and_stake = lambda *args: (100, 100, 1)
        with patch("freqtrade.freqtradebot.datetime", FrozenClock):
            bot.process()
            bot.enter_positions.assert_not_called()
            self.assertEqual([row["stage"] for _, row in self.rows()], ["RAW_CLOSED_BAR"])
            self.assertEqual(self.rows()[0][1]["value"], 1)
            # This sentinel is an offline oracle for passing confirmation only.
            with self.assertRaises(StopIteration):
                bot.execute_entry(PAIR, 100)
            bot.exchange.create_order.assert_called_once()
            cache[PAIR] = cache[PAIR].iloc[:-1].copy()
            self.assertFalse(bot.execute_entry(PAIR, 100))
            bot.exchange.create_order.assert_called_once()
        rows = self.rows()
        self.assertEqual([x["value"] for _, x in rows], [1, True, False])
        self.assertEqual(rows[0][1]["parent_closed_at"], rows[1][1]["parent_closed_at"])
        self.assertIsNone(rows[2][1]["parent_closed_at"])
        self.assertEqual(len(set(k for k, _ in rows)), 3)
        self.assertTrue(all(len(k) <= 50 for k, _ in rows))
        print("PAPER_OFFLINE_SAMPLE=" + json.dumps(dict(scope="future isolated dry-run fixture",
              freeze=result["freeze_sha256"], sdk_process_slots=0,
              rows=[v for _, v in rows], exchange_orders=0,
              incomplete="no per-attempt orders or complete opportunity cost"), sort_keys=True))

    def test_stale_input_dedup_and_busy_book_do_not_change_strategy(self):
        _, strategy = self.setup_book()
        cache = self.fixture_dp(strategy)
        strategy.bot_loop_start(AT)
        strategy.analyze([PAIR])
        frame = cache[PAIR]
        strategy.populate_entry_trend(frame.copy(), {"pair": PAIR})
        self.assertEqual(len(self.rows()), 1)
        strategy.bot_loop_start(AT + timedelta(hours=1))
        strategy.populate_entry_trend(frame.copy(), {"pair": PAIR})
        self.assertEqual(len(self.rows()), 1)
        with closing(sqlite3.connect(self.db)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            with self.assertLogs(level="WARNING") as capture:
                self.assertTrue(strategy.confirm_trade_entry(PAIR, "limit", 1, 100, "GTC", AT, "tag", "long"))
                self.assertFalse(strategy.confirm_trade_entry(PAIR, "limit", 1, 100, "GTC",
                                                              AT + timedelta(hours=1), "tag", "long"))
            self.assertTrue(any("paper_forward_observation_missing" in msg for msg in capture.output))
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(strategy.confirm_trade_entry(PAIR, "limit", 1, 100, "GTC", AT, "tag", "long"))
        self.assertEqual(len(self.rows()), 2)

    def test_same_book_reopen_reuses_keys_and_zero_flag_is_distinct_from_absence(self):
        result, first = self.setup_book()
        self.fixture_dp(first)
        first.bot_loop_start(AT)
        first.analyze([PAIR])
        before = self.rows()
        first._book_writer.close()
        _, resumed = self.case.load(result)
        self.addCleanup(resumed._book_writer.close)
        resumed.ft_bot_start()
        cache = self.fixture_dp(resumed)
        resumed.bot_loop_start(AT + timedelta(minutes=2))
        resumed.analyze([PAIR])
        self.assertEqual(self.rows(), before)
        frame = cache[PAIR].copy()
        frame["date"] += pd.Timedelta(hours=1)
        frame["close"] = list(range(118, 100, -1))
        resumed.bot_loop_start(AT + timedelta(hours=1))
        resumed.populate_entry_trend(resumed.populate_indicators(frame, {"pair": PAIR}), {"pair": PAIR})
        self.assertEqual([x["value"] for _, x in self.rows()], [1, 0])
        self.assertTrue(all(x["stage"] == "RAW_CLOSED_BAR" for _, x in self.rows()))

    def test_non_boolean_opt_in_cannot_create_a_new_paper_identity(self):
        for value in ("false", 1, None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "generated_return_forward_observe_entries_boolean"):
                    self.case.prepare(observe_entries=value)

    def test_opt_in_freezes_new_identity_and_cannot_backfill_started_window(self):
        old = self.case.prepare()
        with self.assertRaisesRegex(ValueError, "preregister_before_start"):
            self.case.prepare(observe_entries=True, now=AT)
        observed = self.case.prepare(observe_entries=True)
        self.assertNotEqual(old["freeze_sha256"], observed["freeze_sha256"])
        self.assertEqual(old, self.case.prepare())
        self.assertNotIn(b"qfop1:", (Path(old["config_path"]).parent / "strategies/strategy.py").read_bytes())
        self.assertIn(b"qfop1:", (Path(observed["config_path"]).parent / "strategies/strategy.py").read_bytes())
