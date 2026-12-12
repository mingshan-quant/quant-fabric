from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
import asyncio
import json
import sys

from executor.freqtrade_bootstrap import CLOSED_FLOW_STRATEGY, bind_closed_flow, signed_rule_history_requirements, history_prefetch_status
from executor.account_native_ordinary import merge_closed_candle_pages, ClosedHistoryPrefetch
from executor.daily_probe_ctl import Blocked


HOUR = 3_600_000
BOUNDARY = 216 * HOUR
PAIRS = ("BTC/USDT:USDT", "ETH/USDT:USDT")
FUTURES = "futures"


def raw_bars(close, quote, buyer):
    return [[opened, "1", "10", "1", str(close), "1", opened + HOUR - 1, str(quote), 1, "1", str(buyer)]
            for opened in range(BOUNDARY - 96 * HOUR, BOUNDARY + HOUR, HOUR)]


class Fixture:
    def __init__(self):
        self.clock = BOUNDARY + 2000
        self.raw = {pair: raw_bars(2 + i, 30 + i, 7 + i) for i, pair in enumerate(PAIRS)}
        self.cached = dict(zip(PAIRS, (2, 3)))
        self.wire = {}
        self.api = SimpleNamespace(
            markets={pair: {"symbol": pair, "id": pair.split("/")[0] + "USDT",
                            "linear": True, "swap": True, "settle": "USDT"}
                     for pair in PAIRS},
            parse_ohlcvs=self.parse,
        )
        self.exchange = SimpleNamespace(_api_async=self.api, _async_get_candle_history=self.history,
                                        klines=self.klines, _process_ohlcv_df=self.process,
                                        _candle_is_final=self.candle_is_final)
        self.bot = SimpleNamespace(strategy=SimpleNamespace(bind_closed_market=self.attach, process_only_new_candles=False), exchange=self.exchange)
        self.binding = {"strategy_class": CLOSED_FLOW_STRATEGY, "pairs": PAIRS,
                        "account_gate_scope": {"signal_ttl_seconds": 60}}
        self.config = {"timeframe": "1h", "exchange": {"name": "binance"}}
        self.history_error = None
        self.older = {}
        self.older_delay = 0
        self.older_error = None

    def attach(self, view):
        self.view = view

    def bind(self, engine_version="2026.11", ccxt_version="4.5.94", *, rule_inputs=False,
             history_prefetch=None):
        modules = {"ccxt": SimpleNamespace(__version__=ccxt_version),
                   "freqtrade.enums": SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            return bind_closed_flow(self.bot, self.binding, self.config, engine_version,
                                    clock_ms=lambda: self.clock, rule_inputs=rule_inputs,
                                    history_prefetch=history_prefetch)

    def prefetch(self, older, *, pin='a'*64, fetch=None):
        self.clock = BOUNDARY-2000
        markets = {pair:value['id'] for pair,value in self.api.markets.items()}
        bank = ClosedHistoryPrefetch(markets,60,lambda:self.clock,lambda:(pin,{PAIRS[0]:96}),
                                     fetch=fetch or (lambda symbol,since,limit:older))
        bank.collect(BOUNDARY)
        self.clock = BOUNDARY+2000
        return bank

    @staticmethod
    def parse(raw, market, timeframe, since, limit, tail):
        return [[row[0], *map(float, row[1:6])] for row in raw]

    def klines(self, candle_key, *, copy):
        pair, _, _ = candle_key
        cached = self.cached.get(pair)
        if cached is None:
            return SimpleNamespace(empty=True)
        opened = datetime.fromtimestamp((BOUNDARY - HOUR) / 1000, timezone.utc)
        return SimpleNamespace(empty=False, iloc=[{"date": opened, "close": cached}])

    def candle_is_final(self, tail, timeframe, boundary, fetch_start_ms):
        return tail != boundary - HOUR or fetch_start_ms >= boundary + 10_000

    def process(self, pair, timeframe, kind, ticks, cache, drop_incomplete, fetch_start_ms):
        return ticks

    async def fetch(self, pair, timeframe, kind, since_ms=None, *, cache=True):
        arrived = await self.exchange._async_get_candle_history(pair, timeframe, kind, since_ms)
        self.exchange._process_ohlcv_df(pair, timeframe, kind, arrived[3], cache, arrived[4], self.clock)
        return arrived

    async def history(self, pair, timeframe, kind, since_ms):
        await asyncio.sleep(0)
        if since_ms is not None and self.older_delay:
            await asyncio.sleep(self.older_delay)
        if since_ms is not None and self.older_error:
            raise self.older_error
        raw = self.older.get(pair, self.raw[pair]) if since_ms is not None else self.raw[pair]
        limit = self.exchange.ohlcv_candle_limit(timeframe,kind) if hasattr(self.exchange,'ohlcv_candle_limit') else None
        native = self.api.parse_ohlcvs(raw, self.api.markets[pair], timeframe, since_ms,limit)
        if self.history_error:
            raise self.history_error
        answer = pair, timeframe, kind, native, True
        self.wire[pair] = answer
        return answer


class ClosedFlowTests(IsolatedAsyncioTestCase):
    async def test_new_observer_loses_same_hour_candle_conflict(self):
        from executor.account_native_ordinary import _observe_closed_flow
        modules = {'freqtrade.enums': SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            f = Fixture(); f.clock = BOUNDARY + 10_000
            _, candle, _, _ = _observe_closed_flow(f.exchange, PAIRS, 60, lambda:f.clock, capture_candles=True)
            for pair in PAIRS: await f.fetch(pair, '1h', FUTURES)
            self.assertIsNotNone(candle(BOUNDARY))
            f.raw[PAIRS[0]][-2][4] = '4'
            await f.fetch(PAIRS[0], '1h', FUTURES)
            self.assertIsNone(candle(BOUNDARY))
            g = Fixture(); g.clock = f.clock
            _, restarted, _, _ = _observe_closed_flow(g.exchange, PAIRS, 60, lambda:g.clock, capture_candles=True)
            for pair in PAIRS: await g.fetch(pair, '1h', FUTURES)
            self.assertIsNotNone(restarted(BOUNDARY))
            self.assertIsNone(candle(BOUNDARY))

    async def test_shared_panel_rejects_wrong_matching_parse_independently(self):
        from executor.account_native_ordinary import _observe_closed_flow
        f = Fixture(); f.clock = BOUNDARY + 10_000
        async def twice(pair, timeframe, kind, since):
            first = f.api.parse_ohlcvs(f.raw[pair], f.api.markets[pair], timeframe, since, 100)
            second = [list(row) for row in f.raw[pair]]
            for row in second: row[7] = '999'
            f.api.parse_ohlcvs(second, f.api.markets[pair], timeframe, since, 100)
            return pair, timeframe, kind, first, True
        f.exchange._async_get_candle_history = twice
        modules = {'freqtrade.enums': SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            _, _, panel, _ = _observe_closed_flow(f.exchange, PAIRS, 60, lambda:f.clock, capture_candles=True)
            for pair in PAIRS: await f.fetch(pair, '1h', FUTURES)
            self.assertIsNone(panel(BOUNDARY))

    async def test_missing_parse_quarantines_previous_witness(self):
        from executor.account_native_ordinary import _observe_closed_flow
        f = Fixture(); f.clock = BOUNDARY + 10_000
        async def maybe_parse(pair, timeframe, kind, since):
            if missing[0] and pair == PAIRS[0]:
                ticks = Fixture.parse(f.raw[pair], f.api.markets[pair], timeframe, since, 100, False)
            else:
                ticks = f.api.parse_ohlcvs(f.raw[pair], f.api.markets[pair], timeframe, since, 100)
            return pair, timeframe, kind, ticks, True
        missing = [False]; f.exchange._async_get_candle_history = maybe_parse
        modules = {'freqtrade.enums': SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            flow, candle, panel, _ = _observe_closed_flow(f.exchange, PAIRS, 60, lambda:f.clock, capture_candles=True)
            for pair in PAIRS: await f.fetch(pair, '1h', FUTURES)
            self.assertIsNotNone(panel(BOUNDARY))
            missing[0] = True
            result = await f.fetch(PAIRS[0], '1h', FUTURES)
            self.assertEqual(result[3][-2][4], 2.0)
            self.assertIsNone(flow(BOUNDARY)); self.assertIsNone(candle(BOUNDARY)); self.assertIsNone(panel(BOUNDARY))
            missing[0] = False
            await f.fetch(PAIRS[0], '1h', FUTURES)
            self.assertIsNone(panel(BOUNDARY))

    async def test_shared_identity_quarantines_prior_and_accepts_last_parse(self):
        from executor.account_native_ordinary import _observe_closed_flow
        modules = {'freqtrade.enums': SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            f = Fixture(); f.clock = BOUNDARY + 10_000
            flow, candle, panel, _ = _observe_closed_flow(f.exchange, PAIRS, 60, lambda:f.clock,
                                                           capture_candles=True)
            for pair in PAIRS: await f.fetch(pair, '1h', FUTURES)
            self.assertIsNotNone(panel(BOUNDARY))
            original_parse = f.api.parse_ohlcvs
            def double_parse(raw, market, timeframe, since, limit, tail=False):
                first = original_parse(raw, market, timeframe, since, limit, tail)
                original_parse(raw, market, timeframe, since, limit, tail)
                return first
            f.api.parse_ohlcvs = double_parse
            await f.fetch(PAIRS[0], '1h', FUTURES)
            self.assertIsNone(flow(BOUNDARY)); self.assertIsNone(candle(BOUNDARY)); self.assertIsNone(panel(BOUNDARY))

            g = Fixture(); g.clock = BOUNDARY + 10_000
            async def last(pair, timeframe, kind, since):
                g.api.parse_ohlcvs(g.raw[pair], g.api.markets[pair], timeframe, since, 100)
                result = g.api.parse_ohlcvs(g.raw[pair], g.api.markets[pair], timeframe, since, 100)
                return pair, timeframe, kind, result, True
            g.exchange._async_get_candle_history = last
            flow2, candle2, panel2, _ = _observe_closed_flow(g.exchange, PAIRS, 60, lambda:g.clock,
                                                              capture_candles=True)
            for pair in PAIRS: await g.fetch(pair, '1h', FUTURES)
            self.assertIsNotNone(flow2(BOUNDARY)); self.assertIsNotNone(candle2(BOUNDARY))
            self.assertIsNotNone(panel2(BOUNDARY))

    async def test_shared_witness_rejects_wrong_matching_parse(self):
        from executor.account_native_ordinary import _observe_closed_flow
        for capture in (False, True):
            f = Fixture(); f.clock = BOUNDARY + 10_000
            async def twice(pair, timeframe, kind, since):
                first = f.api.parse_ohlcvs(f.raw[pair], f.api.markets[pair], timeframe, since, 100)
                second = [list(row) for row in f.raw[pair]]
                for row in second: row[7] = '999'
                f.api.parse_ohlcvs(second, f.api.markets[pair], timeframe, since, 100)
                return pair, timeframe, kind, first, True
            f.exchange._async_get_candle_history = twice
            modules = {'freqtrade.enums': SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
            with self.subTest(capture=capture), patch.dict(sys.modules, modules):
                flow, candle, panel, _ = _observe_closed_flow(f.exchange, PAIRS, 60, lambda:f.clock,
                                                               capture_candles=capture)
                for pair in PAIRS:
                    result = await f.fetch(pair, '1h', FUTURES)
                    self.assertEqual(result[3][-2][4], f.cached[pair])
                self.assertIsNone(flow(BOUNDARY))
                if capture:
                    self.assertIsNone(candle(BOUNDARY))
                    self.assertIsNone(panel(BOUNDARY))

    async def test_legacy_rejects_second_parse_for_different_response(self):
        from executor.account_native_ordinary import _observe_closed_flow
        f = Fixture(); f.clock = BOUNDARY + 10_000
        f.exchange.ohlcv_candle_limit = lambda *args: 100
        async def twice(pair, timeframe, kind, since):
            first = f.api.parse_ohlcvs(f.raw[pair], f.api.markets[pair], timeframe, since, 100)
            second = [list(row) for row in f.raw[pair]]
            for row in second:
                row[7] = '999'
            f.api.parse_ohlcvs(second, f.api.markets[pair], timeframe, since, 100)
            return pair, timeframe, kind, first, True
        f.exchange._async_get_candle_history = twice
        modules = {'freqtrade.enums': SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            _, candle, _, _ = _observe_closed_flow(f.exchange, PAIRS, 60, lambda:f.clock,
                                                    capture_candles=True, legacy_limit=60)
            result = await f.fetch(PAIRS[0], '1h', FUTURES)
            self.assertEqual(result[3][-2][4], 2.0)
            self.assertIsNone(candle.legacy(BOUNDARY, [PAIRS[0]]))

    async def test_legacy_witness_requires_sdk_finality_and_keeps_longest_per_pair(self):
        from executor.account_native_ordinary import _observe_closed_flow
        f = Fixture()
        f.exchange.ohlcv_candle_limit = lambda *args:100
        modules = {'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            _, candle, _, _ = _observe_closed_flow(f.exchange,PAIRS,60,lambda:f.clock,
                                                    capture_candles=True,legacy_limit=60)
            await f.fetch(PAIRS[0],'1h',FUTURES)
            self.assertIsNone(candle.legacy(BOUNDARY,[PAIRS[0]]))
            f.clock = BOUNDARY+10_000
            original = {p:[list(r) for r in f.raw[p]] for p in PAIRS}
            f.raw[PAIRS[0]] = original[PAIRS[0]][:-1]  # 60 closed, no forming tail.
            f.raw[PAIRS[1]] = original[PAIRS[1]][-40:]  # Short unrelated peer.
            await f.fetch(PAIRS[0],'1h',FUTURES)
            await f.fetch(PAIRS[1],'1h',FUTURES)
            one = candle.legacy(BOUNDARY,[PAIRS[0]])
            self.assertEqual(len(one['prices'][PAIRS[0]]),60)
            self.assertEqual(len(one['panels'][PAIRS[0]]),60)
            self.assertIsNone(candle.legacy(BOUNDARY,list(PAIRS)))
            f.raw[PAIRS[0]] = original[PAIRS[0]]  # Later 59 closed cannot shorten prior 60.
            await f.fetch(PAIRS[0],'1h',FUTURES)
            self.assertEqual(len(candle.legacy(BOUNDARY,[PAIRS[0]])['prices'][PAIRS[0]]),60)
            f.raw[PAIRS[0]][-2][4] = '4'
            await f.fetch(PAIRS[0],'1h',FUTURES)
            self.assertIsNone(candle.legacy(BOUNDARY,[PAIRS[0]]))
            self.assertIsNone(candle.legacy(BOUNDARY,[PAIRS[1]]))
            self.assertIsNone(candle.legacy(BOUNDARY+HOUR,[PAIRS[1]]))
            f.clock = BOUNDARY+60_000
            self.assertIsNone(candle.legacy(BOUNDARY,[PAIRS[1]]))

    async def test_legacy_finality_error_does_not_break_native_witness(self):
        from executor.account_native_ordinary import _observe_closed_flow
        f = Fixture();f.clock=BOUNDARY+10_000
        f.exchange.ohlcv_candle_limit = lambda *args:100
        def fail(*args):raise OSError('proof unavailable')
        f.exchange._candle_is_final=fail
        modules = {'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            _, candle, _, _ = _observe_closed_flow(f.exchange,PAIRS,60,lambda:f.clock,
                                                    capture_candles=True,legacy_limit=60)
            await f.fetch(PAIRS[0],'1h',FUTURES)
            await f.fetch(PAIRS[1],'1h',FUTURES)
            self.assertIsNotNone(candle(BOUNDARY))
            self.assertIsNone(candle.legacy(BOUNDARY,[PAIRS[0]]))

    async def test_legacy_rejects_mismatched_limit_invalid_scope_and_deadline_race(self):
        from executor.account_native_ordinary import _observe_closed_flow
        modules = {'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            f = Fixture();f.clock=BOUNDARY+10_000;f.exchange.ohlcv_candle_limit=lambda *args:59
            _,candle,_,_=_observe_closed_flow(f.exchange,PAIRS,60,lambda:f.clock,capture_candles=True,legacy_limit=60)
            await f.fetch(PAIRS[0],'1h',FUTURES);await f.fetch(PAIRS[1],'1h',FUTURES)
            self.assertIsNotNone(candle(BOUNDARY))
            self.assertIsNone(candle.legacy(BOUNDARY,[PAIRS[0]]))
            g = Fixture();g.clock=BOUNDARY+10_000;g.exchange.ohlcv_candle_limit=lambda *args:100
            times=[g.clock]
            def clock():return times.pop(0) if len(times)>1 else times[0]
            _,proof,_,_=_observe_closed_flow(g.exchange,PAIRS,60,clock,capture_candles=True,legacy_limit=60)
            await g.fetch(PAIRS[0],'1h',FUTURES);await g.fetch(PAIRS[1],'1h',FUTURES)
            self.assertIsNotNone(proof.legacy(BOUNDARY,[PAIRS[0]]))
            self.assertIsNone(proof.legacy(BOUNDARY,[['unhashable']]))
            self.assertIsNone(proof.legacy(BOUNDARY,['UNKNOWN']))
            times[:]=[BOUNDARY+10_000,BOUNDARY+60_000]
            self.assertIsNone(proof.legacy(BOUNDARY,[PAIRS[0]]))
            q = Fixture();q.clock=BOUNDARY+10_000;q.exchange.ohlcv_candle_limit=lambda *args:100
            base_parse=q.api.parse_ohlcvs
            q.api.parse_ohlcvs=lambda raw,*args,**kwargs:base_parse(raw,*args,**kwargs)[1:]
            _,mismatch,_,_=_observe_closed_flow(q.exchange,PAIRS,60,lambda:q.clock,capture_candles=True,legacy_limit=60)
            await q.fetch(PAIRS[0],'1h',FUTURES);await q.fetch(PAIRS[1],'1h',FUTURES)
            self.assertIsNotNone(mismatch(BOUNDARY))
            self.assertIsNone(mismatch.legacy(BOUNDARY,[PAIRS[0]]))

    async def test_legacy_binds_parsed_request_limit_and_preserves_native_feed(self):
        from executor.account_native_ordinary import _observe_closed_flow
        modules = {'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules, modules):
            f=Fixture();f.clock=BOUNDARY+10_000;limits=[100]
            f.exchange.ohlcv_candle_limit=lambda *args:limits[0]
            _,candles,_,_=_observe_closed_flow(f.exchange,PAIRS,60,lambda:f.clock,capture_candles=True,legacy_limit=60)
            response=await f.exchange._async_get_candle_history(PAIRS[0],'1h',FUTURES,None)
            limits[0]=99  # Both 97 rows fit, but the actual parse used 100.
            f.exchange._process_ohlcv_df(PAIRS[0],'1h',FUTURES,response[3],True,response[4],f.clock)
            await f.fetch(PAIRS[1],'1h',FUTURES)
            self.assertIsNotNone(candles(BOUNDARY))
            self.assertIsNone(candles.legacy(BOUNDARY,[PAIRS[0]]))
            self.assertIsNotNone(candles.legacy(BOUNDARY,[PAIRS[1]]))
            q=Fixture();q.clock=BOUNDARY+10_000;q.exchange.ohlcv_candle_limit=lambda *args:100
            async def missing_limit(pair,timeframe,kind,since):
                ticks=q.api.parse_ohlcvs(q.raw[pair],q.api.markets[pair],timeframe,since,None)
                return pair,timeframe,kind,ticks,True
            q.exchange._async_get_candle_history=missing_limit
            _,proof,_,_=_observe_closed_flow(q.exchange,PAIRS,60,lambda:q.clock,capture_candles=True,legacy_limit=60)
            await q.fetch(PAIRS[0],'1h',FUTURES);await q.fetch(PAIRS[1],'1h',FUTURES)
            self.assertIsNotNone(proof(BOUNDARY))
            self.assertIsNone(proof.legacy(BOUNDARY,[PAIRS[0]]))

    async def test_prefetch_status_failure_does_not_escape_into_native_loop(self):
        self.assertIsNone(history_prefetch_status(SimpleNamespace()))
        def fail():
            raise OSError('unavailable')
        bot = SimpleNamespace(_qf_closed_history_prefetch=SimpleNamespace(status=fail))
        self.assertEqual(history_prefetch_status(bot), {'state':'STATUS_UNAVAILABLE'})

    async def test_real_binding_exposes_the_created_prefetch_instance(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        f = Fixture()
        f.exchange.ohlcv_candle_limit = lambda *args:60
        modules = {'ccxt':SimpleNamespace(__version__='4.5.94'),
                   'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with TemporaryDirectory() as directory, patch.dict(sys.modules, modules):
            bind_closed_flow(f.bot, f.binding, f.config, '2026.11', clock_ms=lambda:f.clock,
                rule_inputs=True, history_plan=lambda:('a'*64,{PAIRS[0]:96}),
                history_state_dir=str(Path(directory).resolve()))
            bank = f.bot._qf_closed_history_prefetch
            try:
                self.assertIsInstance(bank, ClosedHistoryPrefetch)
                self.assertEqual(bank.state_dir, Path(directory).resolve())
                self.assertEqual(history_prefetch_status(f.bot), {'state':'CLEAR'})
            finally:
                bank.stop()
                bank._thread.join(timeout=3)
                self.assertFalse(bank._thread.is_alive())

    async def test_prefetch_status_does_not_block_on_fifo_or_follow_symlink(self):
        import os
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory
        program = '''import json, sys
from executor.account_native_ordinary import ClosedHistoryPrefetch
root = sys.argv[1]
bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'},60,lambda:1,
    lambda:('a'*64,{'BTC/USDT':96}),state_dir=root)
print(json.dumps(bank.status()))
'''
        for kind in ('fifo','symlink'):
            with self.subTest(kind=kind), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                marker = root/'closed_history_uncertain.json'
                if kind == 'fifo':
                    os.mkfifo(marker)
                else:
                    marker.symlink_to(root/'absent')
                child = subprocess.run([sys.executable,'-c',program,str(root)],
                    capture_output=True,text=True,timeout=3)
                self.assertEqual(child.returncode,0)
                self.assertEqual(json.loads(child.stdout), {'state':'STATUS_UNAVAILABLE'})

    async def test_prefetch_status_reports_unknown_and_bad_state_without_requests(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            calls = []
            bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'},60,lambda:BOUNDARY-2000,
                lambda:('a'*64,{'BTC/USDT':96}),state_dir=str(root),
                fetch=lambda *args:calls.append(args))
            self.assertEqual(bank.status(), {'state':'CLEAR'})
            intent = bank._begin_uncertain('BTC/USDT',BOUNDARY,'a'*64,96,BOUNDARY-97*HOUR)
            self.assertEqual(bank.status(), {'state':'UNKNOWN_PENDING','pair':'BTC/USDT',
                'boundary':BOUNDARY,'request_id':intent['request_id']})
            self.assertEqual(calls, [])
            self.assertTrue(bank._finish_uncertain(intent))
            guard = root/'closed_history_rate_guard.json'
            guard.write_text(json.dumps({'status':429,'until_ms':BOUNDARY+HOUR}))
            self.assertEqual(bank.status(), {'state':'RATE_LIMITED','status':429,'until_ms':BOUNDARY+HOUR})
            guard.write_text('corrupt')
            self.assertEqual(bank.status(), {'state':'STATUS_UNAVAILABLE'})
            guard.write_text('null')
            self.assertEqual(bank.status(), {'state':'STATUS_UNAVAILABLE'})
            (root/'closed_history_uncertain.json').write_text('corrupt')
            self.assertEqual(bank.status(), {'state':'STATUS_UNAVAILABLE'})
            self.assertEqual(calls, [])

    async def test_history_requirements_only_follow_verified_active_literal_rules(self):
        from pathlib import Path
        now = datetime(2026,12,4,tzinfo=timezone.utc)
        def member(package, name, pairs, expires):
            return {'package_sha256':package,'strategy_class':name,'pairs':pairs,'timeframe':'1h',
                    'source_at':(now-timedelta(hours=1)).isoformat(),'expires_at':expires.isoformat()}
        first = member('a'*64,'LongRule',[PAIRS[0]],now+timedelta(hours=1))
        expired = member('b'*64,'OldRule',[PAIRS[1]],now-timedelta(seconds=1))
        dynamic = member('c'*64,'Dynamic',[PAIRS[1]],now+timedelta(hours=1))
        future = member('d'*64,'NewRule',[PAIRS[1]],now+timedelta(hours=1))
        future['source_at'] = (now+timedelta(seconds=10)).isoformat()
        files = {'LongRule':b'class LongRule:\n    startup_candle_count = 674\n',
                 'OldRule':b'class OldRule:\n    startup_candle_count = 800\n',
                 'Dynamic':b'class Dynamic:\n    startup_candle_count = 100 + 100\n',
                 'NewRule':b'class NewRule:\n    startup_candle_count: int = 900\n'}
        clock = [now]
        account = SimpleNamespace(clock=lambda:clock[0],guard=SimpleNamespace(control=Path('/control/gate')),
            owner=0,binding={'pairs':PAIRS},
            _read_rule_revision=lambda *args:{'rules':[first,expired,dynamic,future]},
            verified_rule_members=lambda selected:((item,{'strategy.py':files[item['strategy_class']]})
                                                    for item in selected))
        control = {'live_rule_revision_sha256':'a'*64}
        with patch('executor.account_native_client.read_fixed',return_value=control), \
             patch('executor.account_native_client.check_entry_control'):
            requirements = signed_rule_history_requirements(SimpleNamespace(account=account))
            self.assertEqual(requirements(),{PAIRS[0]:675})
            self.assertEqual(requirements(),{PAIRS[0]:675})
            clock[0] += timedelta(seconds=11)
            self.assertEqual(requirements(),{PAIRS[0]:675,PAIRS[1]:901})

    async def test_history_requirements_use_only_bound_worker_warmup_evidence(self):
        from pathlib import Path
        from executor.account_native_client import h
        now = datetime(2026,12,4,tzinfo=timezone.utc)
        run, writer, revision = 'live-'+'d'*32, 'e'*64, 'f'*64
        source = {'package_sha256':'a'*64,'strategy_class':'Dynamic','pairs':[PAIRS[0]],'timeframe':'1h',
                  'source_at':(now-timedelta(hours=1)).isoformat(),'expires_at':(now+timedelta(hours=1)).isoformat(),
                  'strategy_sha256':'1'*64,'params_sha256':'2'*64,'config_fragment_sha256':'3'*64}
        account = SimpleNamespace(clock=lambda:now,guard=SimpleNamespace(control=Path('/control/gate'),
                                  state=Path('/state')),owner=0,
            binding={'pairs':PAIRS,'run_id':run,'package_sha256':writer},
            _read_rule_revision=lambda *args:{'rules':[source]},
            verified_rule_members=lambda selected:((item,{'strategy.py':b'class Dynamic:\n    startup_candle_count = 100 + 100\n'})
                                                    for item in selected))
        control = {'live_rule_revision_sha256':revision}
        rule = {'package_sha256':source['package_sha256'],'source_sha256':source['strategy_sha256'],
                'params_sha256':source['params_sha256'],'config_sha256':source['config_fragment_sha256'],
                'data_unavailable':'CANDLE_HISTORY_UNAVAILABLE',
                'unavailable_evidence':{'rows':100,'startup_candle_count':200,'market_sha256':'4'*64}}
        prior = {'run_id':run,'writer_package_sha256':writer,'revision_sha256':revision,'rules':[rule]}
        prior['decision_sha256'] = h(prior)
        def read(path,*args):
            return control if path == account.guard.control else prior
        with patch('executor.account_native_client.read_fixed',side_effect=read), \
             patch('executor.account_native_client.check_entry_control'):
            requirements = signed_rule_history_requirements(SimpleNamespace(account=account))
            self.assertEqual(requirements(),{PAIRS[0]:201})
            rule.pop('data_unavailable')
            rule.pop('unavailable_evidence')
            rule.update(used_extended_history=True, frozen_market_rows=201)
            prior['decision_sha256'] = h({k:v for k,v in prior.items() if k != 'decision_sha256'})
            after_success = signed_rule_history_requirements(SimpleNamespace(account=account))
            self.assertEqual(after_success(),{PAIRS[0]:201})
            rule['source_sha256'] = '0'*64
            prior['decision_sha256'] = h({k:v for k,v in prior.items() if k != 'decision_sha256'})
            wrong_source = signed_rule_history_requirements(SimpleNamespace(account=account))
            self.assertEqual(wrong_source(),{})
            rule['source_sha256'] = source['strategy_sha256']
            prior['decision_sha256'] = h({k:v for k,v in prior.items() if k != 'decision_sha256'})
            # Rebinding to another revision cannot borrow the earlier proof.
            control['live_rule_revision_sha256'] = '9'*64
            self.assertEqual(requirements(),{})

    async def test_long_history_is_optional_and_bound_to_native_cache_and_hour(self):
        f = Fixture()
        f.binding['strategy_class'] = 'OtherStrategy'
        full = f.raw[PAIRS[0]]
        bank = f.prefetch(full[:60])
        f.raw[PAIRS[0]] = full[40:]
        f.bind(rule_inputs=True, history_prefetch=bank)
        result = await f.fetch(PAIRS[0], '1h', FUTURES)
        await f.fetch(PAIRS[1], '1h', FUTURES)
        self.assertEqual(len(result[3]),57)  # The native page is unchanged.
        snapshot = f.bot._qf_closed_history_snapshot
        self.assertEqual(len(snapshot(BOUNDARY,'a'*64)[PAIRS[0]]),96)
        self.assertNotIn(PAIRS[1],snapshot(BOUNDARY,'a'*64))
        self.assertEqual(dict(snapshot(BOUNDARY,'b'*64)),{})
        self.assertEqual(len(f.bot._qf_closed_candle_snapshot(BOUNDARY)[PAIRS[0]]),56)
        f.clock = BOUNDARY+60_000
        self.assertIsNone(snapshot(BOUNDARY,'a'*64))

    async def test_prefetch_is_discarded_if_signed_revision_changes_during_fetch(self):
        f = Fixture()
        f.clock = BOUNDARY-2000
        pin = ['a'*64]
        markets = {pair:value['id'] for pair,value in f.api.markets.items()}
        def fetch(*args):
            pin[0] = 'b'*64
            return f.raw[PAIRS[0]][:60]
        bank = ClosedHistoryPrefetch(markets,60,lambda:f.clock,lambda:(pin[0],{PAIRS[0]:96}),fetch=fetch)
        bank.collect(BOUNDARY)
        self.assertIsNone(bank.get(PAIRS[0],BOUNDARY))

    async def test_late_restoration_uses_original_native_page_without_refetch(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        f = Fixture()
        older = f.raw[PAIRS[0]][:60]
        f.raw[PAIRS[0]] = f.raw[PAIRS[0]][40:]
        pin = 'a'*64
        enabled = [True]
        plan = lambda:(pin,{PAIRS[0]:96}) if enabled[0] else None
        with TemporaryDirectory() as directory:
            kw = dict(markets={PAIRS[0]:'BTCUSDT'},candle_limit=60,clock_ms=lambda:f.clock,
                      plan=plan,state_dir=str(Path(directory).resolve()))
            f.clock=BOUNDARY-2000
            ClosedHistoryPrefetch(**kw,fetch=lambda *args:older).collect(BOUNDARY)
            f.clock=BOUNDARY+2000
            enabled[0]=False
            restarted=ClosedHistoryPrefetch(**kw)
            restarted.restore(BOUNDARY)
            f.bind(rule_inputs=True,history_prefetch=restarted)
            await f.fetch(PAIRS[0],'1h',FUTURES)
            await f.fetch(PAIRS[1],'1h',FUTURES)
            self.assertNotIn(PAIRS[0],f.bot._qf_closed_history_snapshot(BOUNDARY,pin))
            enabled[0]=True
            restarted.restore(BOUNDARY)
            self.assertIn(PAIRS[0],f.bot._qf_closed_history_snapshot(BOUNDARY,pin))
            self.assertNotIn(PAIRS[0],f.bot._qf_closed_history_snapshot(BOUNDARY,'b'*64))

    async def test_prefetch_rate_rejection_stops_all_pairs_for_the_hour(self):
        from urllib.error import HTTPError
        for status in (403, 418, 429):
            with self.subTest(status=status):
                clock = [BOUNDARY-120_000]
                calls = []
                def reject(*args):
                    calls.append(args)
                    raise HTTPError('https://example.invalid', status, 'limited', {}, None)
                markets = {pair:pair.split('/')[0]+'USDT' for pair in PAIRS}
                bank = ClosedHistoryPrefetch(markets, 60, lambda:clock[0],
                    lambda:('a'*64, {pair:96 for pair in PAIRS}), fetch=reject)
                for offset in range(0,120_000,10_000):
                    clock[0] = BOUNDARY-120_000+offset
                    bank.collect(BOUNDARY)
                self.assertEqual(len(calls), 1)

    async def test_rate_guard_survives_restart_and_respects_retry_after(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from urllib.error import HTTPError
        clock = [BOUNDARY-2000]
        calls = []
        def reject(*args):
            calls.append(args)
            raise HTTPError('https://example.invalid',418,'limited',{'Retry-After':'7200'},None)
        with TemporaryDirectory() as directory:
            kwargs = dict(markets={PAIRS[0]:'BTCUSDT'}, candle_limit=60,
                          clock_ms=lambda:clock[0], plan=lambda:('a'*64,{PAIRS[0]:96}),
                          state_dir=str(Path(directory).resolve()), fetch=reject)
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
            self.assertEqual(len(calls),1)
            clock[0] = BOUNDARY+HOUR-2000
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+HOUR)
            self.assertEqual(len(calls),1)
            clock[0] = BOUNDARY+2*HOUR+1000
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+3*HOUR)
            self.assertEqual(len(calls),1)  # Outside the next prefetch window.
            clock[0] = BOUNDARY+3*HOUR-2000
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+3*HOUR)
            self.assertEqual(len(calls),2)

    async def test_rate_guard_without_ban_expiry_and_corruption_fail_closed(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from urllib.error import HTTPError
        clock = [BOUNDARY-2000]
        calls = []
        def reject(*args):
            calls.append(args)
            raise HTTPError('https://example.invalid',418,'limited',{},None)
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            kwargs = dict(markets={PAIRS[0]:'BTCUSDT'}, candle_limit=60,
                          clock_ms=lambda:clock[0], plan=lambda:('a'*64,{PAIRS[0]:96}),
                          state_dir=str(root), fetch=reject)
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
            clock[0] = BOUNDARY+24*HOUR-2000
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+24*HOUR)
            self.assertEqual(len(calls),1)
            # A delayed 429 from another instance must not shorten a prior ban.
            delayed = ClosedHistoryPrefetch(**kwargs)
            delayed._persist_rate_guard(BOUNDARY+24*HOUR,
                HTTPError('https://example.invalid',429,'limited',{'Retry-After':'1'},None))
            self.assertEqual(json.loads((root/'closed_history_rate_guard.json').read_text())['until_ms'],2**63-1)
            (root/'closed_history_rate_guard.json').write_text('broken')
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+24*HOUR)
            self.assertEqual(len(calls),1)

    async def test_prefetch_network_failure_does_not_retry_the_same_request(self):
        f = Fixture()
        f.clock = BOUNDARY-110_000
        calls = []
        def fail(*args):
            calls.append(args)
            raise TimeoutError()
        bank = ClosedHistoryPrefetch({PAIRS[0]:'BTCUSDT'}, 60, lambda:f.clock,
            lambda:('a'*64, {PAIRS[0]:96}), fetch=fail)
        for _ in range(10):
            bank.collect(BOUNDARY)
            f.clock += 10_000
        self.assertEqual(len(calls), 1)

    async def test_prefetch_unknown_request_blocks_other_pairs_across_restart(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            program = '''import os, sys
from executor.account_native_ordinary import ClosedHistoryPrefetch
root, boundary = sys.argv[1], int(sys.argv[2])
def fetch(*args):
    with open(os.path.join(root, 'wire'), 'a') as f:
        f.write('request\\n'); f.flush(); os.fsync(f.fileno())
    os._exit(17)
ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:boundary-2000,
    lambda:('a'*64, {'BTC/USDT':96}), state_dir=root, fetch=fetch).collect(boundary)
'''
            child = subprocess.run([sys.executable, '-c', program, root, str(BOUNDARY)])
            self.assertEqual(child.returncode, 17)
            calls = []
            clock = [BOUNDARY-2000]
            pairs = {'BTC/USDT':'BTCUSDT', 'ETH/USDT':'ETHUSDT'}
            def fetch(*args):
                calls.append(args)
                return [[1]]
            def bank(pair):
                return ClosedHistoryPrefetch(pairs, 60, lambda:clock[0],
                    lambda:('a'*64, {pair:96}), state_dir=root, fetch=fetch)
            bank('BTC/USDT').collect(BOUNDARY)
            self.assertEqual(calls, [])  # Unknown receipt stays unknown.
            bank('ETH/USDT').collect(BOUNDARY)
            self.assertEqual(len(calls), 0)
            clock[0] += HOUR
            bank('BTC/USDT').collect(BOUNDARY+HOUR)
            self.assertEqual(len(calls), 0)
            clock[0] -= HOUR
            bank('BTC/USDT').collect(BOUNDARY)
            self.assertEqual(len(calls), 0)
            self.assertEqual((Path(root)/'wire').read_text(), 'request\n')
            self.assertTrue((Path(root)/'closed_history_uncertain.json').exists())
            self.assertEqual(len(list(Path(root).glob('closed_history_attempt_*.json'))), 1)

    async def test_prefetch_recovers_exact_saved_page_after_process_crash(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            program = '''import os, sys
from executor.account_native_ordinary import ClosedHistoryPrefetch
from tests.test_native_closed_flow import raw_bars
root, boundary = sys.argv[1], int(sys.argv[2])
bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:boundary-2000,
    lambda:('a'*64, {'BTC/USDT':96}), state_dir=root,
    fetch=lambda *args:raw_bars(2,30,7)[:60])
bank._finish_uncertain = lambda intent:os._exit(17)
bank.collect(boundary)
'''
            child = subprocess.run([sys.executable, '-c', program, root, str(BOUNDARY)])
            self.assertEqual(child.returncode, 17)
            self.assertTrue((Path(root)/'closed_history_uncertain.json').exists())
            calls = []
            restarted = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:BOUNDARY-1000,
                lambda:('a'*64, {'BTC/USDT':96}), state_dir=root,
                fetch=lambda *args:(calls.append(args) or [[1]]))
            restarted.collect(BOUNDARY)
            self.assertEqual(calls, [])
            self.assertFalse((Path(root)/'closed_history_uncertain.json').exists())
            self.assertEqual(len(restarted.get('BTC/USDT', BOUNDARY)['raw']), 60)

    async def test_prefetch_crash_after_clear_restores_saved_page_before_boundary(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            program = '''import os, sys
from executor.account_native_ordinary import ClosedHistoryPrefetch
from tests.test_native_closed_flow import raw_bars
root, boundary = sys.argv[1], int(sys.argv[2])
bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:boundary-2000,
    lambda:('a'*64, {'BTC/USDT':96}), state_dir=root,
    fetch=lambda *args:raw_bars(2,30,7)[:60])
finish = bank._finish_uncertain
def after_clear(intent):
    if not finish(intent): os._exit(19)
    os._exit(17)
bank._finish_uncertain = after_clear
bank.collect(boundary)
'''
            child = subprocess.run([sys.executable, '-c', program, root, str(BOUNDARY)])
            self.assertEqual(child.returncode, 17)
            self.assertFalse((Path(root)/'closed_history_uncertain.json').exists())
            calls = []
            restarted = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:BOUNDARY-1000,
                lambda:('a'*64, {'BTC/USDT':96}), state_dir=root,
                fetch=lambda *args:(calls.append(args) or [[1]]))
            restarted.collect(BOUNDARY)
            self.assertEqual(calls, [])
            self.assertEqual(len(restarted.get('BTC/USDT', BOUNDARY)['raw']), 60)

    async def test_prefetch_recovery_rejects_mismatched_or_missing_original(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from executor.account_native_ordinary import h
        for case in ('wrong_id', 'wrong_revision', 'changed_page', 'missing_page'):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                calls = []
                kwargs = dict(markets={'BTC/USDT':'BTCUSDT'}, candle_limit=60,
                    clock_ms=lambda:BOUNDARY-2000, plan=lambda:('a'*64, {'BTC/USDT':96}),
                    state_dir=str(root), fetch=lambda *args:(calls.append(args) or raw_bars(2,30,7)[:60]))
                first = ClosedHistoryPrefetch(**kwargs)
                first._finish_uncertain = lambda intent:False
                first.collect(BOUNDARY)
                marker = root/'closed_history_uncertain.json'
                page = root/('closed_history_prefetch_'+h('BTC/USDT')+'.json')
                if case in ('wrong_id', 'wrong_revision'):
                    value = json.loads(marker.read_text())
                    value['request_id' if case == 'wrong_id' else 'revision_sha256'] = ('f'*32 if case == 'wrong_id' else 'b'*64)
                    marker.write_text(json.dumps(value))
                elif case == 'changed_page':
                    page.write_text(page.read_text()+' ')
                    value = json.loads(page.read_text())
                    value['raw'][0][5] = '100'
                    page.write_text(json.dumps(value))
                else:
                    page.unlink()
                resumed = ClosedHistoryPrefetch(**kwargs)
                resumed.collect(BOUNDARY)
                self.assertEqual(len(calls), 1)
                self.assertTrue(marker.exists())
                self.assertIsNone(resumed.get('BTC/USDT', BOUNDARY))

    async def test_same_boundary_old_page_does_not_satisfy_new_unknown_request(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            calls = []
            kwargs = dict(markets={'BTC/USDT':'BTCUSDT'}, candle_limit=60,
                clock_ms=lambda:BOUNDARY-1000, plan=lambda:('a'*64, {'BTC/USDT':96}),
                state_dir=str(root), fetch=lambda *args:(calls.append(args) or raw_bars(2,30,7)[:60]))
            first = ClosedHistoryPrefetch(**kwargs)
            first.collect(BOUNDARY)
            old_id = first.get('BTC/USDT',BOUNDARY)['request_id']
            # Isolated fault injection: preserve the old page but create a
            # distinct in-flight request for the same pair and boundary.
            intent = first._begin_uncertain('BTC/USDT',BOUNDARY,'a'*64,96,BOUNDARY-97*HOUR)
            self.assertNotEqual(old_id, intent['request_id'])
            resumed = ClosedHistoryPrefetch(**kwargs)
            resumed.collect(BOUNDARY)
            self.assertTrue((root/'closed_history_uncertain.json').exists())
            self.assertIsNone(resumed.get('BTC/USDT',BOUNDARY))
            self.assertEqual(len(calls), 1)

    async def test_completed_pair_restores_while_another_pair_is_unresolved_or_limited(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        program = '''import os, sys
from urllib.error import HTTPError
from executor.account_native_ordinary import ClosedHistoryPrefetch
from tests.test_native_closed_flow import raw_bars
root, boundary, mode = sys.argv[1], int(sys.argv[2]), sys.argv[3]
pairs = {'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
def fetch(symbol, *args):
    with open(os.path.join(root, 'wire'), 'a') as f:
        f.write(symbol+'\\n'); f.flush(); os.fsync(f.fileno())
    if symbol == 'BTCUSDT': return raw_bars(2,30,7)[:60]
    if mode == 'timeout': raise TimeoutError('unknown_response')
    raise HTTPError('https://example.invalid',429,'limited',{'Retry-After':'60'},None)
ClosedHistoryPrefetch(pairs,60,lambda:boundary-2000,
    lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=root,fetch=fetch).collect(boundary)
os._exit(17)
'''
        for failure in ('timeout', '429', 'bad_marker'):
            with self.subTest(failure=failure), TemporaryDirectory() as directory:
                root = str(Path(directory).resolve())
                child = subprocess.run([sys.executable,'-c',program,root,str(BOUNDARY),
                                        'timeout' if failure == 'bad_marker' else failure])
                self.assertEqual(child.returncode, 17)
                self.assertEqual((Path(root)/'wire').read_text().splitlines(), ['BTCUSDT','ETHUSDT'])
                if failure == 'bad_marker':
                    (Path(root)/'closed_history_uncertain.json').write_text('corrupt')
                clock, calls = [BOUNDARY-1000], []
                pairs = {'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol, *args):
                    calls.append(symbol)
                    return raw_bars(2,30,7)[:60]
                kwargs = dict(markets=pairs,candle_limit=60,clock_ms=lambda:clock[0],
                    plan=lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=root,fetch=fetch)
                resumed = ClosedHistoryPrefetch(**kwargs)
                resumed.collect(BOUNDARY)
                self.assertEqual(calls, [])
                if failure == 'bad_marker':
                    self.assertIsNone(resumed.get('BTC/USDT',BOUNDARY))
                else:
                    self.assertEqual(len(resumed.get('BTC/USDT',BOUNDARY)['raw']), 60)
                self.assertIsNone(resumed.get('ETH/USDT',BOUNDARY))

    async def test_expired_completed_page_resolves_but_is_not_exposed(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            clock = [BOUNDARY-2000]
            kwargs = dict(markets={'BTC/USDT':'BTCUSDT'},candle_limit=60,clock_ms=lambda:clock[0],
                plan=lambda:('a'*64,{'BTC/USDT':96}),state_dir=str(root),
                fetch=lambda *args:raw_bars(2,30,7)[:60])
            first = ClosedHistoryPrefetch(**kwargs)
            first._finish_uncertain = lambda intent:False
            first.collect(BOUNDARY)
            self.assertTrue((root/'closed_history_uncertain.json').exists())
            clock[0] = BOUNDARY+3*HOUR
            resumed = ClosedHistoryPrefetch(**kwargs)
            with resumed._request_lease() as acquired:
                self.assertTrue(acquired)
                resumed._recover_uncertain_page()
            self.assertFalse((root/'closed_history_uncertain.json').exists())
            self.assertIsNone(resumed.get('BTC/USDT',BOUNDARY))

    async def test_completed_old_revision_resolves_without_feeding_new_revision(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            common = dict(markets={'BTC/USDT':'BTCUSDT'}, candle_limit=60,
                clock_ms=lambda:BOUNDARY-2000, state_dir=str(root),
                fetch=lambda *args:raw_bars(2,30,7)[:60])
            original = ClosedHistoryPrefetch(**common, plan=lambda:('a'*64, {'BTC/USDT':96}))
            original._finish_uncertain = lambda intent:False
            original.collect(BOUNDARY)
            self.assertTrue((root/'closed_history_uncertain.json').exists())
            revised = ClosedHistoryPrefetch(**common, plan=lambda:('b'*64, {'BTC/USDT':96}))
            with revised._request_lease() as acquired:
                self.assertTrue(acquired)
                revised._recover_uncertain_page()
            self.assertFalse((root/'closed_history_uncertain.json').exists())
            self.assertIsNone(revised.get('BTC/USDT',BOUNDARY))

    async def test_prefetch_attempt_corruption_and_competing_instances_fail_closed(self):
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from executor.account_native_ordinary import h
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            calls = []
            clock = [BOUNDARY-2000]
            kwargs = dict(markets={'BTC/USDT':'BTCUSDT'}, candle_limit=60,
                clock_ms=lambda:clock[0], plan=lambda:('a'*64, {'BTC/USDT':96}),
                state_dir=str(root), fetch=lambda *args:(calls.append(args) or [[1]]))
            first, second = ClosedHistoryPrefetch(**kwargs), ClosedHistoryPrefetch(**kwargs)
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(lambda b:b.collect(BOUNDARY), (first, second)))
            self.assertEqual(len(calls), 1)
            path = root/('closed_history_attempt_'+h('BTC/USDT')+'.json')
            path.write_text('corrupt')
            clock[0] += HOUR
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+HOUR)
            self.assertEqual(len(calls), 1)
            with TemporaryDirectory() as other:
                kwargs['state_dir'] = str(Path(other).resolve())
                with patch('executor.account_native_ordinary.atomic_bytes', side_effect=OSError('full')):
                    ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+HOUR)
                self.assertEqual(len(calls), 1)

    async def test_prefetch_two_processes_share_attempt_lock(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            program = '''import os, sys, time
from executor.account_native_ordinary import ClosedHistoryPrefetch
root, boundary = sys.argv[1], int(sys.argv[2])
def fetch(*args):
    with open(os.path.join(root, 'wire'), 'a') as f:
        f.write('request\\n'); f.flush(); os.fsync(f.fileno())
    time.sleep(.2)
    return [[1]]
ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:boundary-2000,
    lambda:('a'*64, {'BTC/USDT':96}), state_dir=root, fetch=fetch).collect(boundary)
'''
            args = [sys.executable, '-c', program, root, str(BOUNDARY)]
            children = [subprocess.Popen(args) for _ in range(2)]
            self.assertEqual([child.wait(timeout=10) for child in children], [0, 0])
            self.assertEqual((Path(root)/'wire').read_text(), 'request\n')

    async def test_prefetch_lease_serializes_429_before_other_instance(self):
        import threading
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.error import HTTPError
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            clock = [BOUNDARY-2000]
            entered, release = threading.Event(), threading.Event()
            calls = []
            def limited(*args):
                calls.append('BTC')
                entered.set()
                if not release.wait(3):
                    raise RuntimeError('test_timeout')
                raise HTTPError('https://example.invalid', 429, 'limited', {'Retry-After':'60'}, None)
            def other(*args):
                calls.append('ETH')
                return [[1]]
            first = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:clock[0],
                lambda:('a'*64, {'BTC/USDT':96}), state_dir=root, fetch=limited)
            second = ClosedHistoryPrefetch({'ETH/USDT':'ETHUSDT'}, 60, lambda:clock[0],
                lambda:('a'*64, {'ETH/USDT':96}), state_dir=root, fetch=other)
            worker = threading.Thread(target=first.collect, args=(BOUNDARY,))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                second.collect(BOUNDARY)  # Lease held while first request is outstanding.
                self.assertEqual(calls, ['BTC'])
            finally:
                release.set()
                worker.join(3)
            self.assertFalse(worker.is_alive())
            second.collect(BOUNDARY)  # Lease released, but persisted 429 still applies.
            self.assertEqual(calls, ['BTC'])
            clock[0] += HOUR
            second.collect(BOUNDARY+HOUR)
            self.assertEqual(calls, ['BTC', 'ETH'])

    async def test_429_guard_write_failure_leaves_cross_process_uncertainty(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from urllib.error import HTTPError
        from executor import account_native_ordinary as module
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            calls = []
            def limited(*args):
                calls.append('BTC')
                raise HTTPError('https://example.invalid', 429, 'limited', {'Retry-After':'60'}, None)
            def success(*args):
                calls.append('ETH')
                return [[1]]
            first = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'}, 60, lambda:BOUNDARY-2000,
                lambda:('a'*64, {'BTC/USDT':96}), state_dir=root, fetch=limited)
            second = ClosedHistoryPrefetch({'ETH/USDT':'ETHUSDT'}, 60, lambda:BOUNDARY-2000,
                lambda:('a'*64, {'ETH/USDT':96}), state_dir=root, fetch=success)
            original = module.atomic_bytes
            def fail_guard(path, *args, **kwargs):
                if Path(path).name == 'closed_history_rate_guard.json':
                    raise OSError('simulated_full_disk')
                return original(path, *args, **kwargs)
            with patch.object(module, 'atomic_bytes', side_effect=fail_guard):
                first.collect(BOUNDARY)
            second.collect(BOUNDARY)
            self.assertEqual(calls, ['BTC'])
            self.assertTrue((Path(root)/'closed_history_uncertain.json').exists())

    async def test_completed_nonlimit_http_error_does_not_block_other_pairs(self):
        import io
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.error import HTTPError
        for status in (404,500):
            with self.subTest(status=status), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                calls = []
                pairs = {'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol,*args):
                    calls.append(symbol)
                    if symbol == 'BTCUSDT':
                        raise HTTPError('https://example.invalid',status,'completed',{'Content-Length':'2'},io.BytesIO(b'{}'))
                    return raw_bars(2,30,7)[:60]
                kwargs = dict(markets=pairs,candle_limit=60,clock_ms=lambda:BOUNDARY-2000,
                    plan=lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=str(root),fetch=fetch)
                ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
                self.assertEqual(calls,['BTCUSDT','ETHUSDT'])
                self.assertFalse((root/'closed_history_uncertain.json').exists())
                ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
                self.assertEqual(calls,['BTCUSDT','ETHUSDT'])

    async def test_declared_length_short_response_keeps_uncertainty(self):
        import io
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.error import HTTPError
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            calls = []
            pairs = {'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
            def fetch(symbol,*args):
                calls.append(symbol)
                raise HTTPError('https://example.invalid',500,'short',
                                {'Content-Length':'10'},io.BytesIO(b'{}'))
            bank = ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-2000,
                lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=str(root),fetch=fetch)
            bank.collect(BOUNDARY)
            self.assertEqual(calls,['BTCUSDT'])
            self.assertTrue((root/'closed_history_uncertain.json').exists())

    async def test_worker_support_size_and_source_identity(self):
        import hashlib, os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import executor.freqtrade_bootstrap as bootstrap
        ordinary='executor/account_native_ordinary.py'
        names={'executor/__init__.py','executor/daily_probe_ctl.py',
               'executor/daily_native_intents.py','executor/daily_native_bridge.py',
               'qf_daily_readonly_support.py','executor/account_native_client.py',ordinary}
        with TemporaryDirectory() as directory:
            root=Path(directory).resolve();support=root/'support';support.mkdir()
            manifest={}
            for name in names:
                path=support/name;path.parent.mkdir(parents=True,exist_ok=True)
                data=Path(bootstrap.__file__).with_name('account_native_ordinary.py').read_bytes() if name==ordinary else b'fixture'
                path.write_bytes(data);path.chmod(0o600);manifest[name]=hashlib.sha256(data).hexdigest()
            binding={'daily_support_sha256':manifest,'mode':'TEST',
                     'account_gate_scope':{'adapter_status':'LIVE_NATIVE_SHARED_BRIDGE_V1'}}
            def route(value):
                if value=='/input/qf_daily_support':return support
                if value=='/qf-live-net-worker.json':return root/'absent-overlay'
                return Path(value)
            with patch.object(bootstrap,'Path',side_effect=route), patch.object(bootstrap,'native_control_owner',return_value=os.geteuid()):
                bootstrap.native_support(binding)
                target=support/ordinary; target.write_bytes(b'x'*200001)
                manifest[ordinary]=hashlib.sha256(target.read_bytes()).hexdigest()
                with self.assertRaisesRegex(RuntimeError,'daily_support_source_changed'):bootstrap.native_support(binding)
                target.write_bytes(b'ok');manifest[ordinary]=hashlib.sha256(b'ok').hexdigest()
                other=support/'executor/account_native_client.py';other.write_bytes(b'x'*100001)
                manifest['executor/account_native_client.py']=hashlib.sha256(other.read_bytes()).hexdigest()
                with self.assertRaisesRegex(RuntimeError,'daily_support_source_changed'):bootstrap.native_support(binding)
                other.write_bytes(b'ok');manifest['executor/account_native_client.py']=hashlib.sha256(b'ok').hexdigest()
                manifest[ordinary]='0'*64
                with self.assertRaisesRegex(RuntimeError,'daily_support_source_changed'):bootstrap.native_support(binding)
                manifest[ordinary]=hashlib.sha256(b'ok').hexdigest()
                target.unlink();target.symlink_to(other)
                with self.assertRaisesRegex(RuntimeError,'daily_support_source_changed'):bootstrap.native_support(binding)
                target.unlink();os.link(other,target)
                with self.assertRaisesRegex(RuntimeError,'daily_support_source_changed'):bootstrap.native_support(binding)
        self.assertLessEqual(Path(bootstrap.__file__).stat().st_size,bootstrap.NATIVE_BOOTSTRAP_BYTES)

    async def test_framed_http_errors_recover_without_replaying(self):
        import threading, time, urllib.request
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from pathlib import Path
        from tempfile import TemporaryDirectory
        for case in ('chunked_complete','chunked_trailer','chunked_short','chunked_bad_terminal','chunked_bad_separator','chunked_bad_hex','chunked_missing_final','chunked_trailer_missing','chunked_max','chunked_oversize','ambiguous_te_cl','duplicate_te','http10_chunked','retry_complete','retry_chunked'):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                class Handler(BaseHTTPRequestHandler):
                    protocol_version = 'HTTP/1.1'
                    def do_GET(self):
                        if case == 'http10_chunked': self.protocol_version = 'HTTP/1.0'
                        self.send_response(503 if case.startswith('retry_') else 500)
                        self.send_header('Connection','close')
                        if case == 'retry_complete':
                            self.send_header('Content-Length','2')
                            self.send_header('retry-after','5')
                        else:
                            self.send_header('Transfer-Encoding','chunked')
                            if case == 'ambiguous_te_cl': self.send_header('Content-Length','2')
                            if case == 'duplicate_te': self.send_header('Transfer-Encoding','chunked')
                            if case == 'retry_chunked': self.send_header('Retry-After','5')
                        self.end_headers()
                        self.wfile.write(b'{}' if case == 'retry_complete' else
                            ({'chunked_complete':b'2\r\n{}\r\n0\r\n\r\n',
                              'chunked_trailer':b'2\r\n{}\r\n0\r\nX-Proof: yes\r\n\r\n',
                              'chunked_short':b'2\r\n{}\r\n',
                              'chunked_bad_terminal':b'2\r\n{}\r\n0',
                              'chunked_missing_final':b'2\r\n{}\r\n0\r\n',
                              'chunked_trailer_missing':b'2\r\n{}\r\n0\r\nX: y\r\n',
                              'chunked_bad_hex':b'+2\r\n{}\r\n0\r\n\r\n',
                              'chunked_max':b'10000\r\n'+b'x'*65536+b'\r\n0\r\n\r\n',
                              'chunked_oversize':b'10001\r\n',
                              'retry_chunked':b'2\r\n{}\r\n0\r\n\r\n',
                              'ambiguous_te_cl':b'2\r\n{}\r\n0\r\n\r\n',
                              'duplicate_te':b'2\r\n{}\r\n0\r\n\r\n',
                              'http10_chunked':b'2\r\n{}\r\n0\r\n\r\n',
                              'chunked_bad_separator':b'2\r\n{}XX0\r\n\r\n'}[case]))
                        self.close_connection = True
                    def log_message(self,*args): pass
                server = HTTPServer(('127.0.0.1',0),Handler)
                thread = threading.Thread(target=server.serve_forever,kwargs={'poll_interval':0.01},daemon=True)
                thread.start()
                root=Path(directory).resolve(); calls=[]; clock=[BOUNDARY-2000]
                pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol,*args):
                    calls.append(symbol)
                    if symbol == 'ETHUSDT' or clock[0] >= BOUNDARY: return raw_bars(2,30,7)[:60]
                    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                        f'http://127.0.0.1:{server.server_port}/',timeout=2).read()
                kwargs=dict(markets=pairs,candle_limit=60,clock_ms=lambda:clock[0],
                    plan=lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=str(root),fetch=fetch)
                try:
                    started=time.monotonic()
                    ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
                    elapsed=time.monotonic()-started
                    unknown=(root/'closed_history_uncertain.json').exists()
                    if case in ('chunked_missing_final','chunked_trailer_missing'):
                        self.assertLess(elapsed,1.0)  # EOF, not the three-second deadline.
                    if case in ('chunked_short','chunked_bad_terminal','chunked_bad_separator','chunked_bad_hex','chunked_missing_final','chunked_trailer_missing','chunked_oversize','ambiguous_te_cl','duplicate_te','http10_chunked'):
                        self.assertTrue(unknown)
                        self.assertEqual(calls,['BTCUSDT'])
                    elif case in ('chunked_complete','chunked_trailer','chunked_max'):
                        self.assertFalse(unknown)
                        self.assertEqual(calls,['BTCUSDT','ETHUSDT'])
                    else:
                        self.assertFalse(unknown)
                        self.assertEqual(calls,['BTCUSDT'])
                        ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
                        self.assertEqual(calls,['BTCUSDT'])
                        clock[0]=BOUNDARY+HOUR-2000
                        ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+HOUR)
                        self.assertEqual(calls,['BTCUSDT','BTCUSDT','ETHUSDT'])
                finally:
                    server.shutdown();server.server_close();thread.join()

    async def test_chunk_parser_bounds_and_preserves_following_bytes(self):
        import threading, urllib.error, urllib.request
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from executor.account_native_ordinary import _strict_chunk_error_body
        trailer_8192=b'X:'+b'a'*8188+b'\r\n'
        last_8187=b'X:'+b'a'*8183+b'\r\n'
        exact_wire=b'0\r\n'+trailer_8192*15+last_8187+b'\r\n'
        self.assertEqual(len(exact_wire),131072)
        cases={
            'exact_wire':exact_wire,
            'over_wire':exact_wire[:-4]+b'a'+exact_wire[-4:],
            'max':b'10000\r\n'+b'x'*65536+b'\r\n0\r\n\r\nHTTP/1.1 200 NEXT',
            'cumulative':(b'8000\r\n'+b'x'*32768+b'\r\n')*2+b'1\r\nx\r\n0\r\n\r\n',
            'wire_limit':(b'1\r\nx\r\n')*22000+b'0\r\n\r\n',
            'trailer_limit':b'0\r\n'+(b'X: '+b'a'*7995+b'\r\n')*20+b'\r\n',
            'bad_trailer':b'0\r\nX: a\x00b\r\n\r\n',
            'bad_lf':b'1\nx\r\n0\r\n\r\n',
            'long_line':b'0'*8193+b'\r\n',
        }
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def do_GET(self):
                self.send_response(500);self.send_header('Transfer-Encoding','chunked')
                self.send_header('Connection','close');self.end_headers()
                try:self.wfile.write(cases[self.path[1:]])
                except OSError:pass
                self.close_connection=True
            def log_message(self,*args):pass
        server=HTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
        try:
            for name in cases:
                with self.subTest(case=name):
                    try:
                        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                            f'http://127.0.0.1:{server.server_port}/{name}',timeout=2)
                        self.fail('expected HTTPError')
                    except urllib.error.HTTPError as error:
                        try:
                            if name=='max':
                                self.assertEqual(len(_strict_chunk_error_body(error.fp)),65536)
                                self.assertEqual(error.fp.fp.read1(8),b'HTTP/1.1')
                            elif name=='exact_wire':
                                self.assertEqual(_strict_chunk_error_body(error.fp),b'')
                            else:
                                reasons={'cumulative':'chunk_body_limit','wire_limit':'chunk_wire_limit',
                                         'over_wire':'chunk_wire_limit',
                                         'trailer_limit':'chunk_wire_limit','bad_trailer':'chunk_trailer',
                                         'bad_lf':'chunk_line','long_line':'chunk_line_limit'}
                                with self.assertRaisesRegex(ValueError,'^'+reasons[name]+'$'):
                                    _strict_chunk_error_body(error.fp)
                        finally:error.close()
        finally:
            server.shutdown();server.server_close();thread.join()

    async def test_chunked_slow_body_has_absolute_deadline(self):
        import threading, time, urllib.request
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from pathlib import Path
        from tempfile import TemporaryDirectory
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def do_GET(self):
                self.send_response(500);self.send_header('Transfer-Encoding','chunked')
                self.send_header('Connection','close');self.end_headers()
                try:
                    for byte in b'1\r\nZ\r\n0\r\n\r\n':
                        self.wfile.write(bytes([byte]));self.wfile.flush();time.sleep(1.9)
                except OSError: pass
                self.close_connection=True
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
        try:
            with TemporaryDirectory() as directory:
                root=Path(directory).resolve();calls=[];pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol,*args):
                    calls.append(symbol)
                    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                        f'http://127.0.0.1:{server.server_port}/',timeout=2).read()
                bank=ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-2000,
                    lambda:('a'*64,{p:96 for p in pairs}),state_dir=str(root),fetch=fetch)
                start=time.monotonic();bank.collect(BOUNDARY);elapsed=time.monotonic()-start
                self.assertLess(elapsed,3.5)
                self.assertGreaterEqual(elapsed,2.5)
                self.assertEqual(calls,['BTCUSDT'])
                self.assertTrue((root/'closed_history_uncertain.json').exists())
        finally:
            server.shutdown();server.server_close();thread.join()

    async def test_verified_tls_chunk_response_reaches_next_pair(self):
        import shutil, ssl, subprocess, threading, urllib.request
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from pathlib import Path
        from tempfile import TemporaryDirectory
        openssl=shutil.which('openssl')
        if not openssl:self.skipTest('openssl unavailable')
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def do_GET(self):
                self.send_response(500);self.send_header('Transfer-Encoding','chunked')
                self.send_header('Connection','close');self.end_headers()
                self.wfile.write(b'2\r\n{}\r\n0\r\n\r\n');self.close_connection=True
            def log_message(self,*args):pass
        with TemporaryDirectory() as directory:
            root=Path(directory).resolve();key=root/'test-key.pem';cert=root/'test-cert.pem'
            subprocess.run([openssl,'req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(key),
                '-out',str(cert),'-days','1','-subj','/CN=localhost'],
                check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(cert,key)
            server=HTTPServer(('127.0.0.1',0),Handler);server.socket=context.wrap_socket(server.socket,server_side=True)
            thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
            try:
                calls=[];pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                client=ssl.create_default_context(cafile=str(cert))
                def fetch(symbol,*args):
                    calls.append(symbol)
                    if symbol=='ETHUSDT':return raw_bars(2,30,7)[:60]
                    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
                        urllib.request.HTTPSHandler(context=client)).open(
                            f'https://localhost:{server.server_port}/',timeout=2).read()
                bank=ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-2000,
                    lambda:('a'*64,{p:96 for p in pairs}),state_dir=str(root),fetch=fetch)
                bank.collect(BOUNDARY)
                self.assertEqual(calls,['BTCUSDT','ETHUSDT'])
                self.assertFalse((root/'closed_history_uncertain.json').exists())
            finally:
                server.shutdown();server.server_close();thread.join()

    async def test_chunked_503_guard_survives_actual_process_death(self):
        import os, subprocess, sys, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from pathlib import Path
        from tempfile import TemporaryDirectory
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def do_GET(self):
                self.send_response(503);self.send_header('Transfer-Encoding','chunked')
                self.send_header('Retry-After','60');self.send_header('Connection','close');self.end_headers()
                self.wfile.write(b'2\r\n{}\r\n0\r\n\r\n');self.close_connection=True
            def log_message(self,*args):pass
        server=HTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
        child="""import os,sys,urllib.request
from executor.account_native_ordinary import ClosedHistoryPrefetch
boundary=216*3600000
pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
def fetch(symbol,*args):
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(sys.argv[2],timeout=2).read()
bank=ClosedHistoryPrefetch(pairs,60,lambda:boundary-2000,lambda:('a'*64,{p:96 for p in pairs}),state_dir=sys.argv[1],fetch=fetch)
bank._finish_uncertain=lambda intent:os._exit(17)
bank.collect(boundary)
"""
        try:
            with TemporaryDirectory() as directory:
                root=Path(directory).resolve()
                result=subprocess.run([sys.executable,'-c',child,str(root),
                    f'http://127.0.0.1:{server.server_port}/'],timeout=10)
                self.assertEqual(result.returncode,17)
                self.assertTrue((root/'closed_history_uncertain.json').exists())
                self.assertTrue((root/'closed_history_rate_guard.json').exists())
                calls=[];pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol,*args):calls.append(symbol);return []
                second=ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-2000,
                    lambda:('a'*64,{p:96 for p in pairs}),state_dir=str(root),fetch=fetch)
                second.collect(BOUNDARY)
                self.assertEqual(calls,[])
                self.assertFalse((root/'closed_history_uncertain.json').exists())
                self.assertEqual(second.status()['state'],'RATE_LIMITED')
        finally:
            server.shutdown();server.server_close();thread.join()

    async def test_503_without_state_directory_blocks_same_window(self):
        import io
        from urllib.error import HTTPError
        calls=[];pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
        def fetch(symbol,*args):
            calls.append(symbol)
            raise HTTPError('https://example.invalid',503,'busy',
                {'Content-Length':'2','Retry-After':'60'},io.BytesIO(b'{}'))
        bank=ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-2000,
            lambda:('a'*64,{pair:96 for pair in pairs}),fetch=fetch)
        bank.collect(BOUNDARY);bank.collect(BOUNDARY)
        self.assertEqual(calls,['BTCUSDT'])

    async def test_503_guard_receipt_survives_restart_and_write_failure(self):
        import io
        from email.message import Message
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.error import HTTPError
        import executor.account_native_ordinary as module
        for failure in ('interrupted_after_guard','guard_write_failure','invalid_retry','duplicate_retry'):
            with self.subTest(failure=failure), TemporaryDirectory() as directory:
                root=Path(directory).resolve();calls=[];clock=[BOUNDARY-2000]
                pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol,*args):
                    calls.append(symbol)
                    headers=Message()
                    headers['Content-Length']='2'
                    headers['Retry-After']='x' if failure == 'invalid_retry' else '5'
                    if failure == 'duplicate_retry': headers['retry-after']='9'
                    raise HTTPError('https://example.invalid',503,'busy',headers,io.BytesIO(b'{}'))
                kwargs=dict(markets=pairs,candle_limit=60,clock_ms=lambda:clock[0],
                    plan=lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=str(root),fetch=fetch)
                first=ClosedHistoryPrefetch(**kwargs)
                if failure == 'interrupted_after_guard':
                    first._finish_uncertain=lambda intent:False
                    first.collect(BOUNDARY)
                elif failure == 'guard_write_failure':
                    original=module.atomic_bytes
                    def fail_guard(path,*args,**kw):
                        if Path(path).name=='closed_history_rate_guard.json': raise OSError('failed guard')
                        return original(path,*args,**kw)
                    with patch.object(module,'atomic_bytes',side_effect=fail_guard): first.collect(BOUNDARY)
                else: first.collect(BOUNDARY)
                self.assertTrue((root/'closed_history_uncertain.json').exists())
                second=ClosedHistoryPrefetch(**kwargs)
                second.collect(BOUNDARY)
                self.assertEqual(calls,['BTCUSDT'])
                if failure == 'interrupted_after_guard':
                    self.assertFalse((root/'closed_history_uncertain.json').exists())
                    self.assertEqual(second.status()['state'],'RATE_LIMITED')
                    self.assertEqual(second.status()['status'],503)
                else:
                    self.assertTrue((root/'closed_history_uncertain.json').exists())

    async def test_timeout_or_retry_after_error_keeps_global_uncertainty(self):
        import io
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.error import HTTPError
        for failure in ('timeout','503_retry','503_lower_retry','truncated_body','missing_body','no_length','invalid_length'):
            with self.subTest(failure=failure), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                calls = []
                pairs = {'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                def fetch(symbol,*args):
                    calls.append(symbol)
                    if failure == 'timeout': raise TimeoutError('unknown')
                    if failure == '503_retry':
                        raise HTTPError('https://example.invalid',503,'busy',{'Retry-After':'60'},io.BytesIO(b'{}'))
                    if failure == '503_lower_retry':
                        raise HTTPError('https://example.invalid',503,'busy',{'retry-after':'60'},io.BytesIO(b'{}'))
                    if failure in ('no_length','invalid_length'):
                        headers = {} if failure == 'no_length' else {'Content-Length':'invalid'}
                        raise HTTPError('https://example.invalid',500,'broken',headers,io.BytesIO(b'{}'))
                    if failure == 'missing_body':
                        error = HTTPError('https://example.invalid',500,'missing',{},io.BytesIO(b''))
                        error.fp = None
                        raise error
                    class BrokenBody:
                        def read(self, *args): raise OSError('incomplete_response')
                        def close(self): pass
                    raise HTTPError('https://example.invalid',500,'broken',{},BrokenBody())
                bank = ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-2000,
                    lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=str(root),fetch=fetch)
                bank.collect(BOUNDARY)
                self.assertEqual(calls,['BTCUSDT'])
                self.assertTrue((root/'closed_history_uncertain.json').exists())

    async def test_completed_http_error_survives_following_process_crash(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        program = '''import io, os, sys
from urllib.error import HTTPError
from executor.account_native_ordinary import ClosedHistoryPrefetch
root,boundary,status = sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
def fetch(symbol,*args):
    with open(os.path.join(root,'wire'),'a') as f:
        f.write(symbol+'\\n');f.flush();os.fsync(f.fileno())
    if symbol=='BTCUSDT':raise HTTPError('https://example.invalid',status,'completed',{'Content-Length':'2'},io.BytesIO(b'{}'))
    os._exit(17)
ClosedHistoryPrefetch(pairs,60,lambda:boundary-2000,
    lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=root,fetch=fetch).collect(boundary)
'''
        for status in (404,500):
            with self.subTest(status=status), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                child = subprocess.run([sys.executable,'-c',program,str(root),str(BOUNDARY),str(status)])
                self.assertEqual(child.returncode,17)
                self.assertEqual((root/'wire').read_text().splitlines(),['BTCUSDT','ETHUSDT'])
                calls = []
                pairs = {'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
                bank = ClosedHistoryPrefetch(pairs,60,lambda:BOUNDARY-1000,
                    lambda:('a'*64,{pair:96 for pair in pairs}),state_dir=str(root),
                    fetch=lambda *args:(calls.append(args) or [[1]]))
                bank.collect(BOUNDARY)
                self.assertEqual(calls,[])
                self.assertEqual(bank.status()['state'],'UNKNOWN_PENDING')
                self.assertEqual(bank.status()['pair'],'ETH/USDT')

    async def test_rate_receipt_recovers_only_the_matching_interrupted_request(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        program = '''import os, sys
from urllib.error import HTTPError
from executor.account_native_ordinary import ClosedHistoryPrefetch
root, boundary, status = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
def fetch(*args):
    with open(os.path.join(root, 'wire'), 'a') as f:
        f.write('request\\n'); f.flush(); os.fsync(f.fileno())
    raise HTTPError('https://example.invalid',status,'limited',{'Retry-After':'60'},None)
bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'},60,lambda:boundary-2000,
    lambda:('a'*64,{'BTC/USDT':96}),state_dir=root,fetch=fetch)
bank._finish_uncertain = lambda intent:os._exit(17)
bank.collect(boundary)
'''
        for case in ('valid429', 'valid418', 'same_id_rewrite', 'wrong_id', 'wrong_boundary', 'bad_guard', 'missing_guard'):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                status = 418 if case == 'valid418' else 429
                child = subprocess.run([sys.executable, '-c', program, str(root), str(BOUNDARY), str(status)])
                self.assertEqual(child.returncode, 17)
                marker, guard = root/'closed_history_uncertain.json', root/'closed_history_rate_guard.json'
                self.assertTrue(marker.exists())
                before = guard.read_bytes()
                if case == 'same_id_rewrite':
                    marker.write_text(json.dumps(json.loads(marker.read_text())))
                elif case == 'wrong_id':
                    intent = json.loads(marker.read_text()); intent['request_id'] = 'f'*32
                    marker.write_text(json.dumps(intent))
                elif case == 'wrong_boundary':
                    value = json.loads(guard.read_text()); value['boundary'] += HOUR
                    guard.write_text(json.dumps(value))
                elif case == 'bad_guard':
                    guard.write_text('corrupt')
                elif case == 'missing_guard':
                    guard.unlink()
                clock, calls = [BOUNDARY-1000], []
                bank = ClosedHistoryPrefetch({'ETH/USDT':'ETHUSDT'}, 60, lambda:clock[0],
                    lambda:('a'*64, {'ETH/USDT':96}), state_dir=str(root),
                    fetch=lambda *args:(calls.append(args) or [[1]]))
                bank.collect(BOUNDARY)
                self.assertEqual(calls, [])
                if case.startswith('valid') or case == 'same_id_rewrite':
                    self.assertFalse(marker.exists())
                    self.assertEqual(guard.read_bytes(), before)
                    self.assertEqual(json.loads(guard.read_text())['status'], status)
                    clock[0] += HOUR
                    bank.collect(BOUNDARY+HOUR)
                    self.assertEqual(len(calls), 1)
                else:
                    self.assertTrue(marker.exists())
                    clock[0] += HOUR
                    bank.collect(BOUNDARY+HOUR)
                    self.assertEqual(calls, [])

    async def test_bound_rate_receipt_never_shortens_existing_guard(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from urllib.error import HTTPError
        from executor.account_native_ordinary import h
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root/'closed_history_rate_guard.json'
            path.write_text(json.dumps({'until_ms':BOUNDARY+3*HOUR,'status':429}))
            bank = ClosedHistoryPrefetch({},60,lambda:BOUNDARY-2000,lambda:('a'*64,{}),state_dir=str(root))
            intent = {'pair':'BTC/USDT','boundary':BOUNDARY,'revision_sha256':'a'*64,
                      'required':96,'since':BOUNDARY-97*HOUR,'request_id':'1'*32}
            error = HTTPError('https://example.invalid',429,'limited',{'Retry-After':'60'},None)
            self.assertTrue(bank._persist_rate_guard(BOUNDARY,error,intent))
            saved = json.loads(path.read_text())
            self.assertEqual(saved['until_ms'], BOUNDARY+3*HOUR)
            self.assertEqual(saved['intent_sha256'], h(intent))

    async def test_recovered_long_rate_guard_remains_exact_until_expiry(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        program = '''import os, sys
from urllib.error import HTTPError
from executor.account_native_ordinary import ClosedHistoryPrefetch
root, boundary = sys.argv[1], int(sys.argv[2])
def fetch(*args):
    raise HTTPError('https://example.invalid',429,'limited',{'Retry-After':'10800'},None)
bank = ClosedHistoryPrefetch({'BTC/USDT':'BTCUSDT'},60,lambda:boundary-2000,
    lambda:('a'*64,{'BTC/USDT':96}),state_dir=root,fetch=fetch)
bank._finish_uncertain = lambda intent:os._exit(17)
bank.collect(boundary)
'''
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            child = subprocess.run([sys.executable,'-c',program,str(root),str(BOUNDARY)])
            self.assertEqual(child.returncode, 17)
            guard = root/'closed_history_rate_guard.json'
            before = guard.read_bytes()
            self.assertEqual(json.loads(before)['until_ms'], BOUNDARY+3*HOUR-2000)
            clock, calls = [BOUNDARY-1000], []
            bank = ClosedHistoryPrefetch({'ETH/USDT':'ETHUSDT'},60,lambda:clock[0],
                lambda:('a'*64,{'ETH/USDT':96}),state_dir=str(root),
                fetch=lambda *args:(calls.append(args) or [[1]]))
            bank.collect(BOUNDARY)
            self.assertEqual(guard.read_bytes(), before)
            self.assertFalse((root/'closed_history_uncertain.json').exists())
            clock[0] = BOUNDARY+HOUR-2000
            bank.collect(BOUNDARY+HOUR)
            self.assertEqual(calls, [])
            self.assertEqual(guard.read_bytes(), before)
            clock[0] = BOUNDARY+3*HOUR-2000
            bank.collect(BOUNDARY+3*HOUR)
            self.assertEqual(len(calls), 1)

    async def test_start_recovers_completed_page_and_clears_matching_uncertainty(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            clock, calls = [BOUNDARY-2000], []
            kwargs = dict(markets={'BTC/USDT':'BTCUSDT'},candle_limit=60,clock_ms=lambda:clock[0],
                plan=lambda:('a'*64,{'BTC/USDT':96}),state_dir=str(root),
                fetch=lambda *args:(calls.append(args) or raw_bars(2,30,7)[:60]))
            first = ClosedHistoryPrefetch(**kwargs)
            first._finish_uncertain = lambda intent:False
            first.collect(BOUNDARY)
            self.assertTrue((root/'closed_history_uncertain.json').exists())
            clock[0] = BOUNDARY+1000
            resumed = ClosedHistoryPrefetch(**kwargs)
            thread = resumed.start()
            try:
                self.assertFalse((root/'closed_history_uncertain.json').exists())
                self.assertEqual(len(resumed.get('BTC/USDT',BOUNDARY)['raw']),60)
                self.assertEqual(len(calls),1)
            finally:
                resumed.stop()
                thread.join(timeout=3)
                self.assertFalse(thread.is_alive())

    async def test_successful_prefetch_clears_uncertainty_for_next_pair(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            calls = []
            pairs = {'BTC/USDT':'BTCUSDT', 'ETH/USDT':'ETHUSDT'}
            bank = ClosedHistoryPrefetch(pairs, 60, lambda:BOUNDARY-2000,
                lambda:('a'*64, {pair:96 for pair in pairs}), state_dir=root,
                fetch=lambda *args:(calls.append(args) or [[1]]))
            bank.collect(BOUNDARY)
            self.assertEqual(len(calls), 2)
            self.assertFalse((Path(root)/'closed_history_uncertain.json').exists())

    async def test_prefetch_stop_before_send_releases_its_unissued_claim(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            calls = []
            kwargs = dict(markets={'BTC/USDT':'BTCUSDT'}, candle_limit=60,
                clock_ms=lambda:BOUNDARY-2000, plan=lambda:('a'*64, {'BTC/USDT':96}),
                state_dir=root, fetch=lambda *args:(calls.append(args) or [[1]]))
            first = ClosedHistoryPrefetch(**kwargs)
            claim = first._claim_request
            def stopping_claim(pair, boundary):
                result = claim(pair, boundary)
                first.stop()
                return result
            first._claim_request = stopping_claim
            first.collect(BOUNDARY)
            self.assertEqual(calls, [])
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
            self.assertEqual(len(calls), 1)

    async def test_unsent_newer_claim_preserves_older_boundary_on_clock_rollback(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            clock, calls = [BOUNDARY-2000], []
            kwargs = dict(markets={'BTC/USDT':'BTCUSDT'}, candle_limit=60,
                clock_ms=lambda:clock[0], plan=lambda:('a'*64, {'BTC/USDT':96}),
                state_dir=root, fetch=lambda *args:(calls.append(args) or [[1]]))
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
            self.assertEqual(len(calls), 1)
            clock[0] += HOUR
            second = ClosedHistoryPrefetch(**kwargs)
            claim = second._claim_request
            def stopping_claim(pair, boundary):
                result = claim(pair, boundary)
                second.stop()
                return result
            second._claim_request = stopping_claim
            second.collect(BOUNDARY+HOUR)
            self.assertEqual(len(calls), 1)
            clock[0] -= HOUR
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY)
            self.assertEqual(len(calls), 1)
            clock[0] += HOUR
            ClosedHistoryPrefetch(**kwargs).collect(BOUNDARY+HOUR)
            self.assertEqual(len(calls), 2)

    async def test_prefetch_external_lease_retries_after_other_process_releases(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = str(Path(directory).resolve())
            code = '''import fcntl, os, sys
fd = os.open(os.path.join(sys.argv[1], 'closed_history_io.lock'), os.O_RDWR|os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
print('locked', flush=True)
sys.stdin.readline()
os.close(fd)
'''
            process = subprocess.Popen([sys.executable, '-c', code, root],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(process.stdout.readline().strip(), 'locked')
                calls = []
                bank = ClosedHistoryPrefetch({'ETH/USDT':'ETHUSDT'}, 60, lambda:BOUNDARY-2000,
                    lambda:('a'*64, {'ETH/USDT':96}), state_dir=root,
                    fetch=lambda *args:(calls.append(args) or [[1]]))
                bank.collect(BOUNDARY)
                self.assertEqual(calls, [])
                process.stdin.write('\n')
                process.stdin.flush()
                self.assertEqual(process.wait(timeout=3), 0)
                bank.collect(BOUNDARY)
                self.assertEqual(len(calls), 1)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=3)
                process.stdin.close()
                process.stdout.close()

    async def test_replacing_prefetch_stops_previous_thread(self):
        clock = lambda:BOUNDARY+2000
        plan = lambda:('a'*64, {})
        first = ClosedHistoryPrefetch({},60,clock,plan)
        old_thread = first.start()
        self.assertIs(first.start(),old_thread)
        second = ClosedHistoryPrefetch({},60,clock,plan)
        new_thread = second.start()
        old_thread.join(timeout=1)
        self.assertFalse(old_thread.is_alive())
        self.assertTrue(first._stop.is_set())
        second.stop()
        new_thread.join(timeout=1)
        self.assertFalse(new_thread.is_alive())

    async def test_bot_cleanup_stops_its_prefetch(self):
        f = Fixture()
        calls = []
        f.bot.cleanup = lambda: calls.append('native cleanup')
        f.exchange.ohlcv_candle_limit = lambda *args:60
        modules = {'ccxt':SimpleNamespace(__version__='4.5.94'),
                   'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
        with patch.dict(sys.modules,modules):
            bind_closed_flow(f.bot,f.binding,f.config,'2026.11',clock_ms=lambda:f.clock,
                             rule_inputs=True,history_plan=lambda:None)
        bank = f.bot._qf_closed_history_prefetch
        f.bot.cleanup()
        bank._thread.join(timeout=1)
        self.assertFalse(bank._thread.is_alive())
        self.assertEqual(calls,['native cleanup'])

    async def test_prefetch_restores_only_untampered_same_hour_same_plan(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        f = Fixture()
        f.clock = BOUNDARY-2000
        pin = ['a'*64]
        plan = lambda:(pin[0], {PAIRS[0]:96})
        with TemporaryDirectory() as directory:
            kwargs = dict(markets={PAIRS[0]:'BTCUSDT'}, candle_limit=60,
                          clock_ms=lambda:f.clock, plan=plan, state_dir=str(Path(directory).resolve()))
            original = ClosedHistoryPrefetch(**kwargs, fetch=lambda *args:f.raw[PAIRS[0]][:60])
            original.collect(BOUNDARY)
            expected = original.get(PAIRS[0],BOUNDARY)
            self.assertIsNotNone(expected)
            f.clock = BOUNDARY+2000
            restarted = ClosedHistoryPrefetch(**kwargs)
            restarted.restore(BOUNDARY)
            self.assertEqual(restarted.get(PAIRS[0],BOUNDARY),expected)
            pin[0] = 'b'*64
            changed = ClosedHistoryPrefetch(**kwargs)
            changed.restore(BOUNDARY)
            self.assertIsNone(changed.get(PAIRS[0],BOUNDARY))
            pin[0] = 'a'*64
            path = next(Path(directory).glob('closed_history_prefetch_*.json'))
            data = path.read_text().replace('BTCUSDT','ETHUSDT')
            path.write_text(data)
            altered = ClosedHistoryPrefetch(**kwargs)
            altered.restore(BOUNDARY)
            self.assertIsNone(altered.get(PAIRS[0],BOUNDARY))
            f.clock = BOUNDARY+HOUR+2000
            stale = ClosedHistoryPrefetch(**kwargs)
            stale.restore(BOUNDARY)
            self.assertIsNone(stale.get(PAIRS[0],BOUNDARY))

    async def test_restart_restores_larger_frozen_page_for_smaller_requirement(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        f = Fixture()
        f.clock = BOUNDARY-2000
        required = [96]
        with TemporaryDirectory() as directory:
            kwargs = dict(markets={PAIRS[0]:'BTCUSDT'}, candle_limit=60,
                          clock_ms=lambda:f.clock, plan=lambda:('a'*64,{PAIRS[0]:required[0]}),
                          state_dir=str(Path(directory).resolve()))
            original = ClosedHistoryPrefetch(**kwargs, fetch=lambda *args:f.raw[PAIRS[0]][:60])
            original.collect(BOUNDARY)
            f.clock = BOUNDARY+2000
            required[0] = 80
            restored = ClosedHistoryPrefetch(**kwargs)
            restored.restore(BOUNDARY)
            self.assertEqual(restored.get(PAIRS[0],BOUNDARY),original.get(PAIRS[0],BOUNDARY))
            required[0] = 100
            too_short = ClosedHistoryPrefetch(**kwargs)
            too_short.restore(BOUNDARY)
            self.assertEqual(too_short.get(PAIRS[0],BOUNDARY),original.get(PAIRS[0],BOUNDARY))

    async def test_prefetch_skips_history_that_cannot_overlap(self):
        f = Fixture()
        f.clock = BOUNDARY-2000
        calls = []
        bank = ClosedHistoryPrefetch({PAIRS[0]:'BTCUSDT'}, 60, lambda:f.clock,
            lambda:('a'*64,{PAIRS[0]:118}),fetch=lambda *args:calls.append(args))
        bank.collect(BOUNDARY)
        self.assertEqual(calls,[])
        bank = ClosedHistoryPrefetch({PAIRS[0]:'BTCUSDT'}, 1000, lambda:f.clock,
            lambda:('a'*64,{PAIRS[0]:1500}),fetch=lambda *args:calls.append(args))
        bank.collect(BOUNDARY)
        self.assertEqual(calls,[])

    async def test_optional_backfill_failure_and_conflict_leave_native_page_usable(self):
        for mode in ('failure','conflict'):
            with self.subTest(mode=mode):
                f = Fixture()
                f.binding['strategy_class'] = 'OtherStrategy'
                full = f.raw[PAIRS[0]]
                older = [row[:] for row in full[:60]]
                f.raw[PAIRS[0]] = full[40:]
                if mode == 'failure':
                    def fail(*args): raise RuntimeError('public backfill failed')
                    bank = f.prefetch(older,fetch=fail)
                else:
                    older[-1][7] = '31'
                    bank = f.prefetch(older)
                f.bind(rule_inputs=True, history_prefetch=bank)
                native = await f.fetch(PAIRS[0], '1h', FUTURES)
                await f.fetch(PAIRS[1], '1h', FUTURES)
                self.assertEqual(len(native[3]),57)
                self.assertEqual(len(f.bot._qf_closed_candle_snapshot(BOUNDARY)[PAIRS[0]]),56)
                self.assertNotIn(PAIRS[0],f.bot._qf_closed_history_snapshot(BOUNDARY,'a'*64))
                conflicts = f.bot._qf_closed_history_snapshot.conflicts(BOUNDARY,'a'*64)
                self.assertEqual(PAIRS[0] in conflicts, mode == 'conflict')

    async def test_slow_prefetch_cannot_delay_native_feed_or_arrive_after_boundary(self):
        import threading
        import time
        f = Fixture()
        f.binding['strategy_class'] = 'OtherStrategy'
        full = f.raw[PAIRS[0]]
        f.raw[PAIRS[0]] = full[40:]
        entered, release = threading.Event(), threading.Event()
        def slow(*args):
            entered.set(); release.wait(3); return full[:60]
        f.clock = BOUNDARY-2000
        markets = {pair:value['id'] for pair,value in f.api.markets.items()}
        bank = ClosedHistoryPrefetch(markets,60,lambda:f.clock,lambda:('a'*64,{PAIRS[0]:96}),fetch=slow)
        thread = threading.Thread(target=lambda:bank.collect(BOUNDARY),daemon=True)
        thread.start()
        self.assertTrue(entered.wait(1))
        f.clock = BOUNDARY+2000
        f.bind(rule_inputs=True, history_prefetch=bank)
        started = time.monotonic()
        native = await f.fetch(PAIRS[0], '1h', FUTURES)
        await f.fetch(PAIRS[1], '1h', FUTURES)
        self.assertLess(time.monotonic()-started,1)
        release.set(); thread.join(1)
        self.assertEqual(len(native[3]),57)
        self.assertEqual(len(f.bot._qf_closed_candle_snapshot(BOUNDARY)[PAIRS[0]]),56)
        self.assertNotIn(PAIRS[0],f.bot._qf_closed_history_snapshot(BOUNDARY,'a'*64))
        self.assertIsNone(bank.get(PAIRS[0],BOUNDARY))

    async def test_closed_history_pages_reject_conflicts_gaps_and_parse_changes(self):
        raw = raw_bars(2,30,7)
        older, recent = raw[:60], raw[40:]
        parse = lambda rows: Fixture.parse(rows, None, '1h', None, None, False)
        joined = merge_closed_candle_pages(older,parse(older),recent,parse(recent),BOUNDARY)
        self.assertEqual(len(joined),96)
        self.assertEqual(joined[-1][0],BOUNDARY-HOUR)
        changed = [row[:] for row in recent]
        changed[0][7] = '31'
        with self.assertRaisesRegex(Blocked,'history_overlap'):
            merge_closed_candle_pages(older,parse(older),changed,parse(changed),BOUNDARY)
        gap = recent[:4]+recent[5:]
        with self.assertRaisesRegex(Blocked,'history_grid'):
            merge_closed_candle_pages(older,parse(older),gap,parse(gap),BOUNDARY)
        parsed = parse(recent)
        parsed[-2][4] = 9
        with self.assertRaisesRegex(Blocked,'history_values'):
            merge_closed_candle_pages(older,parse(older),recent,parsed,BOUNDARY)
        future = [*recent, [BOUNDARY+HOUR, '1', '10', '1', '2', '1',
                             BOUNDARY+2*HOUR-1, '30', 1, '1', '7']]
        with self.assertRaisesRegex(Blocked,'history_grid'):
            merge_closed_candle_pages(older,parse(older),future,parse(future),BOUNDARY)

    async def test_panel_retains_exact_closed_activity_without_changing_native_flow(self):
        f = Fixture()
        f.binding["strategy_class"] = "OtherStrategy"
        f.bind(rule_inputs=True)
        first, second = PAIRS
        f.raw[first][-2][7:9] = ["30.000000000000000001",11]
        f.raw[first][-1][7:9] = ["forbidden-forming-candle","ignored"]
        for pair in PAIRS:
            await f.fetch(pair,"1h",FUTURES)
        capture = f.bot._qf_closed_panel_snapshot
        panel = capture(BOUNDARY)
        self.assertEqual(panel[first][-1],(BOUNDARY-HOUR,"30.000000000000000001",11,"7"))
        self.assertEqual(len(panel[second]),96)
        self.assertIsNone(capture(BOUNDARY+HOUR))
        f.raw[first][-2][8] = "11.00000000000000001"
        await f.fetch(first,"1h",FUTURES)
        self.assertNotIn(first,capture(BOUNDARY))
        self.assertEqual(f.bot._qf_closed_flow_snapshot(BOUNDARY)[first][-1],(BOUNDARY-HOUR,2.,30.,7.))
        f.raw[first][-2][8] = 11
        await f.fetch(first,"1h",FUTURES)
        self.assertNotIn(first,capture(BOUNDARY))

    async def test_rule_candles_have_selected_native_provenance_with_an_unmodified_feed(self):
        f = Fixture()
        f.binding["strategy_class"] = "OtherStrategy"
        self.assertFalse(f.bind(rule_inputs=True))
        first, second = PAIRS
        capture = f.bot._qf_closed_candle_snapshot
        f.raw[first][-8][5] = "0"
        f.raw[second].pop(-5)
        result = await f.fetch(first, "1h", FUTURES)
        self.assertIs(result, f.wire[first])
        self.assertIsNone(capture(BOUNDARY))
        await f.fetch(second, "1h", FUTURES)
        self.assertEqual(len(capture(BOUNDARY)[first]), 96)
        self.assertEqual(capture(BOUNDARY)[first][-7][-1], 0)
        self.assertEqual(len(capture(BOUNDARY)[second]), 95)
        self.assertIsNone(f.bot._qf_closed_flow_snapshot(BOUNDARY))
        f.raw[second] = raw_bars(3, 31, 8)
        await f.fetch(second, "1h", FUTURES)
        self.assertEqual(len(capture(BOUNDARY)[second]), 96)
        f.raw[second][-4][4] = "4"
        await f.fetch(second, "1h", FUTURES)
        self.assertIsNone(capture(BOUNDARY))

    async def test_provisional_tail_cannot_conflict_with_the_confirmed_close(self):
        f = Fixture()
        f.binding["strategy_class"] = "OtherStrategy"
        f.bind(rule_inputs=True)
        first, second = PAIRS
        confirmed = f.raw[first]
        f.raw[first] = [row[:] for row in confirmed[:-1]]
        f.raw[first][-1][4] = "4"
        await f.fetch(first, "1h", FUTURES)
        await f.fetch(second, "1h", FUTURES)
        view = f.bot._qf_closed_candle_snapshot
        self.assertIsNone(view(BOUNDARY))
        self.assertIs(await f.fetch(first, "1h", FUTURES, cache=False), f.wire[first])
        self.assertIsNone(view(BOUNDARY))
        f.raw[first] = confirmed
        f.clock = BOUNDARY + 15_000
        await f.fetch(first, "1h", FUTURES)
        self.assertEqual(view(BOUNDARY)[first][-1][4], 2.0)
        self.assertIn(first, f.bot._qf_closed_panel_snapshot(BOUNDARY))
        self.assertEqual(f.bot._qf_closed_flow_snapshot(BOUNDARY)[first][-1][1], 2.0)

    async def test_sdk_grace_can_confirm_a_tail_without_a_forming_bar(self):
        f = Fixture()
        f.binding["strategy_class"] = "OtherStrategy"
        f.bind(rule_inputs=True)
        f.clock = BOUNDARY + 15_000
        for pair in PAIRS:
            f.raw[pair].pop()
            await f.fetch(pair, "1h", FUTURES)
        self.assertEqual(set(f.bot._qf_closed_candle_snapshot(BOUNDARY)), set(PAIRS))

    async def test_waits_for_all_peers_and_actual_native_caches(self):
        f = Fixture()
        self.assertTrue(f.bind())
        one, two = await asyncio.gather(*(f.fetch(pair, "1h", FUTURES)
                                         for pair in PAIRS))
        self.assertIs(one, f.wire[PAIRS[0]])
        self.assertIs(two, f.wire[PAIRS[1]])
        self.assertEqual(len(one[3][-1]), 6)
        f.cached[PAIRS[1]] = None
        self.assertIsNone(f.view(BOUNDARY))
        f.cached[PAIRS[1]] = 4
        self.assertIsNone(f.view(BOUNDARY))
        f.cached[PAIRS[1]] = 3
        view = f.view(BOUNDARY)
        self.assertEqual(view[PAIRS[0]][-1], (BOUNDARY-HOUR, 2., 30., 7.))
        self.assertEqual(view[PAIRS[1]][-1], (BOUNDARY-HOUR, 3., 31., 8.))
        self.assertEqual(len(view[PAIRS[0]]), 96)
        with self.assertRaises(TypeError):
            view[PAIRS[0]] = ()
        f.clock = BOUNDARY + 60_000
        self.assertIsNone(f.view(BOUNDARY))

    async def test_ignores_mark_backfill_and_failed_selected_response(self):
        f = Fixture()
        self.assertTrue(f.bind())
        first, second = PAIRS
        self.assertIs(await f.fetch(first, "1h", FUTURES), f.wire[first])
        self.assertIsNone(f.view(BOUNDARY))
        await f.fetch(second, "1h", "mark")
        await f.fetch(second, "1h", FUTURES, BOUNDARY - 96*HOUR)
        await f.fetch(second, "15m", FUTURES)
        f.history_error = ValueError("original candle failure")
        with self.assertRaisesRegex(ValueError, "original candle failure"):
            await f.fetch(second, "1h", FUTURES)
        self.assertIsNone(f.view(BOUNDARY))
        f.history_error = None
        await f.fetch(second, "1h", FUTURES)
        self.assertIsNotNone(f.view(BOUNDARY))

    async def test_snapshot_expires_while_checking_native_caches(self):
        f = Fixture()
        self.assertTrue(f.bind())
        for pair in PAIRS:
            await f.fetch(pair, "1h", FUTURES)

        def cache_after_deadline(candle_key, *, copy):
            f.clock = BOUNDARY + 60_000
            return f.klines(candle_key, copy=copy)

        f.exchange.klines = cache_after_deadline
        f.clock = BOUNDARY + 59_999
        self.assertIsNone(f.view(BOUNDARY))

    async def test_incomplete_peer_recovers_but_conflicting_complete_rows_fail_closed(self):
        f = Fixture()
        self.assertTrue(f.bind())
        first, second = PAIRS
        full = f.raw[second]
        f.raw[second] = full[1:]
        await f.fetch(first, "1h", FUTURES)
        await f.fetch(second, "1h", FUTURES)
        self.assertIsNone(f.view(BOUNDARY))
        f.raw[second] = full
        await f.fetch(second, "1h", FUTURES)
        self.assertIsNotNone(f.view(BOUNDARY))
        f.raw[second] = [row[:] for row in full]
        f.raw[second][-2][10] = "3"
        await f.fetch(second, "1h", FUTURES)
        f.raw[second] = full
        await f.fetch(second, "1h", FUTURES)
        self.assertIsNone(f.view(BOUNDARY))

    def test_only_the_verified_candidate_requests_the_capability(self):
        f = Fixture()
        parser = f.api.parse_ohlcvs
        f.binding["strategy_class"] = "OtherStrategy"
        self.assertFalse(f.bind())
        f.binding["strategy_class"] = CLOSED_FLOW_STRATEGY
        with self.assertRaisesRegex(RuntimeError, "closed_flow_runtime"):
            f.bind(ccxt_version="4.5.95")
        f.bot.strategy.process_only_new_candles = True
        with self.assertRaisesRegex(RuntimeError, "closed_flow_runtime"):
            f.bind()
        self.assertIs(f.api.parse_ohlcvs, parser)
