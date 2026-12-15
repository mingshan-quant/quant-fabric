"""Refusals in the supervisor's public market reads and small helpers.

Synthetic replies and temporary files only: no venue, keys or orders.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import copy, json, os, tempfile, unittest

from executor import freqtrade_supervisor as S
from producer.contract_v1 import ContractError, sha256

PAIR = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
MARKET = {'symbol': 'ETHUSDT', 'baseAsset': 'ETH', 'quoteAsset': 'USDT', 'marginAsset': 'USDT',
          'status': 'TRADING', 'contractType': 'PERPETUAL', 'orderTypes': ['LIMIT'],
          'filters': [{'filterType': 'PRICE_FILTER', 'minPrice': '0.01', 'maxPrice': '50000', 'tickSize': '0.01'},
                      {'filterType': 'LOT_SIZE', 'minQty': '0.001', 'maxQty': '500', 'stepSize': '0.001'},
                      {'filterType': 'MIN_NOTIONAL', 'notional': '5'}]}
BOOK = {'symbol': 'ETHUSDT', 'bidPrice': '2099.88', 'askPrice': '2099.89', 'bidQty': '0.1', 'askQty': '1',
        'time': int((NOW - timedelta(seconds=1)).timestamp() * 1000)}


def raw(value):
    return json.dumps(value, separators=(',', ':')).encode()


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


def padded(value, size):
    body = raw(value)
    return body + b' ' * (size - len(body))


class FixedNow(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def refused(case, fn, reason):
    with case.assertRaises(ContractError) as caught:
        fn()
    case.assertEqual(str(caught.exception), reason)


class Reply:
    def __init__(self, url, body, status=200):
        self.url, self.body, self.status = url, body, status
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def geturl(self): return self.url
    def read(self, n): return self.body[:n]


class SourceRead(unittest.TestCase):
    def read(self, body, *, status=200, returned=None, times=(NOW, NOW)):
        clock = iter(times)
        opener = NS(open=lambda url, timeout: Reply(returned or url, body, status))
        return S._read_limit_market_source('https://x.test/a', 10, opener, lambda: next(clock))

    def test_status_redirect_size_and_clock(self):
        self.assertEqual(self.read(b'0123456789')['raw'], b'0123456789')
        refused(self, lambda: self.read(b'1', status=204), 'live_limit_market_http_source')
        refused(self, lambda: self.read(b'1', returned='https://x.test/b'), 'live_limit_market_http_source')
        refused(self, lambda: self.read(b''), 'live_limit_market_response')
        refused(self, lambda: self.read(b'0123456789A'), 'live_limit_market_response')
        refused(self, lambda: self.read(b'1', times=(NOW, NOW - timedelta(seconds=1))), 'live_limit_market_response')


class Filters(unittest.TestCase):
    def filters(self, market=None, *, extra=()):
        return S._limit_market_filters(raw({'symbols': [market or MARKET, *extra]}), 'ETH', 'ETHUSDT')

    def test_projection(self):
        got = self.filters()
        self.assertEqual((got['amount_step'], got['price_tick'], got['minimum_quantity'], got['maximum_notional'],
                          got['minimum_price'], got['maximum_price']), ('0.001', '0.01', '0.001', None, '0.01', '50000'))
        unbounded = copy.deepcopy(MARKET); unbounded['filters'][0]['maxPrice'] = '0'
        self.assertIsNone(self.filters(unbounded)['maximum_price'])

    def test_shape_and_contract(self):
        refused(self, lambda: S._limit_market_filters(raw({'symbols': []}), 'ETH', 'ETHUSDT'), 'live_limit_market_metadata_shape')
        refused(self, lambda: S._limit_market_filters(raw({'symbols': [MARKET] * 5001}), 'ETH', 'ETHUSDT'),
                'live_limit_market_metadata_shape')
        refused(self, lambda: S._limit_market_filters(raw([MARKET]), 'ETH', 'ETHUSDT'), 'live_limit_market_metadata_shape')
        refused(self, lambda: self.filters(extra=[MARKET]), 'live_limit_market_symbol')
        for name, change in (('base', {'baseAsset': 'BTC'}), ('quote', {'quoteAsset': 'USDC'}), ('margin', {'marginAsset': 'BNB'}),
                             ('delivery', {'contractType': 'CURRENT_QUARTER'}), ('halted', {'status': 'BREAK'}),
                             ('no limit', {'orderTypes': ['MARKET']}), ('types shape', {'orderTypes': 'LIMIT'}),
                             ('contract size', {'contractSize': '10'})):
            with self.subTest(name):
                refused(self, lambda: self.filters({**MARKET, **change}), 'live_limit_market_contract')
        self.assertEqual(self.filters({**MARKET, 'contractSize': '1'})['symbol'], 'ETHUSDT')
        self.assertEqual(self.filters(extra=[{**MARKET, 'symbol': 'BTCUSDT'}])['symbol'], 'ETHUSDT')
        many = raw({'symbols': [MARKET] + [{'symbol': 'X'}] * 4999})
        self.assertEqual(S._limit_market_filters(many, 'ETH', 'ETHUSDT')['symbol'], 'ETHUSDT')  # 5000 rows are allowed

    def test_filter_rows(self):
        def changed(fn):
            market = copy.deepcopy(MARKET); fn(market['filters']); return market
        for name, fn in (('empty', lambda f: f.clear()), ('too many', lambda f: f.extend([{'filterType': 'X'}] * 62)),
                         ('row type', lambda f: f.append('PRICE_FILTER')), ('type field', lambda f: f.append({'filterType': 1})),
                         ('duplicate', lambda f: f.append(dict(f[1]))), ('no price filter', lambda f: f.pop(0)),
                         ('no lot', lambda f: f.pop(1)), ('zero tick', lambda f: f[0].update(tickSize='0')),
                         ('min off tick', lambda f: f[0].update(minPrice='0.015')),
                         ('max below min', lambda f: f[0].update(maxPrice='0.001', minPrice='0.01')),
                         ('zero min qty', lambda f: f[1].update(minQty='0')),
                         ('notional range', lambda f: f.append({'filterType': 'NOTIONAL', 'minNotional': '10', 'maxNotional': '9'}))):
            with self.subTest(name):
                refused(self, lambda: self.filters(changed(fn)), 'live_limit_market_filters')
        self.assertEqual(len(self.filters(changed(lambda f: f.extend([{'filterType': 'X'}] * 61)))['filters']), 3)
        got = self.filters(changed(lambda f: f[0].update(minPrice='0.01', maxPrice='0.01')))
        self.assertEqual((got['minimum_price'], got['maximum_price']), ('0.01', '0.01'))  # a single price is a range
        got = self.filters(changed(lambda f: f.append({'filterType': 'NOTIONAL', 'minNotional': '5', 'maxNotional': '5'})))
        self.assertEqual((got['minimum_notional'], got['maximum_notional']), ('5', '5'))
        with patch('executor.position_policy._order_quantity_limits',
                   lambda rows, kind: NS(step=D('0.001'), minimum_quantity=D(0), maximum_quantity=D(1),
                                         minimum_notional=D(0), maximum_notional=D(1))):
            refused(self, lambda: self.filters(), 'live_limit_market_filters')  # a zero minimum quantity
        for name, fn in (('price sign', lambda f: f[0].update(minPrice='-0.01')), ('lot sign', lambda f: f[1].update(stepSize='-0.001')),
                         ('lot exponent', lambda f: f[1].update(maxQty='1e3')), ('notional text', lambda f: f[2].update(notional='five')),
                         ('max notional', lambda f: f[2].update(maxNotional='1e9'))):
            with self.subTest(name):
                refused(self, lambda: self.filters(changed(fn)), 'live_limit_market_decimal')


class LimitQuote(unittest.TestCase):
    def setUp(self, market=MARKET):
        body = raw({'symbols': [market]})
        self.metadata = {'source': S._USD_M_METADATA, 'raw': body, 'raw_sha256': sha256(body),
                         'requested_at': stamp(NOW - timedelta(seconds=2)), 'received_at': stamp(NOW - timedelta(seconds=1))}
        self.now = NOW
        self.rows = [dict(BOOK), {**BOOK, 'symbol': 'BTCUSDT'}]

    def batch(self, rows=None, **change):
        body = raw(self.rows if rows is None else rows)
        return {'source': S._USD_M_BATCH_BOOK, 'raw': body, 'raw_sha256': sha256(body),
                'requested_at': stamp(NOW - timedelta(seconds=1)), 'received_at': stamp(NOW), **change}

    def quote(self, pair=PAIR, metadata=None, batch=None):
        return S.live_limit_market(pair, self.metadata if metadata is None else metadata, clock=lambda: self.now,
                                   batch_book=self.batch() if batch is None else batch)

    def test_current_quote(self):
        got = self.quote()
        self.assertEqual((got['bid'], got['ask'], got['valid_until']), ('2099.88', '2099.89', '2026-12-04T00:00:19Z'))

    def test_pair_and_metadata_binding(self):
        for pair in ('ETH/USDT', 'eth/USDT:USDT', 1):
            with self.subTest(pair=pair):
                refused(self, lambda: self.quote(pair), 'quote_pair')
        refused(self, lambda: self.quote(metadata=[]), 'live_limit_market_metadata_binding')
        for name, change in (('source', {'source': S._USD_M_BOOK}), ('raw type', {'raw': 'x'}), ('empty', {'raw': b''}),
                             ('hash', {'raw_sha256': 'f' * 64}), ('empty pinned', {'raw': b'', 'raw_sha256': sha256(b'')})):
            with self.subTest(name):
                refused(self, lambda: self.quote(metadata={**self.metadata, **change}), 'live_limit_market_metadata_binding')
        for name, change, now in (('received before request', {'requested_at': stamp(NOW)}, NOW),
                                  ('received in future', {'received_at': stamp(NOW + timedelta(seconds=1))}, NOW),
                                  ('expired', {}, NOW - timedelta(seconds=1) + timedelta(minutes=5))):
            with self.subTest(name):
                self.now = now
                refused(self, lambda: self.quote(metadata={**self.metadata, **change}), 'live_limit_market_metadata_stale')
        self.now = NOW
        self.metadata['requested_at'] = self.metadata['received_at'] = stamp(NOW)
        self.assertEqual(self.quote()['pair'], PAIR)  # requested, received and now may coincide
        self.setUp()
        edge = padded({'symbols': [MARKET]}, S._USD_M_METADATA_MAX_BYTES)
        self.assertEqual(self.quote(metadata={**self.metadata, 'raw': edge, 'raw_sha256': sha256(edge)})['pair'], PAIR)
        over = edge + b' '
        refused(self, lambda: self.quote(metadata={**self.metadata, 'raw': over, 'raw_sha256': sha256(over)}),
                'live_limit_market_metadata_binding')

    def test_batch_binding(self):
        refused(self, lambda: self.quote(batch=[]), 'live_limit_market_batch_binding')
        for name, change in (('source', {'source': S._USD_M_BOOK + 'ETHUSDT'}), ('raw type', {'raw': 'x'}),
                             ('empty', {'raw': b'', 'raw_sha256': sha256(b'')}), ('hash', {'raw_sha256': 'f' * 64}),
                             ('order', {'requested_at': stamp(NOW + timedelta(seconds=1))}),
                             ('future', {'received_at': stamp(NOW + timedelta(seconds=1))})):
            with self.subTest(name):
                refused(self, lambda: self.quote(batch=self.batch(**change)), 'live_limit_market_batch_binding')
        refused(self, lambda: self.quote(batch=self.batch(rows={'symbol': 'ETHUSDT'})), 'live_limit_market_batch_binding')
        refused(self, lambda: self.quote(batch=self.batch(rows=[BOOK, BOOK])), 'live_limit_market_symbol')
        refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, 'symbol': 'BTCUSDT'}])), 'live_limit_market_symbol')
        self.assertEqual(self.quote(batch=self.batch(requested_at=stamp(NOW)))['pair'], PAIR)
        edge = padded(self.rows, S._USD_M_BATCH_BOOK_BYTES)
        self.assertEqual(self.quote(batch=dict(self.batch(), raw=edge, raw_sha256=sha256(edge)))['pair'], PAIR)
        over = edge + b' '
        refused(self, lambda: self.quote(batch=dict(self.batch(), raw=over, raw_sha256=sha256(over))),
                'live_limit_market_batch_binding')

    def test_single_book_read_must_name_the_symbol(self):
        def read(book):
            opener = NS(open=lambda url, timeout: Reply(url, raw(book)))
            return S.live_limit_market(PAIR, self.metadata, clock=lambda: self.now, opener=opener)
        self.assertEqual(read(BOOK)['symbol'], 'ETHUSDT')
        refused(self, lambda: read({**BOOK, 'symbol': 'BTCUSDT'}), 'live_limit_market_symbol')

    def test_book_prices_and_time(self):
        for name, change in (('crossed', {'bidPrice': '2099.90'}), ('no bid size', {'bidQty': '0'}),
                             ('no ask size', {'askQty': '0'}), ('off tick', {'askPrice': '2099.895'}),
                             ('bid off tick', {'bidPrice': '2099.875'}), ('below minimum', {'bidPrice': '0.00', 'askPrice': '0.01'}),
                             ('above maximum', {'askPrice': '50000.01'})):
            with self.subTest(name):
                refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, **change}])), 'live_limit_market_book_prices')
        self.assertEqual(self.quote(batch=self.batch(rows=[{**BOOK, 'bidPrice': '2099.89'}]))['bid'], '2099.89')
        self.assertEqual(self.quote(batch=self.batch(rows=[{**BOOK, 'askPrice': '50000'}]))['ask'], '50000')
        floor = copy.deepcopy(MARKET); floor['filters'][0]['minPrice'] = '2099.88'
        self.setUp(floor)
        self.assertEqual(self.quote()['bid'], '2099.88')  # the minimum price itself is allowed
        refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, 'bidPrice': '2099.87'}])), 'live_limit_market_book_prices')
        zero = copy.deepcopy(MARKET); zero['filters'][0]['minPrice'] = '0'
        self.setUp(zero)
        refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, 'bidPrice': '0', 'askPrice': '0.01'}])),
                'live_limit_market_book_prices')  # a zero bid is refused even with a zero minimum price
        self.setUp()
        at_now = int(NOW.timestamp() * 1000)
        self.assertEqual(self.quote(batch=self.batch(rows=[{**BOOK, 'time': at_now}]))['observed_at'], '2026-12-04T00:00:00Z')
        for at in ('1', True, 0, 10_000_000_000_000):
            with self.subTest(time=at):
                refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, 'time': at}])), 'quote_exchange_time_required')
        future = int((NOW + timedelta(seconds=1)).timestamp() * 1000)
        refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, 'time': future}])), 'quote_exchange_stale_or_future')
        old = int((NOW - timedelta(seconds=20)).timestamp() * 1000)
        refused(self, lambda: self.quote(batch=self.batch(rows=[{**BOOK, 'time': old}])), 'quote_exchange_stale_or_future')
        edge = int((NOW - timedelta(seconds=19)).timestamp() * 1000)
        self.assertEqual(self.quote(batch=self.batch(rows=[{**BOOK, 'time': edge}]))['valid_until'], '2026-12-04T00:00:01Z')
        # the metadata expiry also bounds the quote
        self.metadata['received_at'] = stamp(NOW - timedelta(minutes=5) + timedelta(seconds=2))
        self.metadata['requested_at'] = self.metadata['received_at']
        self.assertEqual(self.quote()['valid_until'], '2026-12-04T00:00:02Z')


class PublicQuotesAndHelpers(unittest.TestCase):
    def quotes(self, body, pair=PAIR):
        opener = NS(open=lambda url, timeout: Reply(url, body))
        with patch.object(S.urllib.request, 'build_opener', lambda *a: opener):
            return S.public_quotes([pair])

    def test_public_quotes(self):
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        book = {'symbol': 'ETHUSDT', 'bidPrice': '100', 'askPrice': '102', 'time': now_ms - 1000}
        self.assertEqual(self.quotes(raw(book))[PAIR]['mark'], D(101))
        refused(self, lambda: self.quotes(raw(book), 'ETH/USDT'), 'quote_pair')
        refused(self, lambda: self.quotes(b' ' * 50_001), 'quote_size')
        for name, change in (('symbol', {'symbol': 'BTCUSDT'}), ('crossed', {'bidPrice': '103'}), ('zero', {'bidPrice': '0'})):
            with self.subTest(name):
                refused(self, lambda: self.quotes(raw({**book, **change})), 'quote_market')
        self.assertEqual(self.quotes(raw({**book, 'bidPrice': '102'}))[PAIR]['mark'], D(102))
        refused(self, lambda: self.quotes(raw({**book, 'time': str(now_ms)})), 'quote_exchange_time_required')
        refused(self, lambda: self.quotes(raw({**book, 'time': now_ms + 60_000})), 'quote_exchange_stale_or_future')
        refused(self, lambda: self.quotes(raw({**book, 'time': now_ms - 25_000})), 'quote_exchange_stale_or_future')
        refused(self, lambda: self.quotes(raw({**book, 'bidPrice': 'NaN'})), 'nonfinite_native_ledger')
        self.assertEqual(self.quotes(padded(book, 50_000))[PAIR]['mark'], D(101))  # 50 000 bytes are allowed
        refused(self, lambda: self.quotes(padded(book, 50_001)), 'quote_size')

    def test_public_quote_age_edges(self):
        at = int(NOW.timestamp() * 1000)
        book = {'symbol': 'ETHUSDT', 'bidPrice': '100', 'askPrice': '102'}
        with patch.object(S, 'datetime', FixedNow):
            for age_ms, accepted in ((0, True), (20_000, True), (-1, False), (20_001, False)):
                with self.subTest(age_ms=age_ms):
                    call = lambda: self.quotes(raw({**book, 'time': at - age_ms}))
                    if accepted:
                        self.assertEqual(call()[PAIR]['mark'], D(101))
                    else:
                        refused(self, call, 'quote_exchange_stale_or_future')

    def test_helpers(self):
        self.assertEqual(S._decimal(None), D(0))
        refused(self, lambda: S._decimal(float('inf')), 'nonfinite_native_ledger')
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'control.json'
            S._atomic(target, {'a': 1})
            self.assertEqual(json.loads(target.read_text()), {'a': 1})
            self.assertEqual(target.stat().st_mode & 0o777, 0o444)
            self.assertFalse(target.with_suffix('.json.tmp').exists())
            elsewhere = Path(d) / 'elsewhere'; elsewhere.write_text('keep')
            link = Path(d) / 'link.json'; link.symlink_to(elsewhere)
            refused(self, lambda: S._atomic(link, {'a': 2}), 'control_symlink')
            Path(d, 'other.json.tmp').symlink_to(elsewhere)
            refused(self, lambda: S._atomic(Path(d) / 'other.json', {'a': 2}), 'control_symlink')
            self.assertEqual(elsewhere.read_text(), 'keep')
        meminfo = {'text': 'MemTotal: 100 kB\nMemFree: 1 kB\nMemAvailable: 40 kB\n'}
        fake = lambda path: NS(read_text=lambda: meminfo['text'])
        with patch.object(S, 'Path', fake):
            self.assertEqual(S._host_memory(), (102400, 40960))
            meminfo['text'] = 'MemTotal: 100 kB\nMemFree: 1 kB\n'
            refused(self, S._host_memory, 'host_memory_unknown')


if __name__ == '__main__':
    unittest.main()
