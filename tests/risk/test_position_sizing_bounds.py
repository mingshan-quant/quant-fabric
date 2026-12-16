"""Bounds in the first-open liquidation proof and the baseline allocation.

Each case below fixes one comparison that no existing test pinned: changing it
left the money-path suite green. live_target_open_risk must keep the first open
at one-times leverage and inside the last bracket's notional cap at the worse
of stop and limit price. allocation must reject an exchange leverage limit
below one, cap leverage at that limit, and size from the lower of equity and
available balance. Pure values; no exchange, account or order.
"""
from decimal import Decimal
import unittest

from executor.position_policy import allocation, live_target_open_risk

PAIR = 'ETH/USDT:USDT'
BRACKET = dict(symbol='ETHUSDT', brackets=[
    dict(bracket=1, notionalFloor=0, notionalCap=1000, maintMarginRatio=.005, cum=0, initialLeverage=10),
    dict(bracket=2, notionalFloor=1000, notionalCap=5000, maintMarginRatio=.01, cum=5, initialLeverage=3),
])


def open_order(**changes):
    order = dict(action='OPEN', pair=PAIR, side='buy', order_type='limit', reduce_only=False,
                 amount='1', limit_price='100', leverage='1')
    order.update(changes)
    return order


def open_risk(**changes):
    return live_target_open_risk(open_order(**changes), bracket=BRACKET, stoploss='-.2',
                                 price_tick='.1', fee_rate='.001')


def allocate(**changes):
    args = dict(equity='1000', available='400', unreflected_reservations='0', weights={PAIR: '1'},
                pair=PAIR, volatility='0.01', stop_distance='0.1', exchange_max_leverage='8',
                fee_rate='0')
    args.update(changes)
    return allocation(**args)


class FirstOpenLeverage(unittest.TestCase):
    def test_only_one_times_leverage_is_in_scope(self):
        self.assertEqual(open_risk(leverage='1.0')['maintenance_upper'], '0.01')
        for leverage in ('2', '0.5', '1.01'):
            with self.subTest(leverage=leverage):
                with self.assertRaisesRegex(ValueError, 'live_net_open_risk_scope'):
                    open_risk(leverage=leverage)


class FirstOpenNotionalCap(unittest.TestCase):
    # The last signed bracket caps notional at 5000; the stop is 80 long, 120 short.
    def test_long_notional_at_the_cap_is_refused(self):
        self.assertEqual(open_risk(amount='49.9')['stop_price'], '80.0')
        with self.assertRaisesRegex(ValueError, 'live_net_open_risk_stop_headroom'):
            open_risk(amount='50')

    def test_short_cap_is_measured_at_the_higher_stop_not_the_limit_price(self):
        # 41.67 * 100 is far below the cap, but 41.67 * 120 at the stop is above it.
        self.assertEqual(open_risk(side='sell', amount='41.66')['stop_price'], '120.0')
        with self.assertRaisesRegex(ValueError, 'live_net_open_risk_stop_headroom'):
            open_risk(side='sell', amount='41.67')


class AllocationBounds(unittest.TestCase):
    def test_exchange_leverage_limit_below_one_is_invalid(self):
        self.assertEqual(allocate(exchange_max_leverage='1')['leverage'], '1')
        with self.assertRaisesRegex(ValueError, 'dynamic_allocation_inputs'):
            allocate(exchange_max_leverage='0.99')

    def test_leverage_never_exceeds_the_exchange_limit(self):
        # Weight 5 asks for six-times leverage; the exchange allows two.
        self.assertEqual(allocate(weights={PAIR: '5'})['leverage'], '6')
        self.assertEqual(allocate(weights={PAIR: '5'}, exchange_max_leverage='2')['leverage'], '2')

    def test_cash_is_capped_by_equity_when_available_exceeds_it(self):
        # One signal against unit cash weight takes half of the usable cash.
        self.assertEqual(Decimal(allocate(available='5000')['margin']), Decimal('500'))
        self.assertEqual(Decimal(allocate(available='5000', unreflected_reservations='100')['margin']),
                         Decimal('450'))
        self.assertEqual(Decimal(allocate(available='400')['margin']), Decimal('200'))


if __name__ == '__main__':
    unittest.main()
