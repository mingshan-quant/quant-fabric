"""Native test rotation public market metadata: one bounded read of the public futures exchange information, its shape
checks, and the per-pair TRADING check.  The URL opener is a stand-in; nothing reaches the network, an account, an
order or a credential."""
from unittest import mock
import json
import unittest

from executor import native_test_rotation as T
from producer.contract_v1 import ContractError

URL = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
SYMBOLS = [{'symbol': 'BTCUSDT', 'status': 'TRADING'}, {'symbol': 'ETHUSDT', 'status': 'TRADING'},
           {'symbol': 'XRPUSDT', 'status': 'SETTLING'}]


class Response:
    def __init__(self, raw, log):
        self.raw, self.log = raw, log

    def __enter__(self):
        self.log.append('enter')
        return self

    def __exit__(self, *exc):
        self.log.append('exit')
        return False

    def read(self, size):
        self.log.append(('read', size))
        return self.raw[:size]


class MarketInfo(unittest.TestCase):
    def fetch(self, raw):
        self.log = []

        def opener(url, timeout):
            self.log.append(('open', url, timeout))
            return Response(raw, self.log)
        with mock.patch.object(T.urllib.request, 'urlopen', opener):
            return T._market_info()

    def refused(self, reason, raw):
        with self.assertRaises(OSError) as caught:
            self.fetch(raw)
        self.assertIs(type(caught.exception), OSError)
        self.assertEqual(caught.exception.args, (reason,))
        return caught.exception

    def test_symbols_are_read_once_with_a_bound_and_timeout(self):
        rows = [dict(row, extra=[1]) for row in SYMBOLS]
        self.assertEqual(self.fetch(json.dumps({'timezone': 'UTC', 'symbols': rows}).encode()), rows)
        self.assertEqual(self.log, [('open', URL, 5), 'enter', ('read', 8_000_001), 'exit'])

    def test_size_limit(self):
        body = json.dumps({'symbols': SYMBOLS}).encode()
        exact = body + b' ' * (8_000_000 - len(body))
        self.assertEqual(self.fetch(exact), SYMBOLS)
        self.refused('native_rotation_public_metadata_size', exact + b' ')
        self.refused('native_rotation_public_metadata_size', exact + b' ' * 100)

    def test_unreadable_document_defers_as_an_os_error(self):
        for raw in (b'', b'{', b'\xff', b'[]', b'"symbols"', b'null', b'{"Symbols": []}', b'{"symbols": 1}'):
            with self.subTest(raw=raw):
                error = self.refused('native_rotation_public_metadata_shape', raw)
                if raw in (b'', b'{', b'\xff', b'[]', b'"symbols"', b'null', b'{"Symbols": []}'):
                    self.assertIsInstance(error.__cause__, (ValueError, KeyError, TypeError))

    def test_symbols_must_be_a_non_empty_list_of_named_rows(self):
        bad = [{}, [], 'BTCUSDT', None, [None], [['BTCUSDT', 'TRADING']], [{'symbol': 'BTCUSDT'}],
               [{'status': 'TRADING'}], [{'symbol': 1, 'status': 'TRADING'}], [{'symbol': 'BTCUSDT', 'status': None}],
               SYMBOLS + [{'symbol': 'SOLUSDT', 'status': 1}], [{'symbol': None, 'status': 'TRADING'}] + SYMBOLS]
        for symbols in bad:
            with self.subTest(symbols=symbols):
                error = self.refused('native_rotation_public_metadata_shape',
                                     json.dumps({'symbols': symbols}).encode())
                self.assertIsNone(error.__cause__)

    def test_open_and_read_failures_pass_through(self):
        def opener(url, timeout):
            raise TimeoutError('slow')
        with mock.patch.object(T.urllib.request, 'urlopen', opener):
            with self.assertRaises(TimeoutError):
                T._market_info()


class MarketPossible(unittest.TestCase):
    def check(self, pairs, symbols=SYMBOLS):
        calls = []

        def market_info():
            calls.append(1)
            return symbols
        result = T._market_possible(pairs, market_info)
        self.assertEqual(calls, [1])
        return result

    def refused(self, pairs, symbols=SYMBOLS):
        with self.assertRaisesRegex(ContractError, '^native_rotation_market_not_trading$'):
            self.check(pairs, symbols)

    def test_every_pair_must_trade(self):
        self.assertIsNone(self.check(['BTC/USDT:USDT', 'ETH/USDT:USDT']))
        self.assertIsNone(self.check(['BTC/USDT']))
        self.assertIsNone(self.check([]))

    def test_pair_names_become_futures_symbols(self):
        symbols = [{'symbol': 'BTCUSDC', 'status': 'TRADING'}, {'symbol': 'BTCUSDT', 'status': 'BREAK'}]
        self.assertIsNone(self.check(['BTC/USDC:USDC'], symbols))
        self.refused(['BTC/USDT:USDT'], symbols)
        self.refused(['BTC/USDC:USDT'], [{'symbol': 'BTCUSDT', 'status': 'TRADING'}])

    def test_a_pair_that_is_not_trading_is_refused(self):
        self.refused(['BTC/USDT:USDT', 'XRP/USDT:USDT'])
        self.refused(['XRP/USDT:USDT', 'BTC/USDT:USDT'])
        self.refused(['BTC/USDT:USDT'], [{'symbol': 'BTCUSDT', 'status': 'trading'}])

    def test_a_missing_pair_is_refused(self):
        self.refused(['SOL/USDT:USDT'])
        self.refused(['BTC/USDT:USDT', 'SOL/USDT:USDT'])
        self.refused(['BTC/USDT:USDT'], [])

    def test_a_symbol_listed_twice_is_refused(self):
        self.refused(['BTC/USDT:USDT'], SYMBOLS + [{'symbol': 'BTCUSDT', 'status': 'TRADING'}])
        self.refused(['BTC/USDT:USDT'], [{'symbol': 'BTCUSDT', 'status': 'BREAK'}, SYMBOLS[0]])

    def test_metadata_is_asked_for_once_per_check(self):
        self.assertIsNone(self.check(['BTC/USDT:USDT', 'ETH/USDT:USDT', 'BTC/USDT:USDT']))


if __name__ == '__main__':
    unittest.main()
