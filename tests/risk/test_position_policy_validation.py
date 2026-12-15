"""Refusals in the dynamic policy and the venue lot-grid arithmetic.

Pure functions and a synthetic exchange object: no venue, keys or orders.
"""
from decimal import Decimal as D
from types import SimpleNamespace as NS
import copy, time, unittest
from unittest import mock

from ccxt import TICK_SIZE

from executor import position_policy as P

SHA = 'a' * 64
LOT = {'filterType': 'LOT_SIZE', 'minQty': '0.001', 'maxQty': '1000', 'stepSize': '0.001'}
MARKET_LOT = {'filterType': 'MARKET_LOT_SIZE', 'minQty': '0.01', 'maxQty': '100', 'stepSize': '0.002'}
NOTIONAL = {'filterType': 'MIN_NOTIONAL', 'notional': '5'}


def refused(case, fn, reason):
    with case.assertRaises(ValueError) as caught:
        fn()
    case.assertEqual(str(caught.exception), reason)


class Policy(unittest.TestCase):
    def test_algorithm_horizon_and_rule_probe(self):
        self.assertEqual(P.dynamic_policy()['algorithm'], 'VOL_STOP_SIGNAL_V1')
        forecast = P.dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60)
        self.assertEqual(forecast['prediction_column'], '&-return_60m')
        probe = {'strategy_sha256': SHA, 'plan_sha256': 'b' * 64}
        self.assertEqual(P.dynamic_policy(algorithm=P.RULE_PROBE, rule_probe=probe)['rule_probe'], probe)
        for name, kwargs in (('probe horizon', dict(algorithm=P.RULE_PROBE, rule_probe=probe, horizon_minutes=60)),
                             ('probe missing', dict(algorithm=P.RULE_PROBE)),
                             ('probe keys', dict(algorithm=P.RULE_PROBE, rule_probe={**probe, 'x': SHA})),
                             ('probe digest', dict(algorithm=P.RULE_PROBE, rule_probe={**probe, 'plan_sha256': 'A' * 64})),
                             ('probe elsewhere', dict(rule_probe=probe))):
            with self.subTest(name):
                refused(self, lambda: P.dynamic_policy(**kwargs), 'dynamic_rule_probe_policy')
        for horizon in (0, -5, 60.0, True, None):
            with self.subTest(horizon=horizon):
                refused(self, lambda: P.dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=horizon),
                        'dynamic_policy_horizon')
        refused(self, lambda: P.dynamic_policy(horizon_minutes=60), 'dynamic_policy_algorithm')
        refused(self, lambda: P.dynamic_policy(algorithm='OTHER'), 'dynamic_policy_algorithm')

    def test_validate_policy(self):
        policy = P.dynamic_policy('0.2')
        self.assertIs(P.validate_policy(policy), policy)
        for name, change in (('fraction zero', {'drawdown_fraction': '0'}), ('fraction one', {'drawdown_fraction': '1'}),
                             ('ttl zero', {'signal_ttl_seconds': 0}), ('ttl high', {'signal_ttl_seconds': 121}),
                             ('ttl float', {'signal_ttl_seconds': 60.0}), ('seed', {'engine_stake_seed': '1'}),
                             ('extra', {'max_leverage': '1'})):
            with self.subTest(name):
                refused(self, lambda: P.validate_policy({**policy, **change}), 'dynamic_policy_fields')
        for edge in (1, 120):
            self.assertEqual(P.validate_policy({**policy, 'signal_ttl_seconds': edge})['signal_ttl_seconds'], edge)
        self.assertEqual(P.validate_policy(P.dynamic_policy('0.999'))['drawdown_fraction'], '0.999')

    def test_decimal(self):
        self.assertEqual(P.decimal(2), D(2))
        refused(self, lambda: P.decimal(True), 'position_decimal')
        for value in ('NaN', 'Infinity', float('inf')):
            with self.subTest(value=value):
                refused(self, lambda: P.decimal(value), 'position_nonfinite')


class LotGrid(unittest.TestCase):
    def limits(self, filters, ordertype='market'):
        return P._order_quantity_limits(filters, ordertype)

    def test_filters_and_grid(self):
        got = self.limits([LOT, MARKET_LOT, NOTIONAL, {'filterType': 'PRICE_FILTER'}])
        self.assertEqual(got, (D('0.002'), D('0.01'), D('100'), D('5'), D('Infinity')))
        self.assertEqual(self.limits([LOT, NOTIONAL], 'limit')[:3], (D('0.001'), D('0.001'), D('1000')))
        for name, args in (('type', ([LOT, NOTIONAL], 'stop')), ('not list', ({'a': LOT}, 'limit')),
                           ('market lot missing', ([LOT, NOTIONAL], 'market')), ('notional missing', ([LOT, MARKET_LOT], 'market'))):
            with self.subTest(name):
                refused(self, lambda: P._order_quantity_limits(*args), 'dynamic_minimum_entry_filters')
        for name, row in (('min above max', {**LOT, 'minQty': '2000'}), ('negative min', {**LOT, 'minQty': '-1'}),
                          ('negative step', {**LOT, 'stepSize': '-0.001'}), ('off grid', {**LOT, 'minQty': '0.0015'})):
            with self.subTest(name):
                refused(self, lambda: self.limits([row, NOTIONAL], 'limit'), 'dynamic_minimum_entry_lot_grid')
        refused(self, lambda: self.limits([{**LOT, 'stepSize': '0'}, NOTIONAL], 'limit'), 'dynamic_minimum_entry_lot_grid')
        self.assertEqual(self.limits([{**LOT, 'stepSize': '0'}, MARKET_LOT, NOTIONAL])[0], D('0.002'))
        refused(self, lambda: self.limits([LOT, {'filterType': 'NOTIONAL', 'minNotional': '-1'}], 'limit'),
                'dynamic_minimum_entry_notional_filter')
        both = self.limits([LOT, NOTIONAL, {'filterType': 'NOTIONAL', 'minNotional': '7', 'maxNotional': '900'}], 'limit')
        self.assertEqual(both[3:], (D('7'), D('900')))
        low = self.limits([LOT, {'filterType': 'MIN_NOTIONAL', 'notional': '9'},
                           {'filterType': 'NOTIONAL', 'minNotional': '1', 'maxNotional': '50'}], 'limit')
        self.assertEqual(low[3:], (D('9'), D('50')))
        tighter_first = self.limits([LOT, {'filterType': 'MIN_NOTIONAL', 'notional': '1', 'maxNotional': '50'},
                                     {'filterType': 'NOTIONAL', 'minNotional': '1', 'maxNotional': '900'}], 'limit')
        self.assertEqual(tighter_first[4], D('50'))
        edges = self.limits([{**LOT, 'minQty': '0', 'maxQty': '0.002'},
                             {'filterType': 'MIN_NOTIONAL', 'notional': '0'}], 'limit')
        self.assertEqual(edges[1:4], (D('0'), D('0.002'), D('0')))  # zero minimum and zero notional are allowed
        self.assertEqual(self.limits([{**LOT, 'minQty': '5', 'maxQty': '5'}, NOTIONAL], 'limit')[1:3], (D('5'), D('5')))
        mixed = self.limits([{**LOT, 'minQty': '0.003', 'stepSize': '0.003'}, MARKET_LOT, NOTIONAL])
        self.assertEqual(mixed[:2], (D('0.006'), D('0.01')))  # the common grid of 0.003 and 0.002

    def test_minimum_entry_quantity(self):
        filters = [LOT, MARKET_LOT, NOTIONAL]
        self.assertEqual(P.minimum_entry_quantity(filters, 'market', '100', '0.001'), D('0.050'))
        self.assertEqual(P.minimum_entry_quantity(filters, 'market', '1', '0.001'), D('5.000'))
        self.assertEqual(P.minimum_entry_quantity(filters, 'market', '1000', '0.0211'), D('0.022'))
        self.assertEqual(P.minimum_entry_quantity(filters, 'market', '1000', '0.001'), D('0.010'))
        self.assertEqual(P.minimum_entry_quantity([LOT, NOTIONAL], 'limit', '10000', '0.0001'), D('0.001'))
        for price, floor in (('0', '1'), ('-1', '1'), ('1', '0')):
            with self.subTest(price=price, floor=floor):
                refused(self, lambda: P.minimum_entry_quantity(filters, 'market', price, floor), 'dynamic_minimum_entry_reference')
        refused(self, lambda: P.minimum_entry_quantity(filters, 'market', '100', '100.002'), 'dynamic_minimum_entry_filter_ceiling')
        self.assertEqual(P.minimum_entry_quantity(filters, 'market', '100', '100'), D('100'))
        capped = [LOT, MARKET_LOT, {'filterType': 'NOTIONAL', 'minNotional': '5', 'maxNotional': '1000'}]
        self.assertEqual(P.minimum_entry_quantity(capped, 'market', '100', '10'), D('10'))
        refused(self, lambda: P.minimum_entry_quantity(capped, 'market', '100', '10.001'), 'dynamic_minimum_entry_filter_ceiling')

    def test_live_net_minimum(self):
        # 0.05 USDT margin at 2x and price 100 is exactly 0.001; one step stays one step.
        self.assertEqual(P._live_net_minimum(D('0.001'), D('0.001'), D(0), D(100), D(100), D(2), D('0.05')), D('0.001'))
        self.assertEqual(P._live_net_minimum(D('0.001'), D('0.001'), D(0), D(100), D(100), D(2), D('0.0501')), D('0.002'))
        self.assertEqual(P._live_net_minimum(D('0.001'), D('0.001'), D(5), D(100), D(100), D(1), D('0.0001')), D('0.050'))
        self.assertEqual(P._live_net_minimum(D('0.001'), D('0.003'), D(0), D(100), D(100), D(1), D(0)), D('0.003'))
        self.assertEqual(P._live_net_minimum(D('0.001'), D(0), D(0), D(100), D(100), D(1), D(0)), D('0.001'))


class Exchange:
    id = 'binance'
    precisionMode = TICK_SIZE

    def __init__(self):
        self.markets = {'ETH/USDT:USDT': {'active': True, 'linear': True, 'swap': True, 'settle': 'USDT',
                                          'info': {'filters': [LOT, MARKET_LOT, NOTIONAL]}}}
        self.size, self.tick, self.price = 1, '0.001', None
        self.funding = {'symbol': 'ETH/USDT:USDT', 'timestamp': int(time.time() * 1000), 'info': {'markPrice': '100'}}

    def get_contract_size(self, pair): return self.size
    def get_precision_amount(self, pair): return self.tick
    def price_to_precision(self, pair, rate): return self.price if self.price is not None else rate
    def fetch_funding_rate(self, pair): return copy.deepcopy(self.funding)


class VenueChecks(unittest.TestCase):
    def setUp(self):
        self.ex = Exchange()

    def grid(self, ordertype='market', rate=D('100')):
        return P._live_net_grid(self.ex, 'ETH/USDT:USDT', ordertype, rate)

    def test_market_scope_precision_and_tick(self):
        self.assertEqual(self.grid()[1], D('0.002'))
        self.ex.tick = '0.0005'
        self.assertEqual(self.grid()[1], D('0.002'))
        self.ex.tick = '0.003'
        self.assertEqual(self.grid()[1], D('0.006'))
        self.ex.tick = '0.001'
        for name, change in (('exchange', lambda: setattr(self.ex, 'id', 'okx')),
                             ('inactive', lambda: self.ex.markets['ETH/USDT:USDT'].update(active=None)),
                             ('inverse', lambda: self.ex.markets['ETH/USDT:USDT'].update(linear=False)),
                             ('spot', lambda: self.ex.markets['ETH/USDT:USDT'].update(swap=False)),
                             ('settle', lambda: self.ex.markets['ETH/USDT:USDT'].update(settle='USDC')),
                             ('contract size', lambda: setattr(self.ex, 'size', 10)),
                             ('precision mode', lambda: setattr(self.ex, 'precisionMode', 0))):
            with self.subTest(name):
                self.setUp(); change()
                refused(self, self.grid, 'live_net_quantity_market')
        self.setUp(); self.ex.price = 100.01
        refused(self, lambda: self.grid('limit'), 'live_net_quantity_limit_price_precision')
        self.assertEqual(self.grid('market')[1], D('0.002'))  # a market order has no limit price
        for tick in ('0', '-0.001'):
            with self.subTest(tick=tick):
                self.setUp(); self.ex.tick = tick
                refused(self, self.grid, 'live_net_quantity_native_tick')

    def test_mark_for_market_minimum(self):
        self.assertEqual(P._minimum_price(self.ex, 'ETH/USDT:USDT', 'limit', D(7), 60), D(7))
        self.assertEqual(P._minimum_price(self.ex, 'ETH/USDT:USDT', 'market', D(7), 60), D(100))
        now = int(time.time() * 1000)
        for name, change in (('other symbol', {'symbol': 'BTC/USDT:USDT'}), ('zero mark', {'info': {'markPrice': '0'}}),
                             ('no mark', {'info': {}}), ('float stamp', {'timestamp': float(now)}),
                             ('future', {'timestamp': now + 5000}), ('old', {'timestamp': now - 61000})):
            with self.subTest(name):
                self.setUp(); self.ex.funding.update(change)
                refused(self, lambda: P._minimum_price(self.ex, 'ETH/USDT:USDT', 'market', D(7), 60),
                        'dynamic_minimum_entry_mark_stale_or_unknown')

    def test_mark_age_edges(self):
        now = 1_800_000_000.0
        with mock.patch.object(P.time, 'time', return_value=now):
            for stamp, accepted in ((1_800_000_000_000, True), (1_799_999_940_000, True),
                                    (1_800_000_000_001, False), (1_799_999_939_999, False)):
                with self.subTest(age_ms=1_800_000_000_000 - stamp):
                    self.ex.funding['timestamp'] = stamp
                    call = lambda: P._minimum_price(self.ex, 'ETH/USDT:USDT', 'market', D(7), 60)
                    if accepted:
                        self.assertEqual(call(), D(100))
                    else:
                        refused(self, call, 'dynamic_minimum_entry_mark_stale_or_unknown')

    def test_engine_floor_and_submitted_amount(self):
        floor = [D('0.05')]
        self.ex.get_min_pair_stake_amount = lambda pair, rate, stop, lev: None if floor[0] is None else float(floor[0])
        bot = NS(exchange=self.ex, strategy=NS(stoploss=-0.05))
        order = {'pair': 'ETH/USDT:USDT', 'ordertype': 'market', 'rate': '100', 'leverage': '2', 'amount': '0.050'}
        self.assertIsNone(P.check_minimum_at_submit(bot, {'signal_ttl_seconds': 60}, order))
        refused(self, lambda: P.check_minimum_at_submit(bot, {'signal_ttl_seconds': 60}, {**order, 'amount': '0.052'}),
                'dynamic_minimum_entry_quantity_changed')
        floor[0] = D('3')  # 3 USDT margin at 2x is 0.06 ETH, above the notional minimum
        self.assertIsNone(P.check_minimum_at_submit(bot, {'signal_ttl_seconds': 60}, {**order, 'amount': '0.060'}))
        floor[0] = None
        refused(self, lambda: P.check_minimum_at_submit(bot, {'signal_ttl_seconds': 60}, order),
                'dynamic_minimum_entry_engine_floor_missing')


if __name__ == '__main__':
    unittest.main()
