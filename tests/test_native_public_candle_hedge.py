from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import asyncio
import sys
from urllib.parse import parse_qs, urlsplit

from executor.freqtrade_bootstrap import install_public_candle_hedge, maybe_install_public_candle_hedge


HOUR = 3_600_000
BOUNDARY = 10 * HOUR
BASE = "https://example.invalid/fapi/v1/klines"
FUTURES = "futures"
PAIR_SYMBOLS = ("BTC", "ETH", "SOL", "BNB")
PAIRS = [symbol + "/USDT:USDT" for symbol in PAIR_SYMBOLS]


def candles(last=BOUNDARY):
    return [[last - offset * HOUR, "2", "3", "1", "2", "0"] for offset in (2, 1, 0)]


class CandleRefreshFixture:
    def __init__(self, responses, *, at=BOUNDARY + 1400):
        self.clock = at
        self.calls = []
        self.finished = []
        self.cancelled = []
        self.responses = responses
        self.api = SimpleNamespace(urls={"api":{"fapiPublic":BASE.rsplit("/", 1)[0]}},
                                   fetch=self.fetch, fapiPublicGetKlines=self.duplicate,
                                   markets={pair: {"id": symbol+"USDT", "linear": True, "swap": True, "settle": "USDT"}
                                            for pair, symbol in zip(PAIRS, PAIR_SYMBOLS)})
        self.exchange = SimpleNamespace(_api_async=self.api, _candle_is_final=self.final,
                                        refresh_latest_ohlcv=self.refresh, ohlcv_candle_limit=lambda tf, kind: 3)

    def final(self, timestamp, timeframe, boundary, started):
        return timestamp == boundary - HOUR and started >= boundary + 15000

    async def fetch(self, url, method="GET", headers=None, body=None):
        symbol = parse_qs(urlsplit(url).query).get("symbol", ["BTCUSDT"])[0]
        occurrence = self.calls.count(symbol)
        self.calls.append(symbol)
        try:
            delay, data = self.responses(symbol, occurrence)
            await asyncio.sleep(delay)
            self.finished.append(symbol)
            if isinstance(data, Exception):
                raise data
            return data
        except asyncio.CancelledError:
            self.cancelled.append(symbol)
            raise

    async def duplicate(self, query):
        return await self.api.fetch(self.url(query["symbol"]))

    @staticmethod
    def url(symbol):
        return f"{BASE}?symbol={symbol}&interval=1h&limit=3"

    def refresh(self, pairs, **kwargs):
        async def gather():
            return await asyncio.gather(*(self.api.fetch(self.url(pair.split("/")[0]+"USDT"))
                                          for pair, _, _ in pairs))
        return asyncio.run(gather())


class PublicCandleHedge(TestCase):
    def fixture(self, responses):
        f = CandleRefreshFixture(responses)
        with patch.dict(sys.modules, {"freqtrade.enums":SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}):
            self.assertTrue(install_public_candle_hedge(f.exchange, PAIRS, 60, clock_ms=lambda:f.clock, delay=.02))
        return f

    def test_budget_is_shared_across_peers_and_retries_at_same_boundary(self):
        f = self.fixture(lambda _, n:(.09 if n==0 else 0,candles()))
        peers=[(p,"1h",FUTURES)for p in PAIRS]
        self.assertEqual(f.exchange.refresh_latest_ohlcv(peers), [candles()]*4)
        self.assertEqual(len(f.calls),7)
        self.assertEqual(len(f.cancelled),3)
        self.assertEqual(f.exchange.refresh_latest_ohlcv(peers), [candles()]*4)
        self.assertEqual(len(f.calls),11)

    def test_wrong_boundary_bad_tail_and_nonfinite_data_wait_for_original(self):
        pair=[(PAIRS[0],"1h",FUTURES)]
        bad_prices=candles()
        bad_prices[-1][4]="NaN"
        for bad in (candles(BOUNDARY-HOUR),candles(BOUNDARY+HOUR),bad_prices):
            with self.subTest(bad=bad[-1]):
                f=self.fixture(lambda _,n:(.07,candles())if n==0 else (0,bad))
                self.assertEqual(f.exchange.refresh_latest_ohlcv(pair),[candles()])
                self.assertEqual(f.finished,["BTCUSDT","BTCUSDT"])
                self.assertEqual(f.cancelled,[])

    def test_non_default_queries_and_early_primary_error_do_not_duplicate(self):
        pair=[(PAIRS[0],"1h",FUTURES)]
        for kwargs in ({"since_ms":1},{"drop_incomplete":False},{"cache":False}):
            with self.subTest(kwargs=kwargs):
                f=self.fixture(lambda _,n:(.03,candles()))
                self.assertEqual(f.exchange.refresh_latest_ohlcv(pair,**kwargs),[candles()])
                self.assertEqual(f.calls,["BTCUSDT"])
        f=self.fixture(lambda _,n:(.005,RuntimeError("original read error")))
        with self.assertRaisesRegex(RuntimeError,"original read error"):
            f.exchange.refresh_latest_ohlcv(pair)
        self.assertEqual(f.calls,["BTCUSDT"])

    def test_unsupported_optional_startup_does_not_change_original_methods(self):
        f = CandleRefreshFixture(lambda _, n:(0,candles()))
        for config, account, version in (
            ({}, {"signal_ttl_seconds": 60}, "4.5.94"),
            ({"timeframe": "1h"}, {}, "4.5.94"),
            ({"timeframe": "1h"}, {"signal_ttl_seconds": 60}, "4.5.95"),
        ):
            with self.subTest(config=config, account=account, version=version):
                with patch.dict(sys.modules, {"ccxt": SimpleNamespace(__version__=version)}):
                    self.assertFalse(maybe_install_public_candle_hedge(
                        f.exchange, config, PAIRS, SimpleNamespace(account=SimpleNamespace(cfg=account)),
                        "binance", "2026.11"))
                self.assertEqual(f.exchange.refresh_latest_ohlcv, f.refresh)
                self.assertEqual(f.api.fetch, f.fetch)

    def test_read_or_validation_exception_keeps_primary(self):
        pair = [(PAIRS[0], "1h", FUTURES)]
        f = self.fixture(lambda _, n:(.07,candles()) if n==0 else (0,candles(BOUNDARY-HOUR)))
        with patch.object(f.exchange, "_candle_is_final", side_effect=RuntimeError("optional check")):
            self.assertEqual(f.exchange.refresh_latest_ohlcv(pair), [candles()])
        self.assertEqual(f.cancelled, [])
