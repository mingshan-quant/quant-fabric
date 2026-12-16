"""Typed original pages through acquisition, replay and the actual SDK consumer.

Synthetic public responses; no venue/stock adoption or economic result claimed.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tests'), str(ROOT), str(ROOT/'core/producer')]
import input_versions as I
import supply_core as S
from qf.research import research_funding_clock as F
import test_research_funding_clock as clock_tests
from freqtrade.enums import TradingMode
from freqtrade.persistence import LocalTrade, Order, Trade
from freqtrade.wallets import Wallets


class TypedFunding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.pair = 'BTC/USDT:USDT'
        self.name = 'BTC_USDT_USDT-1h-funding_rate.json'
        self.left = int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp()*1000)
        self.right = self.left+100*86400000
        self.plan = dict(execution_id='typed-synthetic',download_timerange='20250101-20250411',
            identity={'research_configuration':{'value':{'pairs':[self.pair],
                'mark_price_deviation':{'funding_contract':F.CONTRACT}}}})
        self.stage = I.stage_path(self.root,self.plan)

    def event(self,t,kind='Regular',rate='0.01',mark='100'):
        return dict(symbol='BTCUSDT',fundingTime=t,rateType=kind,fundingRate=rate,markPrice=mark)

    def acquire(self,events,*,existing=False):
        self.calls=[]
        def read(url):
            query=parse_qs(urlsplit(url).query);start=int(query['startTime'][0]);limit=int(query['limit'][0])
            self.assertEqual(limit,1000);self.calls.append(start)
            return S.canonical([event for event in events if event['fundingTime']>=start][:limit])
        with patch.object(I.time,'sleep'):
            funding=I.complete_public_funding(self.root,self.plan,deadline=time.monotonic()+30,
                                               read=read,verify_existing=existing)
        source=funding[self.name]
        raw=self.stage/'raw/futures'/self.name;raw.parent.mkdir(parents=True,exist_ok=True)
        raw.write_bytes((self.stage/'futures'/self.name).read_bytes())
        self.manifest={'download_receipt':{'funding_completion':funding}}
        S.atomic(self.stage/'MANIFEST.json',self.manifest)
        return source

    def test_actual_1000_boundary_overlap_keeps_unseen_special_once(self):
        events=[self.event(self.left+i*3600000) for i in range(1001)]
        boundary=events[999]['fundingTime']
        events.insert(1000,self.event(boundary,'Special','0.02','130'))
        source=self.acquire(events)
        self.assertEqual(self.calls,[self.left,boundary])
        self.assertEqual([page['rows']for page in source['pages']],[1000,3])
        self.assertEqual(source['event_count'],1002);self.assertEqual(source['rows'],1001)
        self.assertTrue(source['raw_replay_required'])
        self.assertTrue(I._complete_reviewed_funding(self.stage,{self.name:source},self.plan['download_timerange']))
        binding=F.make_binding(self.stage,self.manifest,[self.pair])
        rows=F.load_events(binding)[self.pair]
        self.assertEqual(len(rows),1002)
        self.assertEqual([row for row in rows if row[0]==boundary],
                         [(boundary,.01,100.),(boundary,.02,130.)])
        self.assertEqual(json.loads((self.stage/'futures'/self.name).read_bytes())[999],[boundary,.03])
        pin=source['pages'][1];page=json.loads((self.stage/pin['path']).read_bytes())
        page[0]['fundingRate']='0.5';changed=S.canonical(page)
        (self.stage/pin['path']).write_bytes(changed);pin.update(bytes=len(changed),sha256=S.digest(changed))
        S.atomic(self.stage/'MANIFEST.json',self.manifest)
        with self.assertRaisesRegex(ValueError,'conflicting_event'):
            F.make_binding(self.stage,self.manifest,[self.pair])

    def test_stage_normalization_preserves_sdk_original_and_raw_events(self):
        path=self.stage/'futures'/self.name;path.parent.mkdir(parents=True)
        original=S.canonical([[self.left,.01],[self.left+3600000,.01]])+b'\n';path.write_bytes(original)
        events=[self.event(self.left),self.event(self.left,'Special','.02','130'),
                self.event(self.left+3600000)]
        source=self.acquire(events,existing=True)
        self.assertEqual((self.stage/source['original_sdk_projection']['path']).read_bytes(),original)
        self.assertEqual(json.loads(path.read_bytes())[0],[self.left,.03])
        self.assertTrue(I._complete_reviewed_funding(self.stage,{self.name:source},self.plan['download_timerange']))
        self.assertEqual(len(F.load_events(F.make_binding(self.stage,self.manifest,[self.pair]))[self.pair]),3)
        self.assertEqual(self.acquire(events,existing=True),source)

    def test_missing_unknown_conflict_and_saturated_timestamp_are_not_guessed(self):
        regular=self.event(self.left)
        for event,error in ((dict(regular,rateType='Other'),'rate_type_unknown'),
                            ({k:v for k,v in regular.items()if k!='rateType'},'rate_type_missing')):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError,error):
                I._project_funding_page(S.canonical([event]),'BTCUSDT',self.left,self.right,[],event_state={})
        with self.assertRaisesRegex(ValueError,'conflicting_event'):
            I._project_funding_page(S.canonical([regular,dict(regular,fundingRate='.03')]),
                                    'BTCUSDT',self.left,self.right,[],event_state={})
        with self.assertRaisesRegex(ValueError,'boundary_not_complete'):
            I._project_funding_page(S.canonical([regular]*1000),'BTCUSDT',self.left,self.right,[],event_state={})

    def test_special_requires_existing_opt_in_raw_consumer(self):
        self.plan['identity']['research_configuration']['value'].pop('mark_price_deviation')
        with self.assertRaisesRegex(ValueError,'requires_raw_replay'):
            self.acquire([self.event(self.left),self.event(self.left,'Special')])

    def test_non_hour_event_requires_exact_ms_replay_and_retains_original(self):
        self.plan['identity']['funding_time_contract']='EXACT_MS_V1'
        event=self.event(self.left+10,rate='.0035',mark='123')
        source=self.acquire([event]);self.assertTrue(source['raw_replay_required'])
        self.assertEqual(source['time_resolution_contract'],'EXACT_MS_V1')
        binding=F.make_binding(self.stage,self.manifest,[self.pair])
        self.assertEqual(F.load_events(binding)[self.pair],[(self.left+10,.0035,123.)])
        del source['time_resolution_contract'];S.atomic(self.stage/'MANIFEST.json',self.manifest)
        with self.assertRaises(ValueError):F.load_events(binding)
        source['time_resolution_contract']='EXACT_MS_V1';S.atomic(self.stage/'MANIFEST.json',self.manifest)
        path=self.stage/source['pages'][0]['path'];original=path.read_bytes();path.unlink()
        with self.assertRaises((ValueError,OSError)):F.load_events(binding)
        path.write_bytes(original+b'x')
        with self.assertRaisesRegex(ValueError,'source_changed'):F.load_events(binding)

    def test_aligned_single_regular_does_not_require_raw_replay(self):
        self.plan['identity']['funding_time_contract']='EXACT_MS_V1'
        source=self.acquire([self.event(self.left)])
        self.assertFalse(source['raw_replay_required'])
        self.assertEqual(source['time_resolution_contract'],'EXACT_MS_V1')
        self.assertEqual(F.load_events(F.make_binding(self.stage,self.manifest,[self.pair]))[self.pair][0][0],self.left)

    def test_non_hour_event_without_raw_consumer_is_rejected(self):
        self.plan['identity']['funding_time_contract']='EXACT_MS_V1'
        self.plan['identity']['research_configuration']['value'].pop('mark_price_deviation')
        with self.assertRaisesRegex(ValueError,'requires_raw_replay'):
            self.acquire([self.event(self.left+10)])

    def test_declared_exact_contract_uses_existing_raw_consumer(self):
        value=self.plan['identity']['research_configuration']['value']
        value.pop('mark_price_deviation');value['funding_time_contract']='EXACT_MS_V1'
        self.plan['identity']['funding_time_contract']='EXACT_MS_V1'
        source=self.acquire([self.event(self.left+10)])
        self.assertTrue(source['raw_replay_required'])
        self.assertEqual(F.load_events(F.make_binding(self.stage,self.manifest,[self.pair]))[self.pair][0][0],self.left+10)

    def test_legacy_unmarked_capture_keeps_its_recorded_semantics(self):
        source=self.acquire([self.event(self.left+10)])
        self.assertNotIn('time_resolution_contract',source);self.assertFalse(source['raw_replay_required'])
        self.assertEqual(F.load_events(F.make_binding(self.stage,self.manifest,[self.pair]))[self.pair][0][0],self.left+10)

    def test_legacy_originals_stay_untyped_not_stock_verified(self):
        old=clock_tests.ResearchFundingClock();old.setUp();self.addCleanup(old.doCleanups)
        before=old.source.read_bytes()
        binding=F.make_binding(old.root,old.manifest,[old.pair])
        self.assertEqual(binding['pairs'][old.pair]['rate_type_coverage'],'LEGACY_NOT_STOCK_VERIFIED')
        self.assertEqual(old.source.read_bytes(),before)
        self.assertEqual(len(F.load_events(binding)[old.pair]),3)

    _install=clock_tests.ResearchFundingClock._install

    def test_two_types_feed_actual_sdk_trade_pnl_with_each_event_mark(self):
        self.open=datetime(2025,1,1,tzinfo=timezone.utc)
        end=self.open+timedelta(hours=1);ms=self.left+3600000
        events=[self.event(self.left),self.event(self.left,'Special','.02','110'),
                self.event(ms,'Regular','.01','120'),self.event(ms,'Special','.02','130')]
        self.acquire(events)
        # Reuse only the existing test's SDK disk-load substitution: fee model,
        # _run_funding_fees and LocalTrade.calc_profit remain actual SDK code.
        self.root,self.manifest=self.stage,self.manifest
        engine,_,_=self._install()
        self.addCleanup(LocalTrade.reset_trades)
        for short in (False,True):
            LocalTrade.reset_trades()
            trade=LocalTrade(pair=self.pair,amount=2.,is_short=short,open_date=self.open,
                open_rate=100.,stake_amount=200.,fee_open=0.,fee_close=0.,exchange='binance',
                trading_mode=TradingMode.FUTURES)
            engine._run_funding_fees(trade,self.open,force=True)
            self.assertEqual(trade.funding_fees,0.)
            engine._run_funding_fees(trade,end,force=True)
            expected=7.6 if short else -7.6
            self.assertAlmostEqual(trade.funding_fees,expected)
            self.assertAlmostEqual(trade.calc_profit(100.),expected)
            engine._run_funding_fees(trade,end,force=True)
            self.assertAlmostEqual(trade.funding_fees,expected)
            self.assertEqual(engine.exchange.calculate_funding_fees(
                engine.futures_data[self.pair],2.,short,end,end+timedelta(hours=1)),0.)
            # Actual SDK order close -> closed-trade ledger -> wallet balance.
            trade.orders=[Order(order_id='entry',ft_order_side=trade.entry_side,ft_is_open=False,
                status='closed',amount=2.,filled=2.,average=100.,price=100.,funding_fee=0.,
                order_filled_date=self.open),
                Order(order_id='exit',ft_order_side=trade.exit_side,ft_is_open=True,status='open',
                amount=2.,filled=0.,average=100.,price=100.)]
            trade.orders[-1].close_bt_order(end,trade)
            LocalTrade.add_bt_trade(trade)
            trade.close(100.,show_msg=False)
            LocalTrade.close_bt_trade(trade)
            wallet=Wallets.__new__(Wallets)
            wallet._config={'trading_mode':TradingMode.FUTURES}
            wallet._is_backtest=True;wallet._start_cap={'USDT':1000.};wallet._stake_currency='USDT'
            with patch.object(Trade,'use_db',False):wallet._update_dry()
            self.assertAlmostEqual(wallet.get_total('USDT'),1000.+expected)


if __name__=='__main__':unittest.main()
