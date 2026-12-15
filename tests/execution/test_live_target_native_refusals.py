"""Each refusal of the native dispatch of a signed live target order, by its own
reason, and the narrow edges it accepts. A fake bot records calls; no engine,
exchange or order.
"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from executor.account_native_ordinary import execute_target_order

PAIR = 'ETH/USDT:USDT'


def order(action, **fields):
    reducing = action in ('REDUCE', 'CLOSE')
    value = dict(action=action, pair=PAIR, side='sell' if reducing else 'buy', order_type='limit',
                 reduce_only=reducing, amount='0.005', rate='1200', leverage='3',
                 trade_id=None if action == 'OPEN' else 7)
    value.update(fields)
    return value


class Fixture(unittest.TestCase):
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
        self.bot = SimpleNamespace(trading_mode=self.TradingMode.FUTURES,
                                   execute_entry=Mock(return_value=True),
                                   execute_trade_exit=Mock(return_value=True))
        self.trade = SimpleNamespace(id=7, pair=PAIR, is_open=True, leverage=3.0, amount=0.012,
                                     entry_side='buy', exit_side='sell', has_open_orders=False)

    def refused(self, reason, plan, trade='same'):
        with self.assertRaises(ValueError) as caught:
            execute_target_order(self.bot, plan, self.trade if trade == 'same' else trade)
        self.assertEqual(str(caught.exception), reason)
        self.bot.execute_entry.assert_not_called()
        self.bot.execute_trade_exit.assert_not_called()

    def accepted(self, plan, trade='same'):
        self.bot.execute_entry.reset_mock()
        self.bot.execute_trade_exit.reset_mock()
        self.assertTrue(execute_target_order(self.bot, plan, self.trade if trade == 'same' else trade))
        self.assertEqual(self.bot.execute_entry.call_count + self.bot.execute_trade_exit.call_count, 1)
        self.bot.execute_entry.reset_mock()
        self.bot.execute_trade_exit.reset_mock()


class Shape(Fixture):
    def test_action_and_market(self):
        for action in ('HOLD', 'open', None):
            with self.subTest(action=action):
                self.refused('live_target_native_action_or_market', dict(order('OPEN'), action=action), None)
        self.bot.trading_mode = self.TradingMode.SPOT
        for action in ('OPEN', 'ADD', 'REDUCE', 'CLOSE'):
            with self.subTest(market='spot', action=action):
                self.refused('live_target_native_action_or_market', order(action))

    def test_side_type_and_reduce_only_follow_the_action(self):
        cases = [order('OPEN', side='BUY'), order('OPEN', side=None), order('OPEN', order_type='stop'),
                 order('OPEN', order_type='MARKET'), order('OPEN', reduce_only=True),
                 order('OPEN', reduce_only=None), order('ADD', reduce_only=0),
                 order('REDUCE', reduce_only=False), order('CLOSE', reduce_only=1)]
        for plan in cases:
            with self.subTest(plan=plan):
                self.refused('live_target_native_order_shape', plan, None if plan['action'] == 'OPEN' else 'same')
        self.accepted(order('OPEN', side='sell', order_type='market'), None)


class Amounts(Fixture):
    def test_positive_quantity_rate_and_leverage_of_at_least_one(self):
        for field, value in (('amount', '0'), ('amount', '-0.005'), ('rate', '0'), ('rate', '-1'),
                             ('leverage', '0.999'), ('leverage', '0')):
            with self.subTest(**{field: value}):
                self.refused('live_target_native_amount_price_or_leverage', order('OPEN', **{field: value}), None)
        self.accepted(order('OPEN', leverage='1'), None)
        self.accepted(order('OPEN', amount='0.001', rate='0.01'), None)

    def test_values_must_survive_the_native_float_exactly(self):
        for field, value in (('amount', '0.10000000000000001'), ('rate', '1200.0000000000000001'),
                             ('leverage', '3.0000000000000001')):
            with self.subTest(**{field: value}):
                self.refused('live_target_native_amount_price_or_leverage', order('OPEN', **{field: value}), None)
        with self.assertRaises(ValueError):
            execute_target_order(self.bot, order('OPEN', amount='NaN'))


class OpenTrade(Fixture):
    def test_open_has_no_trade_identity_or_holding(self):
        for plan, trade in ((order('OPEN'), self.trade), (order('OPEN', trade_id=7), None),
                            (order('OPEN', trade_id=0), None), (order('OPEN', position_quantity='0.001'), None),
                            (order('OPEN', position_quantity='-0.001'), None)):
            with self.subTest(plan=plan):
                self.refused('live_target_native_unexpected_trade', plan, trade)
        self.accepted(order('OPEN', position_quantity='0'), None)
        self.accepted(order('OPEN'), None)


class HeldTrade(Fixture):
    def test_add_reduce_and_close_bind_the_open_original_trade(self):
        def trade(**changes):
            return SimpleNamespace(**dict(vars(self.trade), **changes))
        cases = [(order('ADD'), None), (order('ADD', trade_id='7'), self.trade), (order('ADD', trade_id=True), self.trade),
                 (order('ADD', trade_id=0), trade(id=0)), (order('ADD', trade_id=-7), trade(id=-7)),
                 (order('ADD', trade_id=8), self.trade), (order('REDUCE'), trade(pair='BTC/USDT:USDT')),
                 (order('CLOSE', amount='0.012'), trade(is_open=False)), (order('ADD'), trade(leverage=2.0))]
        for plan, held in cases:
            with self.subTest(plan=plan, trade=held and vars(held)):
                self.refused('live_target_native_trade_changed', plan, held)

    def test_side_must_be_the_trade_entry_or_exit_side(self):
        for plan in (order('ADD', side='sell'), order('REDUCE', side='buy'), order('CLOSE', side='buy', amount='0.012')):
            with self.subTest(plan=plan):
                self.refused('live_target_native_trade_side_changed', plan)
        short = SimpleNamespace(**dict(vars(self.trade), entry_side='sell', exit_side='buy'))
        self.accepted(order('ADD', side='sell'), short)
        self.accepted(order('REDUCE', side='buy'), short)

    def test_selected_position_and_quantities_match_the_holding(self):
        short = SimpleNamespace(**dict(vars(self.trade), entry_side='sell', exit_side='buy'))
        empty = SimpleNamespace(**dict(vars(self.trade), amount=0.0))
        cases = [(order('ADD', position_quantity='-0.012'), self.trade),
                 (order('ADD', position_quantity='0.011'), self.trade),
                 (order('ADD', side='sell', position_quantity='0.012'), short),
                 (order('ADD'), empty), (order('ADD', position_quantity='0'), empty),
                 (order('CLOSE', amount='0.011'), self.trade), (order('CLOSE', amount='0.013'), self.trade),
                 (order('REDUCE', amount='0.012'), self.trade), (order('REDUCE', amount='0.013'), self.trade)]
        for plan, held in cases:
            with self.subTest(plan=plan):
                self.refused('live_target_native_held_quantity_changed', plan, held)
        self.accepted(order('ADD', position_quantity='0.012'))
        self.accepted(order('ADD', side='sell', position_quantity='-0.012'), short)
        self.accepted(order('REDUCE', amount='0.011'))
        self.accepted(order('CLOSE', amount='0.012', position_quantity='0.012'))

    def test_open_native_orders_defer_before_quantity_checks(self):
        busy = SimpleNamespace(**dict(vars(self.trade), has_open_orders=True, amount=0.0))
        self.assertFalse(execute_target_order(self.bot, order('REDUCE', amount='0.5'), busy))
        self.bot.execute_entry.assert_not_called()
        self.bot.execute_trade_exit.assert_not_called()
        changed = SimpleNamespace(**dict(vars(busy), id=8))
        self.refused('live_target_native_trade_changed', order('REDUCE'), changed)


class Dispatch(Fixture):
    def test_entry_stake_is_notional_over_leverage(self):
        execute_target_order(self.bot, order('OPEN', amount='0.01', rate='2000', leverage='4',
                                             order_type='market', side='sell'))
        self.bot.execute_entry.assert_called_once_with(
            PAIR, 5.0, price=2000.0, is_short=True, ordertype='market', enter_tag=None,
            trade=None, mode='initial', leverage_=4.0)

    def test_exit_reports_the_native_result(self):
        self.bot.execute_trade_exit.return_value = False
        self.assertFalse(execute_target_order(self.bot, order('CLOSE', amount='0.012'), self.trade))
        actual = self.bot.execute_trade_exit.call_args
        self.assertEqual(actual.args[2].exit_type, self.ExitType.EXIT_SIGNAL)
        self.assertIsNone(actual.kwargs['sub_trade_amt'])



class LimitRecheck(Fixture):
    """The Worker's recheck of a limit lot and of the protection of a new position."""

    def setUp(self):
        super().setUp()
        from unittest.mock import patch
        self.lot = Mock(side_effect=lambda exchange, pair, delta, **kw: dict(state='READY', amount='0.008'))
        patcher = patch('executor.position_policy.live_net_order_quantity', self.lot)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.rounding = []

        def precision(pair, value, rounding_mode):
            self.rounding.append(rounding_mode)
            return round(value, 2)
        self.bot = SimpleNamespace(exchange=SimpleNamespace(price_to_precision=precision),
                                   strategy=SimpleNamespace(stoploss=-0.1), config={'liquidation_buffer': 0})

    def plan(self, **changes):
        return dict(dict(pair=PAIR, action='OPEN', side='buy', position_quantity='0', target_quantity='0.008',
                         in_flight_quantity='0', rate='1000', leverage='2', amount='0.008'), **changes)

    def protection(self, **changes):
        return dict(dict(stoploss='-0.1', stop_price='900', maintenance_upper='1'), **changes)

    def verify(self, plan, position=None):
        from executor.account_native_ordinary import verify_target_limit
        verify_target_limit(self.bot, plan, position)

    def test_lot_must_be_ready_and_equal(self):
        self.verify(self.plan())
        for lot in (dict(state='BELOW_MINIMUM', amount='0.008'), dict(state='READY', amount='0.007')):
            self.lot.side_effect = lambda *a, lot=lot, **kw: lot
            with self.subTest(lot=lot), self.assertRaisesRegex(ValueError, 'live_target_limit_native_lot_changed'):
                self.verify(self.plan())

    def test_initial_minimum_only_from_an_explicit_true(self):
        for position, expected in ((None, False), ({}, False), ({'live_initial_minimum': 1}, False),
                                   ({'live_initial_minimum': True}, True)):
            self.verify(self.plan(), position)
            with self.subTest(position=position):
                self.assertIs(self.lot.call_args.kwargs['initial_minimum'], expected)
        delta = self.lot.call_args.args[2]
        self.assertEqual(delta['residual_quantity'], '0.008')
        self.assertEqual(self.lot.call_args.kwargs['ordertype'], 'limit')

    def test_new_position_keeps_its_published_stop_and_no_liquidation_buffer(self):
        from freqtrade.exchange.exchange_utils import ROUND_DOWN, ROUND_UP
        self.verify(self.plan(), self.protection())
        self.verify(self.plan(side='sell'), self.protection(stop_price='1100'))
        self.assertEqual(self.rounding, [ROUND_UP, ROUND_DOWN])
        for protection, config in ((self.protection(stoploss='-0.2'), None),
                                   (self.protection(stop_price='901'), None),
                                   (self.protection(stop_price='1100'), None),
                                   (self.protection(), {'liquidation_buffer': 0.05}),
                                   (self.protection(), {})):
            self.bot.config = config if config is not None else {'liquidation_buffer': 0}
            with self.subTest(protection=protection, config=config), \
                    self.assertRaisesRegex(ValueError, 'live_target_native_open_protection_changed'):
                self.verify(self.plan(), protection)
        with self.assertRaisesRegex(ValueError, 'live_target_native_open_protection_changed'):
            self.verify(self.plan(side='sell'), self.protection())

    def test_protection_is_rechecked_only_for_a_new_published_position(self):
        self.bot.config = {}
        wrong = self.protection(stop_price='1')
        self.verify(self.plan(action='ADD'), wrong)
        self.verify(self.plan(), {k: v for k, v in wrong.items() if k != 'maintenance_upper'})
        self.verify(self.plan(), None)
        self.assertEqual(self.rounding, [])


if __name__ == '__main__':
    unittest.main()
