"""Refusals of the native target-order dispatch and the open-protection recheck.

execute_target_order is the last step before Freqtrade's own entry or exit
hook. It refuses an unknown action or a non-futures bot, an order whose side,
type or reduce-only flag does not fit the action, an amount, price or leverage
that is not positive or does not survive the float the SDK takes, a stray trade
on an OPEN, and a trade whose identity, pair, state, leverage, side or held
quantity has changed. verify_target_limit refuses an OPEN whose stoploss, stop
price or liquidation buffer differs from the planned protection. Most of these
had no test. Fake bot and trade; the SDK hooks are mocks and never reach a venue.
"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

PAIR = 'ETH/USDT:USDT'


def order(action, **fields):
    reduce_only = action in ('REDUCE', 'CLOSE')
    return dict({'action': action, 'pair': PAIR, 'side': 'sell' if reduce_only else 'buy',
                 'order_type': 'limit', 'reduce_only': reduce_only, 'amount': '0.005',
                 'rate': '1200', 'leverage': '3', 'trade_id': None if action == 'OPEN' else 7}, **fields)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from freqtrade.enums import TradingMode
        except ModuleNotFoundError as error:
            if error.name == 'freqtrade':
                raise unittest.SkipTest('official Freqtrade SDK required') from error
            raise
        from executor.account_native_ordinary import execute_target_order
        cls.TradingMode, cls.dispatch = TradingMode, staticmethod(execute_target_order)

    def setUp(self):
        self.bot = SimpleNamespace(trading_mode=self.TradingMode.FUTURES,
                                   execute_entry=Mock(return_value=True), execute_trade_exit=Mock(return_value=True))
        self.trade = SimpleNamespace(id=7, pair=PAIR, is_open=True, leverage=3.0, amount=0.012,
                                     entry_side='buy', exit_side='sell', has_open_orders=False)


class Dispatch(Base):

    def refused(self, reason, plan, trade='same'):
        with self.subTest(reason=reason, plan={k: plan[k] for k in plan if k != 'pair'}):
            with self.assertRaisesRegex(ValueError, 'live_target_native_' + reason):
                self.dispatch(self.bot, plan, self.trade if trade == 'same' else trade)

    def tearDown(self):
        self.bot.execute_entry.assert_not_called()
        self.bot.execute_trade_exit.assert_not_called()

    def test_action_and_market(self):
        self.refused('action_or_market', order('HOLD'))
        self.refused('action_or_market', order('open'))
        self.bot.trading_mode = self.TradingMode.SPOT
        self.refused('action_or_market', order('OPEN'), None)

    def test_order_shape_fits_the_action(self):
        for plan in (order('OPEN', side='long'), order('ADD', order_type='stop'),
                     order('ADD', reduce_only=True), order('CLOSE', reduce_only=False),
                     order('REDUCE', reduce_only=None), order('OPEN', reduce_only=0)):
            self.refused('order_shape', plan, None if plan['action'] == 'OPEN' else 'same')

    def test_amount_price_and_leverage(self):
        for fields in (dict(amount='0'), dict(amount='-0.005'), dict(rate='0'), dict(rate='-1'),
                       dict(leverage='0.5'), dict(leverage='0'),
                       dict(amount='0.10000000000000000001'), dict(rate='1200.000000000000000001'),
                       dict(leverage='3.0000000000000000001')):
            self.refused('amount_price_or_leverage', order('OPEN', **fields), None)

    def test_open_takes_no_trade_or_held_position(self):
        for plan, trade in ((order('OPEN'), 'same'), (order('OPEN', trade_id=0), None),
                            (order('OPEN', position_quantity='0.001'), None),
                            (order('OPEN', position_quantity='-0.001'), None)):
            self.refused('unexpected_trade', plan, trade)

    def test_trade_identity_and_state(self):
        self.refused('trade_changed', order('ADD'), None)
        for fields in (dict(trade_id='7'), dict(trade_id=True), dict(trade_id=0), dict(trade_id=-7),
                       dict(trade_id=None)):
            self.refused('trade_changed', order('ADD', **fields))
        for attr, value in (('id', 8), ('pair', 'BTC/USDT:USDT'), ('is_open', False), ('leverage', 2.0)):
            changed = SimpleNamespace(**{**vars(self.trade), attr: value})
            self.refused('trade_changed', order('ADD'), changed)
        zero = SimpleNamespace(**{**vars(self.trade), 'id': 0})
        self.refused('trade_changed', order('ADD', trade_id=0), zero)
        self.trade.id = self.trade.leverage = 1
        self.refused('trade_changed', order('ADD', trade_id=True, leverage='1'))

    def test_side_must_match_the_trade(self):
        self.refused('trade_side_changed', order('REDUCE', side='buy'))
        self.refused('trade_side_changed', order('CLOSE', side='buy', amount='0.012'))
        self.trade.entry_side, self.trade.exit_side = 'sell', 'buy'
        self.refused('trade_side_changed', order('ADD', side='buy'))
        self.refused('trade_side_changed', order('REDUCE', side='sell'))

    def test_held_quantity(self):
        self.refused('held_quantity_changed', order('CLOSE', amount='0.013'))
        self.refused('held_quantity_changed', order('REDUCE', amount='0.013'))
        self.refused('held_quantity_changed', order('ADD', position_quantity='-0.012'))
        empty = SimpleNamespace(**{**vars(self.trade), 'amount': 0})
        self.refused('held_quantity_changed', order('ADD'), empty)
        self.trade.entry_side, self.trade.exit_side = 'sell', 'buy'
        self.refused('held_quantity_changed', order('ADD', side='sell', position_quantity='0.012'))


class Accepted(Base):
    def test_edges_that_must_still_dispatch(self):
        self.assertTrue(self.dispatch(self.bot, order('OPEN', leverage='1', position_quantity='0'), None))
        self.assertEqual(self.bot.execute_entry.call_args.args[1], 6.0)
        self.assertEqual(self.bot.execute_entry.call_args.kwargs['mode'], 'initial')
        self.trade.entry_side, self.trade.exit_side = 'sell', 'buy'
        self.assertTrue(self.dispatch(self.bot, order('ADD', side='sell', position_quantity='-0.012'), self.trade))
        self.assertIs(self.bot.execute_entry.call_args.kwargs['is_short'], True)
        self.assertTrue(self.dispatch(self.bot, order('REDUCE', side='buy', amount='0.011'), self.trade))
        self.assertEqual(self.bot.execute_trade_exit.call_args.kwargs['sub_trade_amt'], 0.011)


class OpenProtection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from freqtrade.exchange.exchange_utils import ROUND_DOWN, ROUND_UP
        except ModuleNotFoundError as error:
            if error.name == 'freqtrade':
                raise unittest.SkipTest('official Freqtrade SDK required') from error
            raise
        from executor.account_native_ordinary import verify_target_limit
        cls.down, cls.up, cls.verify = ROUND_DOWN, ROUND_UP, staticmethod(verify_target_limit)

    def setUp(self):
        self.calls = []

        def precision(pair, price, rounding_mode):
            self.calls.append((pair, rounding_mode))
            return round(price, 2)
        self.bot = SimpleNamespace(exchange=SimpleNamespace(price_to_precision=precision),
                                   strategy=SimpleNamespace(stoploss=-0.1), config={'liquidation_buffer': 0})
        self.lot = patch('executor.position_policy.live_net_order_quantity',
                         return_value={'state': 'READY', 'amount': '0.008'})
        self.lot.start()
        self.addCleanup(self.lot.stop)

    def plan(self, **fields):
        return dict(dict(pair=PAIR, action='OPEN', side='buy', position_quantity='0', target_quantity='0.008',
                         in_flight_quantity='0', rate='1000', leverage='1', amount='0.008'), **fields)

    def protection(self, **fields):
        return dict(dict(maintenance_upper='0.01', stoploss='-0.1', stop_price='900'), **fields)

    def test_planned_protection_must_match_the_loaded_strategy(self):
        self.assertIsNone(self.verify(self.bot, self.plan(), self.protection()))
        self.assertEqual(self.calls, [(PAIR, self.up)])
        self.assertIsNone(self.verify(self.bot, self.plan(side='sell'), self.protection(stop_price='1100')))
        self.assertEqual(self.calls[-1], (PAIR, self.down))
        for plan, protection, config in ((self.plan(), self.protection(stoploss='-0.2'), None),
                                         (self.plan(), self.protection(stop_price='901'), None),
                                         (self.plan(side='sell'), self.protection(stop_price='900'), None),
                                         (self.plan(), self.protection(), {'liquidation_buffer': 0.05}),
                                         (self.plan(), self.protection(), {})):
            with self.subTest(protection=protection, config=config):
                if config is not None:
                    self.bot.config = config
                with self.assertRaisesRegex(ValueError, 'open_protection_changed'):
                    self.verify(self.bot, plan, protection)
                self.bot.config = {'liquidation_buffer': 0}

    def test_only_an_open_with_maintenance_is_rechecked(self):
        wrong = self.protection(stop_price='1')
        self.assertIsNone(self.verify(self.bot, self.plan(action='ADD'), wrong))
        self.assertIsNone(self.verify(self.bot, self.plan(), {'stoploss': '-0.5'}))
        self.assertEqual(self.calls, [])

    def test_lot_must_be_ready_and_equal(self):
        for result in ({'state': 'BELOW_MINIMUM', 'amount': '0.008'}, {'state': 'READY', 'amount': '0.007'}):
            with self.subTest(result=result):
                with patch('executor.position_policy.live_net_order_quantity', return_value=result):
                    with self.assertRaisesRegex(ValueError, 'limit_native_lot_changed'):
                        self.verify(self.bot, self.plan(), self.protection())


if __name__ == '__main__':
    unittest.main()
