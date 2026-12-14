"""Exchange reads behind live reconciliation refuse what they cannot trust.

live_venue_v1 turns Binance's signed GET responses into the account view
that decides whether new live entries are allowed. Its per-position check of
isolated margin, one-way mode and leverage, and its refusals for duplicate
positions or orders, symbol configuration, account amounts, JSON bodies,
numbers, symbols, HTTP status, size, redirects and a negative native position
had no test. A fake opener serves fixed bodies; nothing reaches the network.
"""
from copy import deepcopy
import io
import json
import unittest
import urllib.error
from types import SimpleNamespace as NS
from unittest.mock import patch
from urllib.parse import urlsplit

from executor import live_venue_v1 as V
from executor.live_venue_v1 import BinanceReads, ReadError

PAIR = 'ETH/USDT:USDT'
BODIES = {
    '/fapi/v3/positionRisk': [{'symbol': 'ETHUSDT', 'positionAmt': '1', 'notional': '20', 'positionSide': 'BOTH'}],
    '/fapi/v1/openOrders': [],
    '/fapi/v1/symbolConfig': [{'symbol': 'ETHUSDT', 'leverage': 2, 'marginType': 'ISOLATED'}],
    '/fapi/v3/account': {'totalMarginBalance': '100', 'totalPositionInitialMargin': '10', 'availableBalance': '90'},
    '/fapi/v1/accountConfig': {'dualSidePosition': False, 'multiAssetsMargin': False},
    '/sapi/v1/account/apiRestrictions': {'enableWithdrawals': False, 'ipRestrict': True,
                                         'enableFutures': True, 'enableReading': True},
}


class Response(io.BytesIO):
    status = 200


class Reads(unittest.TestCase):
    def setUp(self):
        self.bodies = deepcopy(BODIES)
        self.raw = {}
        self.calls = []

        def respond(request, timeout):
            path = urlsplit(request.full_url).path
            self.calls.append(path)
            self.assertEqual(request.get_method(), 'GET')
            if path in self.raw:
                value = self.raw[path]
                if isinstance(value, BaseException):
                    raise value
                return value
            return Response(json.dumps(self.bodies[path]).encode())

        with patch('executor.live_venue_v1.load_protected', return_value={'key': 'TEST', 'secret': 'TEST'}):
            self.reader = BinanceReads('/fixture', opener=NS(open=respond), clock=lambda: 1)

    def snapshot(self):
        return self.reader.snapshot(combined_account_modes=True)

    def test_each_open_position_must_be_isolated_one_way_with_leverage(self):
        self.assertTrue(self.snapshot()['modes_ok'])
        for table, field, value in (('/fapi/v1/symbolConfig', 'marginType', 'CROSSED'),
                                    ('/fapi/v1/symbolConfig', 'marginType', None),
                                    ('/fapi/v1/symbolConfig', 'leverage', 0),
                                    ('/fapi/v1/symbolConfig', 'symbol', 'BTCUSDT'),
                                    ('/fapi/v3/positionRisk', 'positionSide', 'LONG')):
            with self.subTest(field=field, value=value):
                self.setUp()
                self.bodies[table][0][field] = value
                self.assertFalse(self.snapshot()['modes_ok'])

    def test_flat_positions_are_not_checked_or_counted(self):
        self.bodies['/fapi/v3/positionRisk'][0].update(positionAmt='0', positionSide='LONG')
        view = self.snapshot()
        self.assertTrue(view['modes_ok'])
        self.assertEqual(view['quantities'], {})
        self.assertNotIn('/fapi/v1/symbolConfig', self.calls)

    def test_duplicate_position_or_ambiguous_configuration_is_refused(self):
        self.bodies['/fapi/v3/positionRisk'].append(dict(self.bodies['/fapi/v3/positionRisk'][0]))
        with self.assertRaisesRegex(ReadError, 'live_read_position_duplicate'):
            self.snapshot()
        for rows in ([], [BODIES['/fapi/v1/symbolConfig'][0]] * 2, {}):
            with self.subTest(rows=rows):
                self.setUp()
                self.bodies['/fapi/v1/symbolConfig'] = rows
                with self.assertRaisesRegex(ReadError, 'live_read_symbol_config'):
                    self.snapshot()

    def test_account_amounts_must_be_usable(self):
        self.bodies['/fapi/v3/account']['availableBalance'] = '0'
        self.assertEqual(self.reader.account_balance()['available_balance'], '0')
        for field, value in (('totalMarginBalance', '0'), ('totalPositionInitialMargin', '-1'),
                             ('availableBalance', '-0.01')):
            with self.subTest(field=field):
                self.setUp()
                self.bodies['/fapi/v3/account'][field] = value
                with self.assertRaisesRegex(ReadError, 'live_read_account_amount'):
                    self.reader.account_balance()

    def test_permissions_need_exact_flags_and_an_object(self):
        self.assertEqual(self.reader.permissions(), dict(withdrawals_disabled=True, ip_restricted=True,
                                                         futures_enabled=True, reading_enabled=True))
        self.bodies['/sapi/v1/account/apiRestrictions'].update(enableWithdrawals=0, ipRestrict='true')
        flags = self.reader.permissions()
        self.assertFalse(flags['withdrawals_disabled'])
        self.assertFalse(flags['ip_restricted'])
        self.bodies['/sapi/v1/account/apiRestrictions'] = []
        with self.assertRaisesRegex(ReadError, 'live_read_permissions_schema'):
            self.reader.permissions()

    def test_bodies_with_duplicate_fields_non_finite_values_or_bad_json_are_refused(self):
        # decode_live_json raises live_read_duplicate_field and live_read_nonfinite
        # inside json.loads, but ReadError is a ValueError, so its own except
        # clause turns both into live_read_json. The body is still refused.
        for raw in (b'{"availableBalance":"1","availableBalance":"2"}', b'{"availableBalance":NaN}',
                    b'{"availableBalance":Infinity}', b'{"availableBalance":', b'\xff\xfe'):
            with self.subTest(raw=raw):
                self.raw['/fapi/v3/account'] = Response(raw)
                with self.assertRaisesRegex(ReadError, '^live_read_json$'):
                    self.reader.read('/fapi/v3/account')
        self.raw['/fapi/v3/account'] = Response(b'{"availableBalance":"1","nested":{"a":1}}')
        self.assertEqual(self.reader.read('/fapi/v3/account')['nested'], {'a': 1})

    def test_transport_status_size_redirect_and_errors(self):
        late = Response(b'{}'); late.status = 204
        self.raw['/fapi/v3/account'] = late
        with self.assertRaisesRegex(ReadError, 'live_read_http_status'):
            self.reader.read('/fapi/v3/account')
        self.raw['/fapi/v3/account'] = Response(b' ' * 2_000_001)
        with self.assertRaisesRegex(ReadError, 'live_read_response_bound'):
            self.reader.read('/fapi/v3/account')
        self.raw['/fapi/v3/account'] = Response(b'[' + b' ' * 1_999_998 + b']')
        self.assertEqual(self.reader.read('/fapi/v3/account'), [])
        error = urllib.error.HTTPError('https://fapi.binance.com/fapi/v3/account', 418, 'teapot', {},
                                       io.BytesIO(b'{"code":-1003}'))
        self.raw['/fapi/v3/account'] = error
        with self.assertRaises(ReadError) as caught:
            self.reader.read('/fapi/v3/account')
        self.assertEqual((str(caught.exception), caught.exception.venue_code), ('live_read_http_418', -1003))
        self.assertEqual(caught.exception.endpoint, '/fapi/v3/account')
        self.raw['/fapi/v3/account'] = OSError('reset')
        with self.assertRaisesRegex(ReadError, 'live_read_network'):
            self.reader.read('/fapi/v3/account')
        with self.assertRaisesRegex(ReadError, 'live_read_redirect'):
            V.NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://elsewhere.invalid/')


class Values(unittest.TestCase):
    def test_numbers_must_be_finite_text_or_integers(self):
        self.assertEqual(str(V.number('1.50')), '1.50')
        self.assertEqual(str(V.number(3)), '3')
        for value in (True, 1.5, None, 'NaN', 'Infinity', '-inf'):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ReadError, 'live_read_decimal'):
                    V.number(value)

    def test_symbols_must_be_ascii_alphanumeric_usdt(self):
        self.assertEqual(V.pair('1000PEPEUSDT'), '1000PEPE/USDT:USDT')
        for symbol in ('ETHUSD', 'ETH-USDT', 'ÉTHUSDT', 'USDT', 'ETHUSDC', None, b'ETHUSDT'):
            with self.subTest(symbol=symbol):
                with self.assertRaisesRegex(ReadError, 'live_read_symbol'):
                    V.pair(symbol)


def native(trades=(), orders=()):
    return {'trades': list(trades), 'orders': list(orders)}


def trade(short=False, **changes):
    body = dict(id=1, pair=PAIR, is_open=True, is_short=short)
    body.update(changes)
    return body


def fill(side, filled, oid, open_=False):
    return dict(ft_trade_id=1, ft_order_side=side, filled=filled, order_id=oid, ft_pair=PAIR, ft_is_open=open_)


class Reconcile(unittest.TestCase):
    venue = dict(quantities={}, open_orders=[], modes_ok=True)

    def test_native_exits_beyond_entries_are_refused(self):
        with self.assertRaisesRegex(ReadError, 'live_native_negative_position'):
            V.reconcile(native([trade()], [fill('buy', '1', 1), fill('sell', '1.5', 2)]), self.venue)

    def test_short_remaining_is_negative_and_must_match_the_venue(self):
        orders = [fill('sell', '2', 1), fill('buy', '0.5', 2)]
        view = V.reconcile(native([trade(short=True)], orders), dict(self.venue, quantities={PAIR: '-1.5'}))
        self.assertTrue(view['reconciled'])
        self.assertEqual(view['expected_quantities'], {PAIR: '-1.5'})
        self.assertFalse(V.reconcile(native([trade(short=True)], orders),
                                     dict(self.venue, quantities={PAIR: '1.5'}))['reconciled'])

    def test_duplicate_venue_order_is_refused(self):
        row = dict(orderId=7, symbol='ETHUSDT', executedQty='0')
        with self.assertRaisesRegex(ReadError, 'live_venue_duplicate_open_order'):
            V.reconcile(native(orders=[fill('buy', '0', 7, open_=True)]), dict(self.venue, open_orders=[row, dict(row)]))

    def test_open_order_fill_mismatch_or_missing_venue_order_is_not_reconciled(self):
        local = native(orders=[fill('buy', '0', 7, open_=True)])
        row = dict(orderId=7, symbol='ETHUSDT', executedQty='0')
        self.assertTrue(V.reconcile(local, dict(self.venue, open_orders=[row]))['reconciled'])
        self.assertFalse(V.reconcile(local, dict(self.venue, open_orders=[dict(row, executedQty='0.1')]))['reconciled'])
        self.assertFalse(V.reconcile(local, self.venue)['reconciled'])


if __name__ == '__main__':
    unittest.main()
