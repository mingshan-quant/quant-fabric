"""Actual installed Freqtrade methods with synthetic orders; no bot is started."""
import copy
from datetime import UTC, datetime, timedelta
import importlib.util
import inspect
import json
from pathlib import Path
import socket
import sys
import textwrap
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from freqtrade.exceptions import InvalidOrderException, OperationalException, RetryableOrderError, TemporaryError
from freqtrade.freqtradebot import FreqtradeBot
from freqtrade.exchange import Exchange
from freqtrade.persistence import Order, Trade, init_db
from startup_reconciliation_candidate import startup_update_open_orders, validate_order_observation
try:
    from native_candidate import FreqtradeBot as CandidateFreqtradeBot
    from native_candidate import validate_order_observation
    startup_update_open_orders = CandidateFreqtradeBot.startup_update_open_orders
except ImportError:
    CandidateFreqtradeBot = None


def order():
    return SimpleNamespace(order_id='fixture-001', ft_pair='BTC/USDT:USDT',
                           ft_order_side='buy', trade=object(), amount=0.001,
                           filled=0.0004, order_date_utc=datetime.now(UTC)-timedelta(minutes=1))


def observation(**updates):
    value = {'id':'fixture-001','symbol':'BTC/USDT:USDT','side':'buy','type':'limit',
             'amount':0.001,'filled':0.0004,'remaining':0.0006,'status':'open'}
    value.update(updates)
    return value


class NativeReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.item = order()
        self.bot = SimpleNamespace(
            config={'dry_run':False, 'exchange':{}},
            exchange=SimpleNamespace(fetch_order_or_stoploss_order=Mock(return_value=observation())),
            update_trade_state=Mock(), handle_cancel_order=Mock(),
        )
        self.item.to_ccxt_object = Mock(return_value=observation())
        self.orders = patch.object(Order, 'get_open_orders', return_value=[self.item])
        self.orders.start()
        self.addCleanup(self.orders.stop)
        guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden'))
        guard.start()
        self.addCleanup(guard.stop)

    def test_baseline_reproduces_false_cancel_for_one_minute_old_order(self):
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect = InvalidOrderException('fixture')
        FreqtradeBot.startup_update_open_orders(self.bot)
        self.assertEqual(self.bot.handle_cancel_order.call_count, 1)
        self.assertEqual(self.bot.handle_cancel_order.call_args.args[0]['status'], 'canceled')

    def test_candidate_unknown_age_does_not_infer_cancel(self):
        for days in [0, 1, 5, 91, 365]:
            with self.subTest(days=days):
                self.item.order_date_utc = datetime.now(UTC)-timedelta(days=days)
                self.bot.exchange.fetch_order_or_stoploss_order.side_effect = InvalidOrderException('fixture')
                with self.assertRaisesRegex(OperationalException, 'UNRESOLVED'):
                    startup_update_open_orders(self.bot)
                self.bot.handle_cancel_order.assert_not_called()
                self.bot.update_trade_state.assert_not_called()

    def test_retryable_not_found_not_cancelled(self):
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect = RetryableOrderError('fixture')
        with self.assertRaises(OperationalException):
            startup_update_open_orders(self.bot)
        self.bot.handle_cancel_order.assert_not_called()

    def test_timeout_not_swallowed(self):
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect = TemporaryError('secret-sentinel')
        with self.assertRaises(OperationalException) as c:
            startup_update_open_orders(self.bot)
        self.assertNotIn('secret-sentinel', str(c.exception))
        self.assertTrue(c.exception.__suppress_context__)
        self.assertTrue(self.bot._startup_reconciliation_pending)

    def test_confirmed_cancel_preserves_partial_fill(self):
        self.bot.exchange.fetch_order_or_stoploss_order.return_value = observation(status='canceled')
        startup_update_open_orders(self.bot)
        self.assertEqual(self.bot.update_trade_state.call_args.args[2]['filled'], .0004)
        self.bot.handle_cancel_order.assert_not_called()

    def test_confirmed_fill_uses_existing_update(self):
        self.bot.exchange.fetch_order_or_stoploss_order.return_value = observation(status='closed', filled=.001, remaining=0)
        startup_update_open_orders(self.bot)
        self.bot.update_trade_state.assert_called_once()
        self.assertFalse(self.bot._startup_reconciliation_pending)

    def test_successful_restart_then_duplicate_no_open_order(self):
        self.bot.exchange.fetch_order_or_stoploss_order.return_value = observation(status='closed', filled=.001, remaining=0)
        startup_update_open_orders(self.bot)
        with patch.object(Order, 'get_open_orders', return_value=[]):
            startup_update_open_orders(self.bot)
        self.bot.update_trade_state.assert_called_once()

    def test_failed_restart_then_recovered_query_only(self):
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect = [TemporaryError('fixture'), observation()]
        with self.assertRaises(OperationalException):startup_update_open_orders(self.bot)
        startup_update_open_orders(self.bot)
        self.assertEqual(self.bot.exchange.fetch_order_or_stoploss_order.call_count, 2)
        self.bot.update_trade_state.assert_called_once()
        self.bot.handle_cancel_order.assert_not_called()

    def test_orphan_stops_before_query(self):
        self.item.trade = None
        with self.assertRaisesRegex(OperationalException, 'ORPHAN'):startup_update_open_orders(self.bot)
        self.bot.exchange.fetch_order_or_stoploss_order.assert_not_called()

    def test_dry_run_unchanged(self):
        self.bot.config['dry_run'] = True
        startup_update_open_orders(self.bot)
        self.bot.exchange.fetch_order_or_stoploss_order.assert_not_called()

    def test_unsafe_skip_refused(self):
        self.bot.config['exchange']['skip_open_order_update'] = True
        with self.assertRaisesRegex(OperationalException, 'DISABLED'):startup_update_open_orders(self.bot)

    def test_response_identity_and_quantity_family(self):
        mutations = [{'id':'other'},{'symbol':'ETH/USDT:USDT'},{'side':'sell'},
                     {'status':'unknown'},{'amount':.002},{'filled':.0003},
                     {'filled':float('nan')},{'remaining':-1},{'remaining':0},
                     {'status':'closed'},{'status':'rejected'}]
        for update in mutations:
            with self.subTest(update=update):
                self.bot.exchange.fetch_order_or_stoploss_order.return_value = observation(**update)
                with self.assertRaises(OperationalException):startup_update_open_orders(self.bot)
                self.bot.update_trade_state.assert_not_called()

    def test_stop_order_side_not_confused_with_buy_sell(self):
        self.item.ft_order_side = 'stoploss'
        startup_update_open_orders(self.bot)
        self.bot.update_trade_state.assert_called_once()
        self.assertTrue(self.bot.update_trade_state.call_args.kwargs['stoploss_order'])

    def test_boundary_decimal_representation(self):
        validate_order_observation(self.item, observation(remaining=.0005999999999999999))

    def test_cleanup_after_failed_reconciliation_does_not_cancel(self):
        self.bot.exchange.fetch_order_or_stoploss_order.side_effect = TemporaryError('fixture')
        with self.assertRaises(OperationalException):startup_update_open_orders(self.bot)
        self.bot.config['cancel_open_orders_on_exit'] = True
        self.bot.cancel_all_open_orders = Mock()
        self.bot.check_for_open_trades = Mock()
        self.bot.exchange.close = Mock()
        source = textwrap.dedent(inspect.getsource(FreqtradeBot.cleanup))
        old = 'if self.config.get("cancel_open_orders_on_exit"):'
        self.assertEqual(source.count(old), 1)
        candidate = source.replace(old, 'if self.config.get("cancel_open_orders_on_exit") and not getattr(self, "_startup_reconciliation_pending", False):')
        scope = dict(FreqtradeBot.cleanup.__globals__)
        exec(compile(candidate, '<candidate-cleanup>', 'exec'), scope)
        with patch.object(Trade, 'commit'):
            (CandidateFreqtradeBot.cleanup if CandidateFreqtradeBot else scope['cleanup'])(self.bot)
        self.bot.cancel_all_open_orders.assert_not_called()
        self.bot.exchange.close.assert_called_once()

    def test_normal_cleanup_cancellation_setting_preserved(self):
        startup_update_open_orders(self.bot)
        self.bot.config['cancel_open_orders_on_exit'] = True
        self.bot.cancel_all_open_orders = Mock()
        self.bot.check_for_open_trades = Mock()
        self.bot.exchange.close = Mock()
        source = textwrap.dedent(inspect.getsource(FreqtradeBot.cleanup))
        source = source.replace('if self.config.get("cancel_open_orders_on_exit"):', 'if self.config.get("cancel_open_orders_on_exit") and not getattr(self, "_startup_reconciliation_pending", False):')
        scope = dict(FreqtradeBot.cleanup.__globals__)
        exec(compile(source, '<candidate-cleanup>', 'exec'), scope)
        with patch.object(Trade, 'commit'):
            (CandidateFreqtradeBot.cleanup if CandidateFreqtradeBot else scope['cleanup'])(self.bot)
        self.bot.cancel_all_open_orders.assert_called_once()


class NativePersistenceTests(unittest.TestCase):
    def setUp(self):
        init_db('sqlite://')
        self.addCleanup(Order.session.remove)
        value = observation(price=100, average=100, cost=.04, timestamp=1700000000000)
        self.item = Order.parse_from_ccxt_object(value, value['symbol'], value['side'])
        trade = Trade(pair=value['symbol'], exchange='binance', stake_amount=.1,
                      amount=.001, open_rate=100, fee_open=.0005, fee_close=.0005,
                      open_date=datetime.now(UTC), is_open=True)
        trade.orders.append(self.item)
        Order.session.add(trade)
        Order.session.commit()

    def test_actual_native_reload_from_persistence_after_cache_loss(self):
        Order.session.remove()
        engine = SimpleNamespace(_dry_run_open_orders={}, _ft_has={'stop_price_prop':'stopPrice'},
                                 check_dry_limit_order_filled=lambda x:x)
        restored = Exchange.fetch_dry_run_order(engine, 'fixture-001')
        self.assertEqual(restored['id'], 'fixture-001')
        self.assertEqual(restored['filled'], .0004)
        self.assertEqual(restored['status'], 'open')
        self.assertIn('fixture-001', engine._dry_run_open_orders)

    def test_actual_native_partial_cancel_duplicate_persistence(self):
        value = observation(status='canceled', price=100, average=100, cost=.04)
        self.item.update_from_ccxt_object(value)
        Order.session.commit()
        Order.session.remove()
        restored = Order.order_by_id('fixture-001')
        restored.update_from_ccxt_object(value)
        Order.session.commit()
        self.assertFalse(restored.ft_is_open)
        self.assertEqual(restored.filled, .0004)
        self.assertEqual(Order.session.query(Order).count(), 1)

    def test_actual_native_identity_mismatch_fails(self):
        from freqtrade.exceptions import DependencyException
        with self.assertRaises(DependencyException):
            self.item.update_from_ccxt_object(observation(id='different'))
        self.assertEqual(self.item.order_id, 'fixture-001')


if __name__ == '__main__':
    unittest.main()
