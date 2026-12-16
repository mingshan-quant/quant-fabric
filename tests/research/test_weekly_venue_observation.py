from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from producer import macos_resident_host as H
from qf.research import pit_history as P
from producer import weekly_venue_observation as V


def market(floor):
    return dict(symbol='ETHUSDT',baseAsset='ETH',quoteAsset='USDT',marginAsset='USDT',
                status='TRADING',contractType='PERPETUAL',pricePrecision=6,quantityPrecision=4,
                orderTypes=['MARKET','LIMIT'],timeInForce=['GTC','IOC'],
                filters=[dict(filterType='MIN_NOTIONAL',notional=str(floor)),dict(filterType='PRICE_FILTER',minPrice='0.01',maxPrice='5000',tickSize='0.01'),
                         *[dict(filterType=k,minQty='0.001',maxQty='10000',stepSize='0.001')
                           for k in ('LOT_SIZE','MARKET_LOT_SIZE')]])


class WeeklyVenue(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name).resolve()
        self.root=self.home/'.local/state/quant-fabric/pit'
        self.root.mkdir(parents=True)
        P.atomic(self.root/'manifest.json',dict(symbols={},indexes={'in_progress':{'done':False}}))
        self.target=datetime(2026,12,16,tzinfo=timezone.utc)
        self.interval=900

    def record(self,target,*,floor=5,delay=-1,read=None):
        clocks=iter([target-timedelta(minutes=10),target-timedelta(seconds=300),target+timedelta(seconds=delay)])
        def public(url):
            self.assertEqual(url,V.URL)
            return P.canonical(dict(symbols=[market(floor)]))
        return V.observe(P,self.root,target.isoformat(),self.interval,clock=lambda:next(clocks),read=read or public)

    def test_actual_collector_preserves_observation_across_latest_replacement_and_gate(self):
        later=self.target+timedelta(hours=1)
        r=self.record(self.target)
        self.assertEqual(r['status'],'OBSERVED_BEFORE_BOUNDARY')
        self.assertEqual(r['original']['sha256'],json.loads((self.root/'manifest.json').read_bytes())['exchange_info']['sha256'])
        duplicate=V.observe(P,self.root,self.target.isoformat(),self.interval,read=lambda _:self.fail('repeat GET'))
        self.assertEqual(r,duplicate)
        missing=V.static_rules_for(P,self.root,[self.target,later],['ETHUSDT'],self.interval)
        self.assertEqual(missing['reason'],'NO_BOUNDARY_OBSERVATION')
        self.record(later,floor=100000)
        ref=V.static_rules_for(P,self.root,[self.target],['ETHUSDT'],self.interval)
        self.assertEqual(ref['status'],'STATIC_RULES_FOR_OBSERVED_ACTIONS')
        self.assertEqual(ref['members']['ETHUSDT']['filters'][0]['notional'],'5')
        rejected=V.static_rules_for(P,self.root,[self.target,later],['ETHUSDT'],self.interval)
        self.assertEqual(rejected['reason'],'TIME_VARYING_RULES_REQUIRE_DYNAMIC_REPLAY')
        (Path(r['original']['path'])).write_bytes(b'[]')
        self.assertEqual(V.read_at_boundary(P,self.root,self.target,['ETHUSDT'],self.interval)['status'],'UNKNOWN')

    def test_missing_late_failed_and_nonmatching_members_remain_unknown(self):
        def should_not_read(_): self.fail('backdated GET')
        missed=V.observe(P,self.root,self.target.isoformat(),900,clock=lambda:self.target+timedelta(seconds=1),read=should_not_read)
        self.assertEqual(missed['status'],'OUTSIDE_OBSERVATION_WINDOW')
        self.assertFalse(V.receipt_path(self.root,self.target).exists())
        self.assertEqual(self.record(self.target,delay=2)['status'],'LATE_OR_CLOCK_INVALID')
        self.assertEqual(V.read_at_boundary(P,self.root,self.target,['ETHUSDT'],900)['status'],'UNKNOWN')
        t=self.target+timedelta(hours=1);self.record(t)
        self.assertEqual(V.read_at_boundary(P,self.root,t,['ETHUSDT','SOLUSDT'],900)['symbols'],['SOLUSDT'])
        self.assertEqual(V.read_at_boundary(P,self.root,t,['ETHUSDT'],60)['status'],'UNKNOWN')
        incomplete=t+timedelta(minutes=10)
        damaged=market(5);damaged['filters'].pop()
        self.record(incomplete,read=lambda _:P.canonical(dict(symbols=[damaged])))
        self.assertEqual(V.static_rules_for(P,self.root,[incomplete],['ETHUSDT'],900)['reason'],'STATIC_SDK_FILTERS_INCOMPLETE')
        bad=t+timedelta(hours=1)
        def limited(_):raise HTTPError(V.URL,429,'fixture',{'Retry-After':'240'},None)
        response=self.record(bad,read=limited)
        self.assertEqual((response['status'],response['http_status'],response['retry_after_seconds']),('SOURCE_UNAVAILABLE',429,240))
        V.receipt_path(self.root,bad).write_text('[]')
        self.assertEqual(V.read_at_boundary(P,self.root,bad,['ETHUSDT'],900)['status'],'UNKNOWN')

    def test_book_receipt_preserves_partial_coverage_and_original_exchange_clocks(self):
        target=self.target
        times=iter(target-timedelta(seconds=seconds) for seconds in (4,3,1))
        def quote(symbol, seconds):
            return dict(symbol=symbol,time=int((target-timedelta(seconds=seconds)).timestamp()*1000),
                        bidPrice='2',askPrice='2.01',bidQty='20',askQty='30')
        quotes=[quote('ETHUSDT',2),quote('SOLUSDT',8),quote('BTCUSDT',0)]
        manifest=(self.root/'manifest.json').read_bytes()
        with P.locked(self.root):
            receipt=V.observe(P,self.root,target.isoformat(),5,source='bookTicker',
                              clock=lambda:next(times),read=lambda url:P.canonical(quotes))
        self.assertEqual(receipt['status'],'OBSERVED_BEFORE_BOUNDARY')
        self.assertEqual((self.root/'manifest.json').read_bytes(),manifest)
        view=V.read_quotes_at_boundary(P,self.root,target,['ETHUSDT','SOLUSDT','BTCUSDT','BNBUSDT'])
        self.assertEqual(view['status'],'PARTIAL_TOP_OF_BOOK')
        self.assertEqual(list(view['members']),['ETHUSDT'])
        self.assertEqual(view['gaps'],{'SOLUSDT':'weekly_book_stale_or_future',
                          'BTCUSDT':'weekly_book_stale_or_future','BNBUSDT':'MISSING'})
        self.assertEqual(view['raw_sha256'],receipt['original']['sha256'])
        self.assertEqual(V.read_at_boundary(P,self.root,target,['ETHUSDT'],900)['status'],'UNKNOWN')
        V.observe(P,self.root,target.isoformat(),5,source='bookTicker',read=lambda _:self.fail('repeat GET'))
        later=target+timedelta(hours=1)
        expired=V.observe(P,self.root,later.isoformat(),5,source='bookTicker',
            clock=lambda:later,read=lambda _:self.fail('backdated GET'))
        self.assertEqual(expired['status'],'OUTSIDE_OBSERVATION_WINDOW')

    def test_quote_uses_the_existing_host_child_even_while_the_archive_is_busy(self):
        release=self.home/'release';release.mkdir()
        source=Path(P.__file__).read_bytes()
        (release/'pit_history.py').write_bytes(source)
        observer=Path(V.__file__).read_text()
        fake="""def read_book_ticker(url):
    from time import time
    return json.dumps([dict(symbol='ETHUSDT',time=int(time()*1000),bidPrice='2',
                            askPrice='2.01',bidQty='20',askQty='30')]).encode()
def unused_read(url):"""
        observer=observer.replace('def read_book_ticker(url):',fake).encode()
        (release/'weekly_venue_observation.py').write_bytes(observer)
        now=datetime.now(timezone.utc)
        # Two hours out: the restarted job below also watches this target for
        # exchangeInfo with a 900 s lead, so a target one hour out made the test
        # fail whenever it ran in the last 15 minutes of an hour.
        later=(now+timedelta(hours=2)).replace(minute=0,second=0,microsecond=0)
        # The document is pinned to a full-hour decision in the release. Move
        # the test's clock close to it without sleeping or making a real GET.
        plan=dict(freeze_sha256='1'*64,targets_utc=[later.isoformat()])
        cfg=dict(root=str(self.root),files=1,workers=1,batches=2,interval_seconds=900,
                 source_sha256=P.digest(source),weekly_venue_sha256=P.digest(observer),
                 weekly_quote_schedule=plan)
        state={'pit_archive':{'next_at':time.time()+10_000}}
        with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',release):
            job=H.PublicPIT(cfg,state,lambda _:None,lambda:True)
            self.assertEqual(job.venue_quote_targets,[later.timestamp()])
            # The native subprocess consults real time, so use a short fixture
            # target after proving the loaded frozen schedule has the right shape.
            target=(datetime.now(timezone.utc)+timedelta(seconds=H.BOOK_QUOTE_LEAD_SECONDS)).replace(microsecond=0)
            job.venue_quote_targets=[target.timestamp()]
            job.child=Mock();job.child.poll.return_value=None
            job.tick()
            self.assertIsNotNone(job.venue_child)
            self.assertEqual(job.venue_child.wait(timeout=10),0)
            pending=state['pit_archive']['venue_pending']
            self.assertEqual((pending['source'],pending['target']),('bookTicker',target.isoformat()))
            restarted=H.PublicPIT(cfg,state,lambda _:None,lambda:True)
            restarted.tick()
            self.assertIsNone(state['pit_archive']['venue_pending'])
            self.assertEqual(state['pit_archive']['weekly_quote']['status'],'OBSERVED_BEFORE_BOUNDARY')
            self.assertEqual(state['pit_archive']['weekly_quote']['freeze_sha256'],plan['freeze_sha256'])
            self.assertEqual(V.read_quotes_at_boundary(P,self.root,target,['ETHUSDT'])['status'],
                             'OBSERVED_TOP_OF_BOOK')
            job.venue_child.communicate()

    def test_quote_throttle_holds_new_archive_requests_across_restart(self):
        release=self.home/'release';release.mkdir()
        collector=Path(P.__file__).read_bytes()
        (release/'pit_history.py').write_bytes(collector)
        observer=Path(V.__file__).read_text().replace(
            'def read_book_ticker(url):',
            "def read_book_ticker(url):\n"
            "    from urllib.error import HTTPError\n"
            "    raise HTTPError(url,429,'fixture',{'Retry-After':'3600'},None)\n"
            "def unused_read(url):",
        ).encode()
        (release/'weekly_venue_observation.py').write_bytes(observer)
        now=datetime.now(timezone.utc)
        target=(now+timedelta(seconds=H.BOOK_QUOTE_LEAD_SECONDS)).replace(microsecond=0)
        cfg=dict(root=str(self.root),files=1,workers=1,batches=2,interval_seconds=900,
                 source_sha256=P.digest(collector),weekly_venue_sha256=P.digest(observer),
                 weekly_quote_schedule=dict(freeze_sha256='1'*64,
                     targets_utc=[(now+timedelta(hours=1)).replace(minute=0,second=0,microsecond=0).isoformat()]))
        state={'pit_archive':{'next_at':now.timestamp()+1000}}
        with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',release):
            current=H.PublicPIT(cfg,state,lambda _:None,lambda:True)
            current.venue_quote_targets=[target.timestamp()]
            current.tick()
            self.assertEqual(current.venue_child.wait(timeout=10),0)
            current.venue_child.communicate()
            receipt=json.loads(V.receipt_path(self.root,target,'bookTicker').read_bytes())
            self.assertEqual((receipt['http_status'],receipt['retry_after_seconds']),(429,3600))
            recovered=H.PublicPIT(cfg,state,lambda _:None,lambda:True)
            recovered.tick()
            limit=datetime.fromisoformat(receipt['received_utc']).timestamp()+3600
            self.assertEqual(state['pit_archive']['venue_not_before'],limit)
            # Even a completed overlapping archive batch that advances its own
            # schedule does not let a new public request ignore Retry-After.
            state['pit_archive']['next_at']=0
            with patch.object(H.subprocess,'Popen',side_effect=AssertionError('new GET before expiry')):
                recovered.tick()
            self.assertEqual(state['pit_archive']['weekly_quote']['status'],'SOURCE_UNAVAILABLE')

    def freeze(self,bundle):
        freeze={'status':'PROSPECTIVE_COMPARISON_SPEC_FROZEN_AHEAD_OF_FIRST_OBSERVATION',
            'registered_utc':'2026-11-30T00:00:00Z','data':{'comparison':['2026-12-09T00:00:00Z','2027-01-27T00:00:00Z'],
            'warmup_start':'2026-11-24T23:00:00Z','fixed_30_constituents':['ETHUSDT']},
            'evaluation':{'recipes':[['mom',24,0,168,'0.2']]}}
        raw=P.canonical(freeze);pin=P.digest(raw);(bundle/(pin+'.json')).write_bytes(raw)
        return pin

    def test_frozen_resolver_requires_all_action_times_and_complete_original_markets(self):
        pin=self.freeze(self.home); spec=self.home/(pin+'.json')
        plan=P.WeeklyReplayInputs(spec,pin); after=plan.terminal+timedelta(days=1)
        early=V.resolve(P,self.root,spec,pin,900,[],after-timedelta(seconds=1))
        self.assertEqual(early['status'],'WAIT_TERMINAL_DAY')
        unresolved=V.resolve(P,self.root,spec,pin,900,[],after)
        self.assertEqual(unresolved['reason'],'NO_BOUNDARY_OBSERVATION')
        for i in range(8):
            for h in ((0,1) if i<7 else (0,)):
                self.record(plan.start+timedelta(weeks=i,hours=h))
        complete=V.resolve(P,self.root,spec,pin,900,[],after)
        self.assertEqual((complete['status'],len(complete['receipts'])),('STATIC_RULES_FOR_OBSERVED_ACTIONS',15))
        stop=(plan.start+timedelta(hours=26)).isoformat()
        extra=V.resolve(P,self.root,spec,pin,900,[stop],after)
        self.assertEqual((extra['reason'],extra['target']),('NO_BOUNDARY_OBSERVATION',stop))
        affected=dict(market(5),orderTypes=['LIMIT'])
        self.record(datetime.fromisoformat(stop),read=lambda _:P.canonical(dict(symbols=[affected])))
        self.assertEqual(V.resolve(P,self.root,spec,pin,900,[stop],after)['reason'],'TIME_VARYING_RULES_REQUIRE_DYNAMIC_REPLAY')
        invalid=V.resolve(P,self.root,spec,pin,900,[after.isoformat()],after)
        self.assertEqual(invalid['reason'],'ACTION_OUTSIDE_FROZEN_WINDOW')

    def test_same_host_starts_one_bounded_public_child_with_pinned_collector(self):
        # The actual program plus a local public transport replacing only HTTP.
        self.release=self.home/'release';bundle=self.release/'pit-weekly';bundle.mkdir(parents=True)
        source=Path(P.__file__).read_bytes()+b'\ndef read_url(url): return '+repr(P.canonical({'symbols':[market(5)]})).encode()+b'\n'
        (self.release/'pit_history.py').write_bytes(source)
        observer=Path(V.__file__).read_bytes();(self.release/'weekly_venue_observation.py').write_bytes(observer)
        pin=self.freeze(bundle)
        state={'pit_archive':{'next_at':time.time()+10_000}}
        config=dict(root=str(self.root),files=1,workers=1,batches=2,interval_seconds=900,
                    source_sha256=P.digest(source),weekly_replay_inputs=[pin],weekly_venue_sha256=P.digest(observer))
        with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.release):
            job=H.PublicPIT(config,state,lambda _:None,lambda:True)
            self.assertEqual(len(job.venue_targets),15)
            self.assertEqual(datetime.fromtimestamp(job.venue_targets[1],timezone.utc).hour,1)
            target=(datetime.now(timezone.utc)+timedelta(seconds=120)).replace(microsecond=0)
            job.venue_targets=[target.timestamp()]
            job.tick()
            self.assertIsNotNone(job.venue_child)
            self.assertEqual(job.venue_child.wait(timeout=10),0)
            job.tick()
            self.assertEqual(state['pit_archive']['weekly_venue']['status'],'OBSERVED_BEFORE_BOUNDARY')
            self.assertIsNone(job.venue_child)
            receipt=V.receipt_path(self.root,target)
            saved=receipt.stat().st_mtime_ns
            job.venue_after=0
            job.tick()
            self.assertEqual(receipt.stat().st_mtime_ns,saved)
            self.assertIsNone(job.venue_child)

    def test_restart_after_child_429_before_parent_poll_uses_actual_response_time(self):
        release=self.home/'release';bundle=release/'pit-weekly';bundle.mkdir(parents=True)
        replace="""def read_url(url):
    from urllib.error import HTTPError
    with open('fixture-requests','a') as f:print(url,file=f)
    raise HTTPError(url,429,'fixture',{'Retry-After':'3600'},None)
def unused_read(url):"""
        source=Path(P.__file__).read_text().replace('def read_url(url):',replace).encode()
        (release/'pit_history.py').write_bytes(source)
        observer=Path(V.__file__).read_bytes();(release/'weekly_venue_observation.py').write_bytes(observer)
        seed=self.freeze(bundle)
        now=datetime.now(timezone.utc)
        state={'pit_archive':{'next_at':0}}
        cfg=dict(root=str(self.root),files=1,workers=1,batches=2,interval_seconds=900,
                 source_sha256=P.digest(source),weekly_replay_inputs=[seed],weekly_venue_sha256=P.digest(observer),
                 closed_day_feed=dict(start_utc=(now-timedelta(days=1)).date().isoformat(),symbols=['ETHUSDT']))
        with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',release):
            original=H.PublicPIT(cfg,state,lambda _:None,lambda:True)
            target=(now+timedelta(seconds=120)).replace(microsecond=0)
            original.venue_targets=[target.timestamp()]
            original.tick()
            self.assertEqual(original.venue_child.wait(timeout=10),0)
            receipt=json.loads(V.receipt_path(self.root,target).read_bytes())
            self.assertEqual(receipt['http_status'],429)
            # No parent collect/finish. Persisted state can be read even if the
            # optional future sampling configuration is removed before restart.
            cfg.pop('weekly_venue_sha256')
            with patch.object(H.subprocess,'Popen',side_effect=AssertionError('new GET before expiry')):
                recovered=H.PublicPIT(cfg,state,lambda _:None,lambda:True)
                recovered.tick()
                expected=datetime.fromisoformat(receipt['received_utc']).timestamp()+3600
                self.assertEqual(state['pit_archive']['venue_not_before'],expected)
                self.assertEqual(state['pit_archive']['next_at'],expected)
                self.assertIsNone(state['pit_archive']['venue_pending'])
                recovered.tick()
                self.assertEqual(state['pit_archive']['venue_not_before'],expected)
            self.assertEqual((self.root/'fixture-requests').read_text().splitlines(),[V.URL])
            original.venue_child.communicate()

    def test_explicit_price_bounds_and_semantic_enum_order(self):
        first=market(5)
        self.record(self.target,read=lambda _:P.canonical({'symbols':[first]}))
        later=self.target+timedelta(hours=1);permuted=market(5)
        permuted['orderTypes'].reverse();permuted['timeInForce'].reverse()
        self.record(later,read=lambda _:P.canonical({'symbols':[permuted]}))
        self.assertEqual(V.static_rules_for(P,self.root,[self.target,later],['ETHUSDT'],900)['status'],'STATIC_RULES_FOR_OBSERVED_ACTIONS')
        for i,bound in enumerate(('minPrice','maxPrice','tickSize'),start=1):
            target=later+timedelta(hours=i)
            incomplete=market(5);price=next(f for f in incomplete['filters'] if f['filterType']=='PRICE_FILTER')
            del price[bound]
            self.record(target,read=lambda _:P.canonical({'symbols':[incomplete]}))
            self.assertEqual(V.static_rules_for(P,self.root,[target],['ETHUSDT'],900)['reason'],'STATIC_SDK_FILTERS_INCOMPLETE')
        target=later+timedelta(hours=4);explicit=market(5)
        price=next(f for f in explicit['filters'] if f['filterType']=='PRICE_FILTER')
        price.update(minPrice='0',maxPrice='0')
        self.record(target,read=lambda _:P.canonical({'symbols':[explicit]}))
        self.assertEqual(V.static_rules_for(P,self.root,[target],['ETHUSDT'],900)['status'],'STATIC_RULES_FOR_OBSERVED_ACTIONS')
        target+=timedelta(hours=1);price['tickSize']='0'
        self.record(target,read=lambda _:P.canonical({'symbols':[explicit]}))
        self.assertEqual(V.static_rules_for(P,self.root,[target],['ETHUSDT'],900)['reason'],'STATIC_SDK_ZERO_PRICE_TICK')
