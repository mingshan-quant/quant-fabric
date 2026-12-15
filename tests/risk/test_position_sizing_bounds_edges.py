"""Input checks of the allocation and first-open proof, one field at a time.

A mutation sweep of position_policy.allocation, live_target_open_risk and the
signed bracket reader, run with the sizing-bound tests and the dynamic policy,
add-risk, exact-helper and replay tests together, found that turning most "or"
checks into "and", or moving a bound by one, failed no test: each refused input
was only ever wrong together with another, and the limits were never tried at
their edges. Each case below changes one field. Pure values; no exchange,
account or order.
"""
from decimal import Decimal
import unittest

from executor.position_policy import allocation, live_target_open_risk

PAIR = 'ETH/USDT:USDT'
ROW = dict(bracket=1, notionalFloor=0, notionalCap=1000, maintMarginRatio=.005, cum=0, initialLeverage=10)
BRACKET = dict(symbol='ETHUSDT', brackets=[ROW, dict(bracket=2, notionalFloor=1000, notionalCap=5000,
                                                     maintMarginRatio=.01, cum=5, initialLeverage=3)])


def open_order(**changes):
    order = dict(action='OPEN', pair=PAIR, side='buy', order_type='limit', reduce_only=False,
                 amount='1', limit_price='100', leverage='1')
    order.update(changes)
    return order


def open_risk(order=None, bracket=BRACKET, **inputs):
    args = dict(stoploss='-.2', price_tick='.1', fee_rate='.001')
    args.update(inputs)
    return live_target_open_risk(order or open_order(), bracket=bracket, **args)


def allocate(**changes):
    args = dict(equity='1000', available='400', unreflected_reservations='0', weights={PAIR: '1'},
                pair=PAIR, volatility='0.01', stop_distance='0.1', exchange_max_leverage='8', fee_rate='0')
    args.update(changes)
    return allocation(**args)


class AllocationInputs(unittest.TestCase):
    def test_each_input_at_its_edge(self):
        for label, change in (('equity tiny', dict(equity='0.01')), ('no reservation', {}),
                              ('volatility zero', dict(volatility='0')),
                              ('stop near zero', dict(stop_distance='0.0001')),
                              ('stop near one', dict(stop_distance='0.9999')), ('fee zero', dict(fee_rate='0')),
                              ('fee near one', dict(fee_rate='0.9999')),
                              ('other weight zero', dict(weights={PAIR: '1', 'BTC/USDT:USDT': '0'}))):
            with self.subTest(label):
                self.assertIn('margin', allocate(**change))
        for label, change in (('equity zero', dict(equity='0')), ('available below zero', dict(available='-0.01')),
                              ('reservation below zero', dict(unreflected_reservations='-0.01')),
                              ('volatility below zero', dict(volatility='-0.01')),
                              ('stop zero', dict(stop_distance='0')), ('stop one', dict(stop_distance='1')),
                              ('fee below zero', dict(fee_rate='-0.0001')), ('fee one', dict(fee_rate='1')),
                              ('pair unweighted', dict(pair='BTC/USDT:USDT')),
                              ('other weight below zero', dict(weights={PAIR: '1', 'BTC/USDT:USDT': '-0.1'})),
                              ('pair weight zero', dict(weights={PAIR: '0'}))):
            with self.subTest(label), self.assertRaisesRegex(ValueError, 'dynamic_allocation_inputs'):
                allocate(**change)

    def test_zero_available_is_no_balance_not_bad_input(self):
        with self.assertRaisesRegex(ValueError, 'dynamic_no_available_balance'):
            allocate(available='0')

    def test_a_target_that_exactly_uses_the_cash_is_funded(self):
        # One signal against unit cash: target 500 at one-times leverage and no fee.
        exact = allocate(available='500', exchange_max_leverage='1', notional_first=True)
        self.assertEqual((Decimal(exact['target_notional']), Decimal(exact['margin'])), (500, 500))
        with self.assertRaisesRegex(ValueError, 'dynamic_target_exposure_not_funded'):
            allocate(available='499.99', exchange_max_leverage='1', notional_first=True)
        self.assertIn('margin', allocate(available='499.99', exchange_max_leverage='1', notional_first=True,
                                         minimum_only=True))


class FirstOpenScope(unittest.TestCase):
    def test_each_scope_field_alone_is_refused(self):
        self.assertEqual(open_risk()['stop_price'], '80.0')
        for label, change in (('add', dict(action='ADD')), ('market', dict(order_type='market')),
                              ('reduce', dict(reduce_only=True)), ('reduce unset', dict(reduce_only=None)),
                              ('side', dict(side='long')), ('other symbol', dict(pair='BTC/USDT:USDT'))):
            with self.subTest(label), self.assertRaisesRegex(ValueError, 'live_net_open_risk_scope'):
                open_risk(open_order(**change))

    def test_each_price_and_cost_input_at_its_edge(self):
        for label, change in (('fee zero', dict(fee_rate='0')),):
            with self.subTest(label):
                self.assertIn('stop_price', open_risk(**change))
        for label, order, inputs in (
                ('rate zero', open_order(limit_price='0'), {}), ('amount zero', open_order(amount='0'), {}),
                ('tick zero', None, dict(price_tick='0')), ('off tick', open_order(limit_price='100.05'), {}),
                ('stoploss zero', None, dict(stoploss='0')), ('stoploss minus one', None, dict(stoploss='-1')),
                ('fee below zero', None, dict(fee_rate='-0.001')), ('fee one', None, dict(fee_rate='1'))):
            with self.subTest(label), self.assertRaisesRegex(ValueError, 'live_net_open_risk_input'):
                open_risk(order, **inputs)


def bracket(*rows, **top):
    body = dict(symbol='ETHUSDT', brackets=list(rows))
    body.update(top)
    return body


class SignedBrackets(unittest.TestCase):
    def refused(self, value):
        with self.assertRaisesRegex(ValueError, 'live_target_add_risk_brackets'):
            open_risk(bracket=value)

    def test_the_list_holds_one_to_a_hundred_rows(self):
        def chain(n):
            return [dict(ROW, bracket=i + 1, notionalFloor=i * 1000, notionalCap=(i + 1) * 1000) for i in range(n)]

        self.assertEqual(open_risk(bracket=bracket(*chain(100)))['maintenance_upper'], '0.005')
        for label, value in (('none', bracket()), ('too many', bracket(*chain(101))),
                             ('not a list', dict(symbol='ETHUSDT', brackets=tuple(chain(2)))),
                             ('scaled', bracket(ROW, notionalCoef=2))):
            with self.subTest(label):
                self.refused(value)

    def test_each_row_field_alone_is_refused(self):
        self.assertEqual(open_risk(bracket=bracket(dict(ROW, initialLeverage=1)))['maintenance_upper'], '0.005')
        self.assertEqual(open_risk(bracket=bracket(dict(ROW, cum=0)))['maintenance_upper'], '0.005')
        for label, row in (('number text', dict(ROW, bracket='1')), ('second first', dict(ROW, bracket=2)),
                           ('floor', dict(ROW, notionalFloor=1)), ('cap at floor', dict(ROW, notionalCap=0)),
                           ('ratio zero', dict(ROW, maintMarginRatio=0)), ('ratio one', dict(ROW, maintMarginRatio=1)),
                           ('deduction', dict(ROW, cum=-1)), ('leverage below one', dict(ROW, initialLeverage=0.5)),
                           ('fractional leverage', dict(ROW, initialLeverage=1.5))):
            with self.subTest(label):
                self.refused(bracket(row))
        self.refused(bracket(ROW, 'row'))


if __name__ == '__main__':
    unittest.main()
