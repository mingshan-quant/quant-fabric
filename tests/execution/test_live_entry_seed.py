"""An ordinary live entry's frozen seed builds the engine's Trade exactly as recovery does.

seed_for freezes the Trade constructor fields before the one vendor create;
recovery later rebuilds the Trade from them (live_orders_v1 adopt path). The
recovery tests start from hand-written seeds, and the ordinary-entry branch of
seed_for never ran in a test, so a field the installed engine no longer accepts
would only show up while recovering a real order.
"""
from datetime import datetime, timezone
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest

from executor.live_orders_v1 import WireError, seed_for

PAIR = 'ETH/USDT:USDT'


def bot():
    exchange = SimpleNamespace(
        id='binance', precisionMode=4, precision_mode_price=4,
        get_fee=lambda symbol: 0.0005, get_precision_amount=lambda pair: 0.001,
        get_precision_price=lambda pair: 0.01, get_contract_size=lambda pair: 1.0)
    return SimpleNamespace(exchange=exchange, config={'timeframe': '1h'},
                           strategy=SimpleNamespace(get_strategy_name=lambda: 'QFFixture'))


def entry(side='buy', **signal):
    kw = dict(pair=PAIR, side=side, rate='2500.25', amount=0.12, leverage=2.0)
    signal = dict(dict(client_id='qf-e-fixture', signal_at='2027-01-01T05:00:00Z', enter_tag='t1'), **signal)
    return seed_for(bot(), kw, signal)


class OrdinaryEntrySeed(unittest.TestCase):
    def test_seed_is_json_and_binds_the_signal(self):
        client, seed = entry()
        self.assertEqual(client, 'qf-e-fixture')
        self.assertEqual(json.loads(json.dumps(seed)), seed)  # frozen as JSON in live_wire_v1
        self.assertEqual((seed['kind'], seed['pair'], seed['rate'], seed['signal_at']),
                         ('ENTRY', PAIR, '2500.25', '2027-01-01T05:00:00Z'))
        values = seed['trade']
        self.assertEqual(Decimal(str(values['stake_amount'])), Decimal('2500.25') * Decimal('0.12') / 2)
        self.assertEqual((values['amount'], values['amount_requested'], values['is_short'], values['timeframe']),
                         (0, 0.12, False, 60))
        self.assertTrue(entry('sell')[1]['trade']['is_short'])

    def test_optional_bindings_are_carried(self):
        _, seed = entry(daily_request_id='d1', live_target_order={'action': 'OPEN'})
        self.assertEqual((seed['daily_request_id'], seed['live_target_order']), ('d1', {'action': 'OPEN'}))
        self.assertNotIn('daily_request_id', entry()[1])

    def test_entry_requires_the_original_signal(self):
        for signal in (None, {}, {'signal_at': '2027-01-01T05:00:00Z'}):
            with self.subTest(signal=signal), self.assertRaises(WireError):
                seed_for(bot(), dict(pair=PAIR, side='buy', rate='1', amount=1, leverage=1), signal)

    def test_installed_engine_rebuilds_the_trade_as_recovery_does(self):
        from freqtrade.enums import TradingMode
        from freqtrade.persistence import Trade
        _, seed = entry()
        values = dict(seed['trade'])
        values['trading_mode'] = TradingMode(values['trading_mode'])
        values['open_date'] = datetime.fromisoformat(values['open_date'])
        trade = Trade(**values)
        self.assertEqual((trade.pair, trade.is_short, trade.leverage, trade.trading_mode),
                         (PAIR, False, 2.0, TradingMode.FUTURES))
        self.assertEqual(trade.open_date.replace(tzinfo=timezone.utc), datetime(2027, 1, 1, 5, tzinfo=timezone.utc))
        self.assertAlmostEqual(trade.stake_amount, 150.015)
        self.assertEqual((trade.fee_open, trade.fee_close, trade.amount_requested), (0.0005, 0.0005, 0.12))


if __name__ == '__main__':
    unittest.main()
