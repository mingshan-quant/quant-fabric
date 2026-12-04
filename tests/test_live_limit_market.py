from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor.freqtrade_supervisor import live_limit_market, live_limit_market_metadata
from producer.contract_v1 import ContractError, sha256


PAIR = 'ETH/USDT:USDT'
METADATA = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
BOOK = 'https://fapi.binance.com/fapi/v1/ticker/bookTicker?symbol=ETHUSDT'
NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


def payload(value):
    return json.dumps(value, separators=(',', ':')).encode()


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


class RootLimitMarket(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.market = dict(symbol='ETHUSDT', baseAsset='ETH', quoteAsset='USDT', marginAsset='USDT',
                           status='TRADING', contractType='PERPETUAL', orderTypes=['MARKET', 'LIMIT'],
                           filters=[
                               dict(filterType='PRICE_FILTER', minPrice='0.010', maxPrice='50000', tickSize='0.010'),
                               dict(filterType='LOT_SIZE', minQty='0.001', maxQty='500', stepSize='0.001'),
                               dict(filterType='MARKET_LOT_SIZE', minQty='0.005', maxQty='100', stepSize='0.005'),
                               dict(filterType='MIN_NOTIONAL', notional='5.00'),
                           ])
        self.book = dict(symbol='ETHUSDT', bidPrice='2099.880', askPrice='2099.890', bidQty='0.1', askQty='1',
                         time=int((NOW - timedelta(seconds=1)).timestamp() * 1000))
        self.calls = []

    def opener(self, replies):
        fixture = self

        class Response:
            status = 200

            def __init__(self, url, raw):
                self.url, self.raw = url, raw

            def __enter__(self):
                return self

            def __exit__(self, *unused):
                return False

            def geturl(self):
                return self.url

            def read(self, maximum):
                limit = 8_000_001 if self.url == METADATA else 50_001
                fixture.assertEqual(maximum, limit)
                return self.raw[:maximum]

        def open_url(url, *, timeout):
            self.calls.append((url, timeout))
            raw = replies[url]
            if isinstance(raw, tuple):
                returned_url, raw = raw
            else:
                returned_url = url
            return Response(returned_url, raw)

        return SimpleNamespace(open=open_url)

    def metadata(self, *markets):
        value = payload({'symbols': list(markets or [self.market])})
        return live_limit_market_metadata(clock=lambda: self.now, opener=self.opener({METADATA: value}))

    def quote(self, *, metadata=None, book=None):
        metadata = self.metadata() if metadata is None else metadata
        book = self.book if book is None else book
        raw = book if type(book) is bytes else payload(book)
        return live_limit_market(PAIR, metadata, clock=lambda: self.now, opener=self.opener({BOOK: raw}))

    def test_retains_the_exact_bounded_bodies_and_limit_not_market_lot(self):
        metadata = self.metadata(dict(self.market, symbol='ALTUSDT'), self.market)
        quote = self.quote(metadata=metadata)
        self.assertEqual(self.calls, [(METADATA, 5), (BOOK, 5)])
        self.assertEqual(quote['metadata_sha256'], sha256(metadata['raw']))
        self.assertEqual(quote['book_source']['raw'], payload(self.book))
        self.assertEqual(quote['book_source']['raw_sha256'], sha256(payload(self.book)))
        self.assertEqual((quote['pair'], quote['symbol'], quote['bid'], quote['ask']),
                         (PAIR, 'ETHUSDT', '2099.88', '2099.89'))
        self.assertEqual(quote['observed_at'], stamp(NOW - timedelta(seconds=1)))
        self.assertEqual(quote['valid_until'], stamp(NOW + timedelta(seconds=19)))
        market = quote['market']
        self.assertEqual((market['amount_step'], market['minimum_quantity'], market['maximum_quantity']),
                         ('0.001', '0.001', '500'))
        self.assertEqual((market['price_tick'], market['minimum_price'], market['maximum_price']),
                         ('0.01', '0.01', '50000'))
        self.assertEqual((market['minimum_notional'], market['maximum_notional']), ('5', None))

    def test_old_metadata_remains_an_upper_bound_on_book_validity(self):
        self.now = NOW - timedelta(seconds=298)
        metadata = self.metadata()
        self.now = NOW
        self.assertEqual(self.quote(metadata=metadata)['valid_until'], stamp(NOW + timedelta(seconds=2)))
        self.now += timedelta(seconds=2)
        with self.assertRaisesRegex(ContractError, 'metadata_stale'):
            self.quote(metadata=metadata)
        self.assertEqual(self.calls, [(METADATA, 5), (BOOK, 5)])

    def test_replays_signed_limit_inputs_from_one_original_batch(self):
        metadata = self.metadata()
        direct = self.quote(metadata=metadata)
        raw = payload([dict(self.book, symbol='BTCUSDT'), self.book])
        batch = dict(source=BOOK.split('?')[0], raw=raw, raw_sha256=sha256(raw),
                     requested_at=stamp(NOW-timedelta(seconds=2)), received_at=stamp(NOW))
        projected = live_limit_market(PAIR, metadata, clock=lambda: self.now,
                                      batch_book=batch, opener=self.opener({}))
        self.assertEqual(projected, dict(direct, book_source=batch))
        self.assertEqual(self.calls, [(METADATA, 5), (BOOK, 5)])
        for rows in ([self.book, self.book], [dict(self.book, symbol='BTCUSDT')]):
            raw = payload(rows)
            with self.assertRaisesRegex(ContractError, 'live_limit_market_symbol'):
                live_limit_market(PAIR, metadata, clock=lambda: self.now,
                                  batch_book=dict(batch, raw=raw, raw_sha256=sha256(raw)))
        with self.assertRaisesRegex(ContractError, 'batch_binding'):
            live_limit_market(PAIR, metadata, clock=lambda: self.now,
                              batch_book=dict(batch, raw_sha256='a'*64))
        self.now += timedelta(seconds=19)
        with self.assertRaisesRegex(ContractError, 'stale_or_future'):
            live_limit_market(PAIR, metadata, clock=lambda: self.now, batch_book=batch)

    def test_stale_or_malformed_book_holds_candidate(self):
        metadata = self.metadata()
        for changes, reason in (({'symbol': 'BTCUSDT'}, 'symbol'), ({'askQty': '0'}, 'book_prices'),
                                ({'askPrice': '2099.889'}, 'book_prices'), ({'askPrice': '2098'}, 'book_prices'),
                                ({'time': 0}, 'time_required'),
                                ({'time': int((NOW - timedelta(seconds=20)).timestamp() * 1000)}, 'stale_or_future'),
                                ({'time': int((NOW + timedelta(seconds=1)).timestamp() * 1000)}, 'stale_or_future')):
            with self.subTest(changes=changes), self.assertRaisesRegex(ContractError, reason):
                self.quote(metadata=metadata, book=dict(self.book, **changes))
        duplicate = payload(self.book)[:-1] + b',"bidPrice":"50000"}'
        with self.assertRaisesRegex(ContractError, 'duplicate_key'):
            self.quote(metadata=metadata, book=duplicate)

    def test_missing_ambiguous_or_unqualified_market_cannot_price_an_offer(self):
        cases = (
            ([dict(self.market, symbol='ALTUSDT')], 'symbol'),
            ([self.market, self.market], 'symbol'),
            ([dict(self.market, status='SETTLING')], 'contract'),
            ([dict(self.market, marginAsset='USDC')], 'contract'),
            ([dict(self.market, contractType='CURRENT_QUARTER')], 'contract'),
            ([dict(self.market, orderTypes=['MARKET'])], 'contract'),
            ([dict(self.market, filters=self.market['filters'][:-1])], 'filters'),
            ([dict(self.market, filters=self.market['filters'] + [self.market['filters'][1]])], 'filters'),
        )
        for rows, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(ContractError, reason):
                self.quote(metadata=self.metadata(*rows))
        self.assertNotIn((BOOK, 5), self.calls)

    def test_metadata_content_identity_and_http_source_are_enforced(self):
        metadata = self.metadata()
        with self.assertRaisesRegex(ContractError, 'metadata_binding'):
            self.quote(metadata=dict(metadata, raw=b'{"symbols":[]}'))
        with self.assertRaisesRegex(ContractError, 'metadata_binding'):
            self.quote(metadata=dict(metadata, source='https://wrong.example'))
        with self.assertRaisesRegex(ContractError, 'http_source'):
            live_limit_market_metadata(clock=lambda: NOW, opener=self.opener({
                METADATA: ('https://wrong.example', payload({'symbols': [self.market]})),
            }))
        with self.assertRaisesRegex(ContractError, 'response'):
            self.quote(metadata=metadata, book=b'x' * 50_001)

    def test_default_reader_disables_proxy_and_redirects(self):
        from executor.live_venue_v1 import NoRedirect

        source = self.opener({METADATA: payload({'symbols': [self.market]})})
        with patch('executor.freqtrade_supervisor.urllib.request.build_opener', return_value=source) as factory:
            live_limit_market_metadata(clock=lambda: NOW)
        proxy, redirect, tls = factory.call_args.args
        self.assertEqual(proxy.proxies, {})
        self.assertIsInstance(redirect, NoRedirect)
        self.assertEqual(tls.__class__.__name__, 'HTTPSHandler')

    def test_projected_tick_and_cost_fields_match_the_pinned_ccxt_usdm_parser(self):
        try:
            import ccxt
        except ModuleNotFoundError:
            self.skipTest('official SDK runtime not present')
        selected = self.quote()['market']
        venue = ccxt.binanceusdm().parse_market(self.market)
        self.assertTrue(venue['linear'] and venue['swap'] and venue['active'])
        self.assertEqual(venue['settle'], 'USDT')
        for actual, key in ((venue['precision']['amount'], 'amount_step'), (venue['precision']['price'], 'price_tick'),
                            (venue['limits']['amount']['min'], 'minimum_quantity'),
                            (venue['limits']['cost']['min'], 'minimum_notional')):
            self.assertEqual(Decimal(str(actual)), Decimal(selected[key]))


if __name__ == '__main__':
    unittest.main()
