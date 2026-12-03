from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor.account_native_ordinary import _native_target_open_allowed, execute_target_order


PAIR = 'ETH/USDT:USDT'


def order(action, **fields):
    reduce_only = action in ('REDUCE', 'CLOSE')
    return dict({
        'action': action, 'pair': PAIR, 'side': 'sell' if reduce_only else 'buy',
        'order_type': 'limit', 'reduce_only': reduce_only, 'amount': '0.005',
        'rate': '1200', 'leverage': '3', 'trade_id': None if action == 'OPEN' else 7,
        'client_order_id': 'qf-frozen-target-native', 'signal_at': '2026-12-03T15:00:00Z',
    }, **fields)


class LiveTargetNative(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from freqtrade.enums import ExitType, TradingMode
        except ModuleNotFoundError as error:
            if error.name == 'freqtrade':
                raise unittest.SkipTest('official Freqtrade SDK required') from error
            raise
        cls.ExitType, cls.TradingMode = ExitType, TradingMode

    def setUp(self):
        self.bot = SimpleNamespace(
            trading_mode=self.TradingMode.FUTURES,
            execute_entry=Mock(return_value=True),
            execute_trade_exit=Mock(return_value=True),
        )
        self.trade = SimpleNamespace(
            id=7, pair=PAIR, is_open=True, leverage=3.0, amount=0.012,
            entry_side='buy', exit_side='sell', has_open_orders=False,
        )

    def test_target_owned_trade_keeps_protective_and_explicit_native_exits(self):
        from contextvars import ContextVar
        from executor.freqtrade_bootstrap import execute_native_exit

        bot = self.bot
        bot._qf_live_wire = SimpleNamespace(owns_target_trade=Mock(return_value=True))
        bot.strategy = SimpleNamespace(timeframe='1h')
        bot.dataprovider = SimpleNamespace(get_analyzed_dataframe=lambda *a:(None,None))
        bot.exchange = object()
        guard = SimpleNamespace(context=ContextVar('exit_guard',default=None))
        dispatch = Mock(return_value=True)

        def check(reason):
            return execute_native_exit(bot,self.trade,1000,SimpleNamespace(exit_type=reason),guard,None,dispatch)

        self.assertFalse(check(self.ExitType.ROI))
        self.assertFalse(check(self.ExitType.CUSTOM_EXIT))
        dispatch.assert_not_called()
        for reason in (self.ExitType.STOP_LOSS,self.ExitType.LIQUIDATION,self.ExitType.EMERGENCY_EXIT):
            self.assertTrue(check(reason))
        token = guard.context.set({'trade':self.trade,'live_target_order':{'action':'REDUCE'}})
        try:
            self.assertTrue(check(self.ExitType.PARTIAL_EXIT))
        finally:
            guard.context.reset(token)
        bot._qf_live_wire.owns_target_trade.return_value = False
        self.assertTrue(check(self.ExitType.EXIT_SIGNAL))
        self.assertEqual(dispatch.call_count,5)

    def test_open_passes_exact_initial_input_to_native_entry(self):
        plan = order('OPEN', order_type='market', side='sell', enter_tag='signed-target')

        self.assertTrue(execute_target_order(self.bot, plan))

        self.bot.execute_entry.assert_called_once_with(
            PAIR, 2.0, price=1200.0, is_short=True, ordertype='market',
            enter_tag='signed-target', trade=None, mode='initial', leverage_=3.0,
        )
        self.bot.execute_trade_exit.assert_not_called()

    @patch('freqtrade.persistence.PairLocks.is_pair_locked', return_value=False)
    def test_new_target_position_keeps_native_slot_lock_whitelist_and_depth_guards(self, lock_at_signal):
        from freqtrade.enums import SignalDirection
        from executor.daily_probe_ctl import utc

        plan = order('OPEN', side='sell')
        native = self.bot
        native.active_pair_whitelist = [PAIR]
        native.get_free_open_trades = Mock(return_value=1)
        native.strategy = SimpleNamespace(is_pair_locked=Mock(return_value=False))
        native.config = {}
        self.assertTrue(_native_target_open_allowed(native, plan))
        native.strategy.is_pair_locked.assert_called_once_with(PAIR, side=SignalDirection.SHORT)
        lock_at_signal.assert_called_once_with(PAIR, now=utc(plan['signal_at']), side=SignalDirection.SHORT)
        lock_at_signal.return_value = True
        self.assertFalse(_native_target_open_allowed(native, plan))
        lock_at_signal.return_value = False
        native.get_free_open_trades.return_value = 0
        self.assertFalse(_native_target_open_allowed(native, plan))
        native.get_free_open_trades.return_value = 1
        native.strategy.is_pair_locked.return_value = True
        self.assertFalse(_native_target_open_allowed(native, plan))
        native.strategy.is_pair_locked.return_value = False
        native.active_pair_whitelist = []
        self.assertFalse(_native_target_open_allowed(native, plan))
        native.active_pair_whitelist = [PAIR]
        depth = dict(enabled=True, bids_to_ask_delta=1)
        native.config['entry_pricing'] = {'check_depth_of_market': depth}
        native._check_depth_of_market = Mock(return_value=False)
        self.assertFalse(_native_target_open_allowed(native, plan))
        native._check_depth_of_market.assert_called_once_with(PAIR, depth, side=SignalDirection.SHORT)

    def test_add_uses_the_original_trade_and_native_position_adjustment_mode(self):
        self.assertTrue(execute_target_order(self.bot, order('ADD'), self.trade))

        self.bot.execute_entry.assert_called_once_with(
            PAIR, 2.0, price=1200.0, is_short=False, ordertype='limit',
            enter_tag=None, trade=self.trade, mode='pos_adjust', leverage_=3.0,
        )

    def test_reduce_passes_a_partial_quantity_and_preserves_the_frozen_limit(self):
        self.trade.entry_side, self.trade.exit_side = 'sell', 'buy'
        self.assertTrue(execute_target_order(
            self.bot, order('REDUCE', side='buy', position_quantity='-0.012'), self.trade,
        ))

        actual = self.bot.execute_trade_exit.call_args
        self.assertEqual(actual.args[:2], (self.trade, 1200.0))
        self.assertEqual(actual.args[2].exit_type, self.ExitType.PARTIAL_EXIT)
        self.assertEqual(actual.kwargs, dict(ordertype='limit', sub_trade_amt=0.005,
                                            skip_custom_exit_price=True))
        self.bot.execute_entry.assert_not_called()

    def test_full_close_uses_the_exact_original_position_and_native_exit_confirmation(self):
        self.assertTrue(execute_target_order(
            self.bot, order('CLOSE', amount='0.012', order_type='market'), self.trade,
        ))

        actual = self.bot.execute_trade_exit.call_args
        self.assertEqual(actual.args[:2], (self.trade, 1200.0))
        self.assertEqual(actual.args[2].exit_type, self.ExitType.EXIT_SIGNAL)
        self.assertEqual(actual.kwargs, dict(ordertype='market', sub_trade_amt=None,
                                            skip_custom_exit_price=True))

    def test_rejects_changed_position_identity_side_leverage_and_amount(self):
        for plan in (order('ADD', trade_id=13), order('ADD', side='sell'),
                     order('ADD', position_quantity='0.008'),
                     order('ADD', leverage='2'), order('CLOSE', amount='0.011'),
                     order('REDUCE', amount='0.012'), order('OPEN', trade_id=7)):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                execute_target_order(self.bot, plan, self.trade)
        self.bot.execute_entry.assert_not_called()
        self.bot.execute_trade_exit.assert_not_called()

    def test_existing_native_order_defers_and_a_native_failure_does_not_retry(self):
        plan = order('ADD')
        self.trade.has_open_orders = True
        self.assertFalse(execute_target_order(self.bot, plan, self.trade))
        self.bot.execute_entry.assert_not_called()

        self.trade.has_open_orders = False
        self.bot.execute_entry.return_value = False
        self.assertFalse(execute_target_order(self.bot, plan, self.trade))
        self.bot.execute_entry.assert_called_once()

        self.bot.execute_trade_exit.side_effect = TimeoutError('unresolved native create')
        with self.assertRaises(TimeoutError):
            execute_target_order(self.bot, order('REDUCE'), self.trade)
        self.bot.execute_trade_exit.assert_called_once()
