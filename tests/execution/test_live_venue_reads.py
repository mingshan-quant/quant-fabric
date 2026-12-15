"""Read-only venue source: decoding, request shape, refusals and reconciliation. Offline fakes only."""
from decimal import Decimal
import hashlib
import hmac
import io
import json
import unittest
import urllib.error
import urllib.parse
from unittest.mock import patch

from executor import live_venue_v1 as venue
from executor.live_venue_v1 import BinanceReads, ReadError, decode_live_json, number, pair, reconcile

KEY, SECRET = 'k1', 's1'  # synthetic placeholders


class Response:
    def __init__(self, body, status=200):
        self.body, self.status, self.asked = body, status, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size):
        self.asked.append(size)
        return self.body[:size]


class Opener:
    def __init__(self, routes):
        self.routes, self.requests = routes, []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        path = urllib.parse.urlsplit(request.full_url).path
        result = self.routes[path]
        if callable(result):
            result = result(request)
        if isinstance(result, BaseException):
            raise result
        if isinstance(result, Response):
            return result
        return Response(json.dumps(result).encode())


def reads(routes, clock=1793955600.5):
    with patch.object(venue, 'load_protected', lambda path, identity: {'key': KEY, 'secret': SECRET}):
        return BinanceReads('/unused', opener=Opener(routes), clock=lambda: clock)


def http_error(code, body):
    return urllib.error.HTTPError('https://fapi.binance.com/x', code, 'fixture', {}, io.BytesIO(body))


class Values(unittest.TestCase):
    def test_numbers_are_finite_decimal_strings_or_ints(self):
        self.assertEqual(number('1.50'), Decimal('1.50'))
        self.assertEqual(number(-3), Decimal(-3))
        for bad in (1.5, True, None, 'NaN', 'Infinity', '-inf', b'1', [1]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ReadError, 'live_read_decimal'):
                number(bad)

    def test_symbols_are_ascii_alphanumeric_usdt_contracts(self):
        self.assertEqual(pair('ETHUSDT'), 'ETH/USDT:USDT')
        self.assertEqual(pair('1000PEPEUSDT'), '1000PEPE/USDT:USDT')
        for bad in ('ETHBUSD', 'USDT', 'ETH-USDT', 'ETH/USDT', 'ＥＴＨUSDT', 'éUSDT', 7, None, 'ethusdt'):
            with self.subTest(bad=bad), self.assertRaisesRegex(ReadError, 'live_read_symbol'):
                pair(bad)

    def test_json_refuses_duplicates_nonfinite_and_bad_text(self):
        self.assertEqual(decode_live_json(b'{"a":{"b":1.5}}'), {'a': {'b': 1.5}})
        self.assertEqual(decode_live_json('{"a":1.5}', parse_float=Decimal), {'a': Decimal('1.5')})
        # The hook's own codes are wrapped by the decoder's ValueError handler, so every refusal reads as json.
        for raw in (b'{"a":1,"b":{"c":1,"c":2}}', b'{"a":NaN}', b'[Infinity]', b'[-Infinity]',
                    b'{', b'\xff\xfe', b'', b'[1] x'):
            with self.subTest(raw=raw), self.assertRaisesRegex(ReadError, 'live_read_json'):
                decode_live_json(raw)

    def test_redirects_are_refused(self):
        with self.assertRaisesRegex(ReadError, 'live_read_redirect'):
            venue.NoRedirect().redirect_request(None, None, 302, 'x', {}, 'https://elsewhere.invalid/')

    def test_diagnostic_exposes_only_known_codes_endpoints_and_bounded_venue_codes(self):
        error = ReadError('live_read_http_418', venue_code=-99999)
        error.endpoint = '/fapi/v3/account'
        self.assertEqual(error.diagnostic(), ('live_read_http_418', '/fapi/v3/account', -99999))
        for code, endpoint, venue_code, expected in (
                ('live_read_http_600', '/fapi/v3/account', 99999, ('unknown', '/fapi/v3/account', 99999)),
                ('live_read_http_099', '/x', 100000, ('unknown', '-', '-')),
                ('live_read_json', None, -100000, ('live_read_json', '-', '-')),
                ('live_read_http_5000', '/fapi/v1/order', True, ('unknown', '/fapi/v1/order', '-')),
                (7, '/fapi/v1/order', '5', ('unknown', '/fapi/v1/order', '-'))):
            with self.subTest(code=code):
                error = ReadError(code, venue_code=venue_code)
                error.endpoint = endpoint
                self.assertEqual(error.diagnostic(), expected)


class Requests(unittest.TestCase):
    def test_signed_get_carries_only_allowed_parameters(self):
        source = reads({'/fapi/v1/order': {'ok': 1}})
        self.assertEqual(source.read('/fapi/v1/order', {'symbol': 'ETHUSDT', 'orderId': 5}, timeout=3), {'ok': 1})
        request, timeout = source.opener.requests[0]
        self.assertEqual((request.get_method(), timeout), ('GET', 3))
        self.assertEqual(request.get_header('X-mbx-apikey'), KEY)
        url = urllib.parse.urlsplit(request.full_url)
        self.assertEqual(url.scheme + '://' + url.netloc, venue.FAPI)
        query, signature = url.query.rsplit('&signature=', 1)
        self.assertEqual(dict(urllib.parse.parse_qsl(query)),
                         {'symbol': 'ETHUSDT', 'orderId': '5', 'timestamp': '1793955600500', 'recvWindow': '5000'})
        self.assertEqual(signature, hmac.new(SECRET.encode(), query.encode(), hashlib.sha256).hexdigest())
        wallet = reads({'/sapi/v1/account/apiRestrictions': {}})
        wallet.read('/sapi/v1/account/apiRestrictions')
        self.assertTrue(wallet.opener.requests[0][0].full_url.startswith(venue.SAPI + '/sapi/'))

    def test_unknown_endpoints_and_parameters_are_refused_before_any_request(self):
        source = reads({})
        for path, params, code in (('/fapi/v1/allOrders', None, 'live_read_endpoint'),
                                   ('/fapi/v3/account', {'symbol': 'ETHUSDT'}, 'live_read_parameters'),
                                   ('/fapi/v1/order', {'side': 'BUY'}, 'live_read_parameters'),
                                   ('/fapi/v1/leverageBracket', None, 'live_read_parameters'),
                                   ('/fapi/v1/leverageBracket', {}, 'live_read_parameters'),
                                   ('/fapi/v1/leverageBracket', {'symbol': 'ETHUSDT', 'limit': 1},
                                    'live_read_parameters'),
                                   ('/fapi/v1/leverageBracket', {'symbol': 'ETH'}, 'live_read_symbol'),
                                   ('/fapi/v1/leverageBracket', [('symbol', 'ETHUSDT')], 'live_read_parameters')):
            with self.subTest(path=path, params=params), self.assertRaisesRegex(ReadError, code) as raised:
                source.read(path, params)
            self.assertEqual(raised.exception.endpoint, None if code == 'live_read_endpoint' else path)
        self.assertEqual(source.opener.requests, [])
        self.assertEqual(reads({'/fapi/v1/leverageBracket': []}).read('/fapi/v1/leverageBracket',
                                                                        {'symbol': 'ETHUSDT'}), [])

    def test_only_status_200_is_read_and_its_source_kept(self):
        body = b'{"a":1}'
        source = reads({'/fapi/v3/account': Response(body)})
        source.read('/fapi/v3/account')
        self.assertEqual(source.sources, [{'endpoint': '/fapi/v3/account', 'received_at': '2026-11-06T09:00:00.500000Z',
                                           'bytes': 7, 'sha256': hashlib.sha256(body).hexdigest(),
                                           'body_base64': 'eyJhIjoxfQ=='}])
        self.assertEqual(source.opener.routes['/fapi/v3/account'].asked, [2_000_001])
        with self.assertRaisesRegex(ReadError, 'live_read_http_status') as raised:
            reads({'/fapi/v3/account': Response(body, status=204)}).read('/fapi/v3/account')
        self.assertEqual(raised.exception.endpoint, '/fapi/v3/account')

    def test_body_size_bound(self):
        fits = b'[' + b' ' * 1_999_998 + b']'
        self.assertEqual(reads({'/fapi/v1/openOrders': Response(fits)}).read('/fapi/v1/openOrders'), [])
        with self.assertRaisesRegex(ReadError, 'live_read_response_bound'):
            reads({'/fapi/v1/openOrders': Response(fits + b' ')}).read('/fapi/v1/openOrders')

    def test_http_errors_keep_a_bounded_body_and_an_integer_venue_code(self):
        for body, code in ((b'{"code":-1003,"msg":"x"}', -1003), (b'{"code":"-1003"}', None), (b'[1]', None),
                           (b'not json', None), (b'{"code":true}', None)):
            source = reads({'/fapi/v3/account': http_error(429, body)})
            with self.subTest(body=body), self.assertRaisesRegex(ReadError, '^live_read_http_429$') as raised:
                source.read('/fapi/v3/account')
            self.assertEqual(raised.exception.venue_code, code)
            self.assertEqual(raised.exception.endpoint, '/fapi/v3/account')
            self.assertEqual([(s['http_status'], s['bytes']) for s in source.sources], [(429, len(body))])
        exact = b' ' * 16384
        source = reads({'/fapi/v3/account': http_error(418, exact)})
        with self.assertRaisesRegex(ReadError, 'live_read_http_418'):
            source.read('/fapi/v3/account')
        self.assertEqual(len(source.sources), 1)
        source = reads({'/fapi/v3/account': http_error(418, exact + b' ')})
        with self.assertRaisesRegex(ReadError, 'live_read_http_418') as raised:
            source.read('/fapi/v3/account')
        self.assertEqual((source.sources, raised.exception.venue_code), ([], None))

    def test_network_failures_are_one_code(self):
        from http.client import RemoteDisconnected
        for error in (OSError('x'), urllib.error.URLError('x'), RemoteDisconnected('x'), TimeoutError('x')):
            with self.subTest(error=type(error).__name__), self.assertRaisesRegex(ReadError, 'live_read_network'):
                reads({'/fapi/v3/account': error}).read('/fapi/v3/account')


def snapshot_routes(positions=(), orders=(), config=None, dual=False, multi=False, account=None, **extra):
    routes = {'/fapi/v3/positionRisk': list(positions), '/fapi/v1/openOrders': list(orders),
              '/fapi/v1/positionSide/dual': {'dualSidePosition': dual},
              '/fapi/v1/multiAssetsMargin': {'multiAssetsMargin': multi},
              '/fapi/v1/accountConfig': {'dualSidePosition': dual, 'multiAssetsMargin': multi},
              '/fapi/v1/symbolConfig': lambda request: config if config is not None else [
                  {'symbol': dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))['symbol'],
                   'leverage': 3, 'marginType': 'ISOLATED'}],
              '/fapi/v3/account': account or {'totalMarginBalance': '100', 'totalPositionInitialMargin': '10',
                                              'availableBalance': '90'}}
    routes.update(extra)
    return routes


def position(symbol='ETHUSDT', amount='0.5', notional='-1000', side='BOTH'):
    return {'symbol': symbol, 'positionAmt': amount, 'notional': notional, 'positionSide': side}


class Snapshot(unittest.TestCase):
    def test_flat_account_reads_both_mode_endpoints_then_balance(self):
        source = reads(snapshot_routes(positions=[position(amount='0'), position(amount='0.000')]))
        snap = source.snapshot()
        self.assertEqual([s['endpoint'] for s in snap['sources']],
                         ['/fapi/v3/positionRisk', '/fapi/v1/openOrders', '/fapi/v1/positionSide/dual',
                          '/fapi/v1/multiAssetsMargin', '/fapi/v3/account'])
        self.assertEqual((snap['positions'], snap['quantities'], snap['modes_ok']), ([], {}, True))
        self.assertEqual((snap['available_balance'], snap['equity'], snap['position_margin']), ('90', '100', '10'))
        combined = reads(snapshot_routes()).snapshot(combined_account_modes=True)
        self.assertEqual([s['endpoint'] for s in combined['sources']],
                         ['/fapi/v3/positionRisk', '/fapi/v1/openOrders', '/fapi/v1/accountConfig', '/fapi/v3/account'])

    def test_active_positions_are_unique_with_one_isolated_config_each(self):
        snap = reads(snapshot_routes(positions=[position(), position('BTCUSDT', '-0.1', '5000')])).snapshot()
        self.assertEqual(snap['quantities'], {'ETH/USDT:USDT': '0.5', 'BTC/USDT:USDT': '-0.1'})
        self.assertEqual(snap['pair_notionals'], {'ETH/USDT:USDT': '1000', 'BTC/USDT:USDT': '5000'})
        self.assertTrue(snap['modes_ok'])
        with self.assertRaisesRegex(ReadError, 'live_read_position_duplicate'):
            reads(snapshot_routes(positions=[position(), position(amount='0.1')])).snapshot()
        for config in ([], [{}, {}], {}, 'x'):
            with self.subTest(config=config), self.assertRaisesRegex(ReadError, 'live_read_symbol_config') as raised:
                reads(snapshot_routes(positions=[position()], config=config)).snapshot()
            self.assertEqual(raised.exception.args, ('live_read_symbol_config',))

    def test_modes_need_one_way_single_asset_isolated_leverage(self):
        good = {'symbol': 'ETHUSDT', 'leverage': 1, 'marginType': 'ISOLATED'}
        self.assertTrue(reads(snapshot_routes(positions=[position()], config=[good])).snapshot()['modes_ok'])
        for change in (dict(symbol='BTCUSDT'), dict(leverage=0), dict(leverage='0.5'), dict(marginType='CROSSED'),
                       dict(marginType='isolated')):
            with self.subTest(change=change):
                snap = reads(snapshot_routes(positions=[position()], config=[dict(good, **change)])).snapshot()
                self.assertFalse(snap['modes_ok'])
        for routes in (snapshot_routes(positions=[position(side='LONG')]), snapshot_routes(dual=True),
                       snapshot_routes(multi=True), snapshot_routes(dual=None), snapshot_routes(multi=0)):
            with self.subTest(routes=routes['/fapi/v1/positionSide/dual']):
                self.assertFalse(reads(routes).snapshot()['modes_ok'])
        mixed = [position(), position('BTCUSDT', '0.1', '10')]
        configs = iter([[good], [dict(good, symbol='BTCUSDT', marginType='CROSSED')]])
        self.assertFalse(reads(snapshot_routes(positions=mixed, config=None, **{
            '/fapi/v1/symbolConfig': lambda request: next(configs)})).snapshot()['modes_ok'])

    def test_account_lists_and_mode_objects_have_fixed_shapes(self):
        for routes in (snapshot_routes(**{'/fapi/v3/positionRisk': {}}),
                       snapshot_routes(**{'/fapi/v1/openOrders': {}}),
                       snapshot_routes(**{'/fapi/v1/positionSide/dual': []}),
                       snapshot_routes(**{'/fapi/v1/multiAssetsMargin': None}),
                       snapshot_routes(positions=[position(amount='0')] * 1001),
                       snapshot_routes(orders=[{}] * 1001)):
            with self.subTest(), self.assertRaisesRegex(ReadError, 'live_read_account_schema'):
                reads(routes).snapshot()
        self.assertEqual(len(reads(snapshot_routes(positions=[position(amount='0')] * 1000,
                                                    orders=[{}] * 1000)).snapshot()['open_orders']), 1000)

    def test_balance_needs_positive_equity_and_nonnegative_margin_and_available(self):
        base = {'totalMarginBalance': '100', 'totalPositionInitialMargin': '0', 'availableBalance': '0'}
        self.assertEqual(reads({'/fapi/v3/account': base}).account_balance()['equity'], '100')
        for change in (dict(totalMarginBalance='0'), dict(totalMarginBalance='-1'),
                       dict(totalPositionInitialMargin='-0.01'), dict(availableBalance='-0.01')):
            with self.subTest(change=change), self.assertRaisesRegex(ReadError, 'live_read_account_amount'):
                reads({'/fapi/v3/account': dict(base, **change)}).account_balance()
        for value in ([], None):
            with self.subTest(value=value), self.assertRaisesRegex(ReadError, 'live_read_account_schema'):
                reads({'/fapi/v3/account': value}).account_balance()

    def test_permissions_are_exact_booleans(self):
        exact = {'enableWithdrawals': False, 'ipRestrict': True, 'enableFutures': True, 'enableReading': True}
        self.assertEqual(reads({'/sapi/v1/account/apiRestrictions': exact}).permissions(),
                         {'withdrawals_disabled': True, 'ip_restricted': True, 'futures_enabled': True,
                          'reading_enabled': True})
        loose = {'enableWithdrawals': 0, 'ipRestrict': 1, 'enableFutures': 'true'}
        self.assertEqual(set(reads({'/sapi/v1/account/apiRestrictions': loose}).permissions().values()), {False})
        for value in ([], 'x'):
            with self.subTest(value=value), self.assertRaisesRegex(ReadError, 'live_read_permissions_schema'):
                reads({'/sapi/v1/account/apiRestrictions': value}).permissions()

    def test_commission_and_conditional_orders(self):
        rate = {'symbol': 'ETHUSDT', 'makerCommissionRate': '0.0002', 'takerCommissionRate': '0.0005'}
        got = reads({'/fapi/v1/commissionRate': rate}).commission('ETHUSDT')
        self.assertEqual((got['pair'], got['maker_rate'], got['taker_rate'], len(got['sources'])),
                         ('ETH/USDT:USDT', '0.0002', '0.0005', 1))
        reads({'/fapi/v1/commissionRate': dict(rate, rpiCommissionRate='0')}).commission('ETHUSDT')
        for value in ([], dict(rate, symbol='BTCUSDT'), dict(rate, extra='1'), dict(rate, makerCommissionRate=2),
                      {k: v for k, v in rate.items() if k != 'takerCommissionRate'},
                      dict(rate, rpiCommissionRate=0), dict(rate, makerCommissionRate='x')):
            with self.subTest(value=value), self.assertRaisesRegex(ReadError, 'live_read_commission_schema'):
                reads({'/fapi/v1/commissionRate': value}).commission('ETHUSDT')
        self.assertEqual(reads({'/fapi/v1/openAlgoOrders': []}).require_no_conditional_orders()['bytes'], 2)
        with self.assertRaisesRegex(ReadError, 'live_venue_conditional_orders_present'):
            reads({'/fapi/v1/openAlgoOrders': [{}]}).require_no_conditional_orders()
        with self.assertRaisesRegex(ReadError, 'live_read_conditional_orders_schema'):
            reads({'/fapi/v1/openAlgoOrders': {}}).require_no_conditional_orders()


PAIR = 'ETH/USDT:USDT'


def native(order_id, trade_id=1, side='buy', filled='0.5', is_open=False, pair_=PAIR):
    return {'ft_pair': pair_, 'order_id': order_id, 'ft_trade_id': trade_id, 'ft_order_side': side,
            'filled': filled, 'ft_is_open': is_open}


def venue_state(quantities=None, orders=(), modes_ok=True):
    return {'quantities': quantities or {}, 'open_orders': list(orders), 'modes_ok': modes_ok}


class Reconcile(unittest.TestCase):
    def check(self, trades, orders, venue_side):
        return reconcile({'trades': trades, 'orders': orders}, venue_side)

    def test_open_trade_quantity_is_entries_minus_exits_signed_by_side(self):
        trades = [{'id': 1, 'pair': PAIR, 'is_open': True},
                  {'id': 2, 'pair': 'BTC/USDT:USDT', 'is_open': True, 'is_short': True},
                  {'id': 3, 'pair': PAIR, 'is_open': False}]
        orders = [native(1), native(2, side='sell', filled='0.2'), native(3, filled=None),
                  native(4, trade_id=2, side='sell', filled='0.3', pair_='BTC/USDT:USDT'),
                  native(5, trade_id=3, filled='9')]
        result = self.check(trades, orders, venue_state({PAIR: '0.3', 'BTC/USDT:USDT': '-0.3'}))
        self.assertTrue(result['reconciled'])
        self.assertEqual(result['expected_quantities'], {PAIR: '0.3', 'BTC/USDT:USDT': '-0.3'})
        flat = self.check([{'id': 1, 'pair': PAIR, 'is_open': True}], [native(1), native(2, side='sell')],
                          venue_state())
        self.assertEqual((flat['reconciled'], flat['expected_quantities']), (True, {}))

    def test_more_exits_than_entries_is_refused(self):
        with self.assertRaisesRegex(ReadError, 'live_native_negative_position'):
            self.check([{'id': 1, 'pair': PAIR, 'is_open': True}],
                       [native(1, filled='0.1'), native(2, side='sell', filled='0.2')], venue_state())

    def test_quantity_tolerance_is_relative_with_an_absolute_floor(self):
        trades = [{'id': 1, 'pair': PAIR, 'is_open': True}]
        for filled, held, ok in (('1', '1.000001', True), ('1', '1.0000011', False), ('0.00000002', '0.00000001', True),
                                 ('0.00000003', '0.00000001', False), ('1', '0', False)):
            with self.subTest(filled=filled, held=held):
                self.assertEqual(self.check(trades, [native(1, filled=filled)], venue_state({PAIR: held}))['reconciled'],
                                 ok)
        self.assertFalse(self.check([], [], venue_state({PAIR: '0.1'}))['reconciled'])

    def test_open_orders_must_be_known_open_unique_and_equally_filled(self):
        trades = [{'id': 1, 'pair': PAIR, 'is_open': True}]
        orders = [native(1), native(7, filled='0.1', is_open=True)]
        held = venue_state({PAIR: '0.6'}, [{'symbol': 'ETHUSDT', 'orderId': 7, 'executedQty': '0.1'}])
        self.assertTrue(self.check(trades, orders, held)['reconciled'])
        changed = venue_state({PAIR: '0.6'}, [{'symbol': 'ETHUSDT', 'orderId': 7, 'executedQty': '0.2'}])
        self.assertFalse(self.check(trades, orders, changed)['reconciled'])
        missing = venue_state({PAIR: '0.6'})
        self.assertFalse(self.check(trades, orders, missing)['reconciled'])
        closed = [native(1), native(7, filled='0.1', is_open=False)]
        result = self.check(trades, closed, held)
        self.assertEqual((result['reconciled'], result['unknown_orders']), (False, 1))
        foreign = venue_state({PAIR: '0.6'}, held['open_orders'] + [{'symbol': 'BTCUSDT', 'orderId': 7,
                                                                       'executedQty': '0'}])
        self.assertEqual(self.check(trades, orders, foreign)['unknown_orders'], 1)
        with self.assertRaisesRegex(ReadError, 'live_venue_duplicate_open_order'):
            self.check(trades, orders, venue_state({PAIR: '0.6'}, held['open_orders'] * 2))
        self.assertFalse(self.check(trades, orders, dict(held, modes_ok=False))['reconciled'])


if __name__ == '__main__':
    unittest.main()
