"""Acquisition originals and actual existing journal; network is an explicit fixture.

Synthetic prices are known-answer engineering inputs, never alpha evidence.
Separate public readback records are produced by the same CLI, not this fixture.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import io
import importlib.util
import json
import multiprocessing
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from xml.sax.saxutils import escape
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'core/producer'), str(ROOT/'core/runner'), str(ROOT)]
from producer import pit_history as P
from producer import freqai_research as F
from producer import freqai_historical_run as N
from producer import public_market_proxy_v1 as Public


def registration_worker(queue, barrier, runtime, name, spec, actual_entry=None, direct=False):
    """Separate processes use the real Core flock and append-only file."""
    try:
        barrier.wait(timeout=15)
        if direct:
            result=F.append_trial(runtime,name,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
        elif actual_entry is None:
            result=P._register_ready(runtime,name,spec)
        else:
            root,template,args=actual_entry
            deadline=time.monotonic()+15
            while True:
                try:
                    result=P.register_native(root,runtime,template,**args)
                    break
                except BlockingIOError:
                    # The separate input projection has its own nonblocking
                    # lock. Retry contention only; never retry a journal error.
                    if time.monotonic()>=deadline:raise
                    time.sleep(.02)
        queue.put(dict(ok=True,result=result))
    except BaseException as error:
        queue.put(dict(ok=False,type=type(error).__name__,reason=str(error)))


class PublicFixture:
    def __init__(self, symbols=('BTCUSDT', 'OLDUSDT', '币安人生USDT')):
        self.symbols = symbols
        self.calls = Counter()
        self.failures = {}
        self.zips = {}

    def read(self, url):
        self.calls[url] += 1
        if url in self.failures:
            raise self.failures[url]
        if url.startswith(P.INDEX):
            query = parse_qs(urlsplit(url).query)
            prefix = query['prefix'][0]
            second = 'continuation-token' in query
            chosen = self.symbols[1:] if second else self.symbols[:1]
            body = ''.join('<CommonPrefixes><Prefix>'+escape(prefix+s+'/')+'</Prefix></CommonPrefixes>' for s in chosen)
            return ('<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                '<Prefix>'+escape(prefix)+'</Prefix><IsTruncated>'+('false' if second else 'true')+'</IsTruncated>'
                +('' if second else '<NextContinuationToken>page/2+</NextContinuationToken>')+body+'</ListBucketResult>').encode()
        key = unquote(url.removeprefix(P.ARCHIVE)).removesuffix('.CHECKSUM')
        if key not in self.zips:
            self.zips[key] = self.archive(key)
        raw = self.zips[key]
        return (P.digest(raw)+'  '+Path(key).name+'\n').encode() if url.endswith('.CHECKSUM') else raw

    def archive(self, key):
        # Calendar-wide originals allow the same reader to test a partial day
        # and the full frozen 2025 research interval without fabricating gaps.
        pieces = key.split('/')
        period, kind = pieces[3], pieces[4]
        stamp = Path(key).stem[-(7 if period == 'monthly' else 10):]
        at = datetime.strptime(stamp, '%Y-%m' if period == 'monthly' else '%Y-%m-%d').replace(tzinfo=timezone.utc)
        end = ((at.replace(day=28)+timedelta(days=4)).replace(day=1)
               if period == 'monthly' else at+timedelta(days=1))
        rows = []
        funding = kind == 'fundingRate'
        while at < end:
            t = int(at.timestamp()*1000)
            rows.append(f'{t+15},8,0.0001' if funding else
                        f'{t},100,110,90,101,5,{t+3599999},500,5,1,100,0')
            at += timedelta(hours=8 if funding else 1)
        header = ('calc_time,funding_interval_hours,last_funding_rate' if funding else
                  'open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore')
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr(Path(key).name.removesuffix('.zip')+'.csv', header+'\n'+'\n'.join(rows)+'\n')
        return stream.getvalue()


class Acquisition(unittest.TestCase):
    def test_closed_day_public_originals_resume_without_publishing_a_gap(self):
        start = P.clock('2026-11-28T00:00:00Z')
        end = start + 86_400_000
        now = datetime(2026, 11, 29, 0, 0, 5, tzinfo=timezone.utc)
        calls = []
        gap = True

        def market(url):
            query = parse_qs(urlsplit(url).query)
            symbol, = query['symbol']
            self.assertEqual(query['startTime'], [str(start)])
            self.assertEqual(query['endTime'], [str(end - 1)])
            calls.append((symbol, urlsplit(url).path))
            if urlsplit(url).path.endswith('/fundingRate'):
                return P.canonical([dict(symbol=symbol, fundingTime=start+5, fundingRate='0.0001',
                                         markPrice='100', rateType='Regular'),
                                    dict(symbol=symbol, fundingTime=start+5, fundingRate='0.001',
                                         markPrice='100', rateType='Special')])
            hours = range(23 if gap and symbol=='SOLUSDT' else 24)
            return P.canonical([[t,'100','101','99','100','0',t+3_600_000-1,'0',0,'0','0','0']
                                for t in (start + h*3_600_000 for h in hours)])

        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            result=P.collect_closed_day(root,'2026-11-28',['ETHUSDT','SOLUSDT'],read=market,now=now)
            self.assertFalse(result['complete']);self.assertEqual(result['symbols']['SOLUSDT']['state'],'DEFERRED')
            assets=root/'closed-days/2026-11-28'
            self.assertFalse((assets/'SOLUSDT.json').exists())
            eth=assets/'ETHUSDT.json'; original=eth.read_bytes()
            gap=False;calls.clear()
            result=P.collect_closed_day(root,'2026-11-28',['ETHUSDT','SOLUSDT'],read=market,now=now)
            self.assertTrue(result['complete']);self.assertEqual([s for s,_ in calls],['SOLUSDT']*3)
            self.assertEqual(eth.read_bytes(),original)
            with self.assertRaisesRegex(ValueError,'pit_day_not_closed_utc'):
                P.collect_closed_day(root,'2026-11-29',['ETHUSDT'],read=market,now=now)
            self.assertEqual(json.loads(original)['originals']['fundingRate']['rows'],2)

    def test_closed_day_venue_throttle_stops_other_symbols_and_preserves_delay(self):
        now = datetime(2026, 11, 29, 0, 0, 5, tzinfo=timezone.utc)
        calls = []

        def throttle(url):
            calls.append(url)
            raise HTTPError(url, 429, 'limited', {'Retry-After': '600'}, None)

        report = P.collect_closed_day(self.root, '2026-11-28', ['ETHUSDT', 'SOLUSDT'],
                                      read=throttle, now=now)
        self.assertEqual(len(calls), 1)
        self.assertEqual(report['symbols'], {'ETHUSDT': {
            'state': 'DEFERRED', 'kind': 'klines', 'error': 'HTTPError',
            'http_status': 429, 'retry_after_seconds': 600,
        }})
        self.assertFalse(report['complete'])
        self.assertFalse((self.root/'closed-days'/'2026-11-28').exists())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()/'inputs'
        self.source = PublicFixture()
        P.initialize(self.root, '2025-01-01T00:00:00Z', '2025-01-02T00:00:00Z', candle_archive='daily')

    def state(self):
        return json.loads((self.root/'manifest.json').read_bytes())

    def discover(self):
        return P.discover(self.root, requests=100, read=self.source.read)

    def test_paginated_unicode_and_retired_candidates_resume_without_current_whitelist(self):
        first = P.discover(self.root, requests=1, read=self.source.read)
        self.assertFalse(first['enumeration_complete'])
        self.assertEqual(first['symbol_count'], 1)
        self.assertEqual(first['expected_tasks'], 0)
        result = self.discover()
        self.assertTrue(result['enumeration_complete'])
        self.assertEqual((result['symbol_count'],result['listing_pages'],result['expected_tasks']), (3,10,9))
        before = self.source.calls.copy()
        self.discover()
        self.assertEqual(self.source.calls, before)
        self.assertIn('OLDUSDT', self.state()['symbols'])
        self.assertIn('币安人生USDT', self.state()['symbols'])
        self.assertTrue(all(v=='DEFER_NOT_FAILED' for v in
                            [s['pit_eligibility'] for s in self.state()['symbols'].values()]))
        with self.assertRaisesRegex(ValueError, 'resume_configuration_changed'):
            P.initialize(self.root, '2025-01-01T00:00:00Z','2025-01-03T00:00:00Z')

    def test_three_then_six_real_files_resume_and_raw_funding_jitter_survives(self):
        self.discover()
        a = P.collect(self.root, files=3, read=self.source.read)
        self.assertEqual(a['tasks'], {'ACQUIRED':3,'PENDING':6})
        b = P.collect(self.root, files=6, read=self.source.read)
        self.assertEqual(b['tasks'], {'ACQUIRED':9})
        before = self.source.calls.copy()
        P.collect(self.root, files=6, read=self.source.read)
        self.assertEqual(self.source.calls, before)
        task = next(t for t in self.state()['tasks'].values() if t['kind']=='fundingRate')
        raw = json.loads(P.pinned(task['selected']))
        self.assertEqual(raw[0][0], P.clock('2025-01-01T00:00:00Z')+15)
        self.assertEqual(task['coverage']['event_coverage'],'UNKNOWN_NO_FIXED_8H_ASSUMPTION')
        out = P.export_native(self.root, ['BTC/USDT:USDT','OLD/USDT:USDT'])
        self.assertEqual(len(out['data_files']),6)
        funding = json.loads(gzip.decompress((Path(out['datadir'])/'futures/BTC_USDT_USDT-1h-funding_rate.json.gz').read_bytes()))
        self.assertEqual(funding[0], [P.clock('2025-01-01T00:00:00Z'),.0001])
        self.assertEqual(out['pit_eligibility'], 'DEFER_NOT_FAILED')
        self.assertTrue(any('%E5' in url for url in self.source.calls))

    def test_bounded_batches_keep_checkpoints_and_stop_on_new_retryable_failure(self):
        self.discover()
        keys = list(self.state()['tasks'])
        missing = P.ARCHIVE + quote(keys[0]) + '.CHECKSUM'
        interrupted = P.ARCHIVE + quote(keys[2]) + '.CHECKSUM'
        self.source.failures[missing] = HTTPError(missing, 404, 'fixture missing', None, None)
        self.source.failures[interrupted] = TimeoutError('fixture timed out')
        first = P.collect(self.root, files=2, workers=2, batches=4, read=self.source.read)
        self.assertEqual(first['batches'], [{'MISSING': 1, 'ACQUIRED': 1},
                                           {'RETRYABLE_ERROR': 1, 'ACQUIRED': 1}])
        before = self.state()['tasks']
        self.assertEqual(first['tasks'], {'MISSING': 1, 'ACQUIRED': 2, 'RETRYABLE_ERROR': 1, 'PENDING': 5})
        calls_before = self.source.calls.copy()
        with self.assertRaisesRegex(ValueError, 'pit_retry_is_single_batch'):
            P.collect(self.root, files=2, batches=2, retry=True, read=self.source.read)
        self.assertEqual(self.source.calls, calls_before)

        resumed = P.collect(self.root, files=2, workers=2, batches=4, read=self.source.read)
        self.assertEqual(resumed['batches'], [{'ACQUIRED': 2}, {'ACQUIRED': 2}, {'ACQUIRED': 1}])
        self.assertEqual(resumed['tasks'], {'MISSING': 1, 'ACQUIRED': 7, 'RETRYABLE_ERROR': 1})
        after = self.state()['tasks']
        for key in keys[:4]:
            self.assertEqual(after[key], before[key])
        self.assertTrue(all(self.source.calls[url] == count for url, count in calls_before.items()))
        for key in keys:
            checkpoint = self.root / 'receipts' / (P.digest(key.encode()) + '.json')
            self.assertEqual(json.loads(checkpoint.read_bytes()), {'key': key, 'task': after[key]})

    def test_multi_batch_run_owns_the_original_lock_between_commits(self):
        self.discover()
        collect_batch = P._collect_batch
        checkpoints = []

        def verify_lock(*args, **kwargs):
            result = collect_batch(*args, **kwargs)
            with self.assertRaises(BlockingIOError):
                with P.locked(self.root):
                    self.fail('another collector acquired the original lock mid-invocation')
            checkpoints.append(result[0]['tasks']['ACQUIRED'])
            return result

        with patch.object(P, '_collect_batch', new=verify_lock):
            before = P.digest((self.root/'manifest.json').read_bytes())
            recorded = []
            def record(report):
                with self.assertRaises(BlockingIOError):
                    with P.locked(self.root):
                        self.fail('batch receipt was outside the collector lock')
                recorded.append(report)
            result = P.collect(self.root, files=2, workers=2, batches=2, read=self.source.read, record=record)
        self.assertEqual(checkpoints, [2, 4])
        self.assertEqual(recorded, [result])
        self.assertEqual(result['manifest_before_sha256'], before)
        self.assertEqual(result['manifest_after_sha256'], P.digest((self.root/'manifest.json').read_bytes()))
        with P.locked(self.root):
            self.assertEqual(sum(task['state']=='PENDING' for task in self.state()['tasks'].values()), 5)
            receipt = self.root/'runtime-state/PIT_LAST_COLLECT.json'
            busy = subprocess.run([sys.executable, '-B', '-m', 'producer.pit_history',
                                   '--root', str(self.root), 'collect', '--batches', '2',
                                   '--host-receipt', str(receipt), '--host-attempt', 'a'*64],
                                  cwd=ROOT, capture_output=True, text=True, timeout=5)
        self.assertEqual(busy.returncode, 75)
        self.assertEqual(busy.stderr.strip(), 'PIT_ACQUIRE_BUSY')
        self.assertEqual(busy.stdout, '')
        self.assertEqual(json.loads(receipt.read_text()), {'attempt':'a'*64, 'exit_code':75})

    def test_host_budget_completes_a_market_before_spreading_to_all_funding(self):
        self.discover()
        snapshots = []

        def record(report):
            snapshots.append({(task['symbol'], task['kind']) for task in self.state()['tasks'].values()
                              if task['state'] == 'ACQUIRED'})

        first = P.collect(self.root, files=2, workers=2, batches=2,
                          read=self.source.read, record=record)
        self.assertEqual({kind for symbol, kind in snapshots[0] if symbol == 'BTCUSDT'},
                         {'fundingRate', 'klines', 'markPriceKlines'})
        self.assertEqual(len(snapshots[0]), 4)
        second = P.collect(self.root, files=2, workers=2, batches=2,
                           read=self.source.read, record=record)
        self.assertEqual(second['manifest_before_sha256'], first['manifest_after_sha256'])
        self.assertEqual(len(snapshots[1] - snapshots[0]), 4)
        self.assertTrue(all(count == 1 for url, count in self.source.calls.items()
                            if url.startswith(P.ARCHIVE)))

    def test_interrupted_original_publication_does_not_leave_a_truncated_object(self):
        raw = b'original public archive bytes'
        path = self.root/'objects'/(P.digest(raw)+'.zip')
        with patch.object(P.os, 'link', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            P.original(self.root, raw, '.zip')
        self.assertFalse(path.exists())
        self.assertEqual(P.pinned(P.original(self.root, raw, '.zip')), raw)
        path.write_bytes(raw[:4])
        with self.assertRaisesRegex(ValueError, 'pit_original_changed'):
            P.original(self.root, raw, '.zip')
        self.assertEqual(path.read_bytes(), raw[:4])

    def test_missing_and_checksum_failure_are_not_zero_funding_or_success(self):
        self.discover()
        first = next(iter(self.state()['tasks']))
        url = P.ARCHIVE+first+'.CHECKSUM'
        self.source.failures[url] = HTTPError(url,404,'fixture missing',None,None)
        result = P.collect(self.root, files=1, read=self.source.read)
        self.assertEqual(result['tasks']['MISSING'],1)
        with self.assertRaisesRegex(ValueError,'export_incomplete'):
            P.export_native(self.root, ['BTC/USDT:USDT'])
        before = self.source.calls[url]
        P.collect(self.root, files=20, read=self.source.read)
        self.assertEqual(self.source.calls[url],before)
        self.source.failures.clear()
        P.collect(self.root, files=1, retry=True, read=self.source.read)
        self.assertEqual(P.summary(self.state())['tasks'], {'ACQUIRED':9})
        task = next(iter(self.state()['tasks'].values()))
        Path(task['originals']['archive']['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'pin_changed'):
            P.export_native(self.root, ['BTC/USDT:USDT'])

    def test_delisted_market_cutoff_uses_only_relevant_originals(self):
        root = self.root.parent / 'delisted'
        symbol = 'OLDUSDT'
        pair = 'OLD/USDT:USDT'
        P.initialize(root, '2025-01-30T00:00:00Z', '2025-02-02T00:00:00Z')
        public = PublicFixture(symbols=(symbol,))
        P.discover(root, requests=100, read=public.read)
        manifest = root / 'manifest.json'
        state = P.load_manifest(root)
        delivery = P.clock('2025-01-30T09:00:00Z')
        state['symbols'][symbol].update(contract_type='PERPETUAL',
            current_metadata=dict(status='SETTLING', deliveryDate=delivery))
        february = next(key for key, task in state['tasks'].items()
                        if task['kind']=='fundingRate' and '2025-02' in key)
        missing_url = P.ARCHIVE + february + '.CHECKSUM'
        public.failures[missing_url] = HTTPError(missing_url, 404, 'after delivery', None, None)
        P.atomic(manifest, state)
        P.collect(root, files=6, read=public.read)

        # Complete January inputs up to a terminal open must be independently
        # readable even though the post-delivery funding archive is absent.
        cutoff = delivery - 3600000
        exported = P.export_native(root, [pair], cutoff_ms=cutoff)
        raw = Path(exported['datadir']) / 'futures/OLD_USDT_USDT-1h-futures.json.gz'
        rows = json.loads(gzip.decompress(raw.read_bytes()))
        self.assertEqual(rows[-1], [cutoff, 100., 100., 100., 100., 0])
        self.assertEqual(exported['pit_eligibility'], 'DEFER_NOT_FAILED')
        original = P.load_manifest(root)
        self.assertEqual(original['tasks'][february]['state'], 'MISSING')
        for invalid in (delivery, delivery + 3600000, None):
            with self.subTest(cutoff=invalid):
                with self.assertRaisesRegex(ValueError, 'pit_native_beyond_recorded_delivery'):
                    P.export_native(root, [pair], cutoff_ms=invalid)
        january = next(task for task in original['tasks'].values()
                       if task['kind']=='fundingRate' and task['state']=='ACQUIRED')
        Path(january['selected']['path']).write_bytes(b'[]')
        with self.assertRaisesRegex(ValueError, 'pit_pin_changed'):
            P.export_native(root, [pair], cutoff_ms=cutoff)

    def test_killed_batch_uses_one_durable_receipt_and_no_duplicate_network_fetch(self):
        self.discover()
        writer = P.atomic
        def killed(path, value):
            writer(path, value)
            if Path(path).parent.name == 'receipts':
                raise KeyboardInterrupt('TEST crash after receipt before manifest checkpoint')
        with patch.object(P,'atomic',side_effect=killed),self.assertRaises(KeyboardInterrupt):
            P.collect(self.root,files=1,read=self.source.read)
        self.assertEqual(P.summary(self.state())['tasks'],{'PENDING':9})
        self.assertEqual(P.summary(P.load_manifest(self.root,recover=True))['tasks'],{'ACQUIRED':1,'PENDING':8})
        calls=self.source.calls.copy()
        with patch.object(P,'atomic',wraps=writer) as writes:
            P.collect(self.root,files=8,read=self.source.read)
        for url,count in calls.items():self.assertEqual(self.source.calls[url],count)
        self.assertEqual(sum(Path(c.args[0]).name=='manifest.json' for c in writes.call_args_list),1)
        self.assertEqual(len(list((self.root/'receipts').glob('*.json'))),9)

    def test_parallel_reads_share_original_order_and_recovery(self):
        self.discover()
        keys = list(self.state()['tasks'])[:2]
        checks = {P.ARCHIVE + key + '.CHECKSUM' for key in keys}
        together = threading.Barrier(2)
        checked = set()
        owner = threading.get_ident()
        written = []
        writer = P.atomic

        def read(url):
            if url in checks and url not in checked:
                checked.add(url)
                together.wait(timeout=2)
            return self.source.read(url)

        def stop_after_first_receipt(path, value):
            self.assertEqual(threading.get_ident(), owner)
            writer(path, value)
            if Path(path).parent.name == 'receipts':
                written.append(value['key'])
                raise KeyboardInterrupt('after receipt')

        with patch.object(P, 'atomic', side_effect=stop_after_first_receipt):
            with self.assertRaises(KeyboardInterrupt):
                P.collect(self.root, files=2, workers=2, read=read)
        self.assertEqual(checked, checks)
        self.assertEqual(written, keys[:1])
        first = P.ARCHIVE + keys[0]
        before = self.source.calls.copy()
        # The next read sees the committed first receipt despite the old
        # manifest. A missing second archive keeps its own failure and count.
        missing = P.ARCHIVE + keys[1] + '.CHECKSUM'
        self.source.failures[missing] = HTTPError(missing, 404, 'fixture absent', None, None)
        P.collect(self.root, files=2, workers=2, read=self.source.read)
        state = self.state()['tasks']
        self.assertEqual(self.source.calls[first], before[first])
        self.assertEqual(self.source.calls[first + '.CHECKSUM'], before[first + '.CHECKSUM'])
        self.assertEqual(state[keys[0]]['state'], 'ACQUIRED')
        self.assertEqual((state[keys[1]]['state'], state[keys[1]]['attempts']), ('MISSING', 1))

    def test_mismatch_and_transport_error_can_retry_without_advancing_input_state(self):
        self.discover()
        key = next(iter(self.state()['tasks']))
        source = self.source.read
        def corrupt(url):
            return b'not the checksum-bound archive' if url==P.ARCHIVE+key else source(url)
        result = P.collect(self.root, files=1, read=corrupt)
        self.assertEqual(result['tasks']['RETRYABLE_ERROR'],1)
        self.assertEqual(self.state()['tasks'][key]['error']['reason'],'pit_checksum_mismatch')
        P.collect(self.root, files=20, retry=True, read=source)
        self.assertEqual(P.summary(self.state())['tasks'], {'ACQUIRED':9})

    def test_exact_missing_candle_range_is_disclosed_and_export_blocks(self):
        self.discover()
        key = next(k for k,t in self.state()['tasks'].items() if t['kind']=='klines')
        raw = self.source.archive(key)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name=z.namelist()[0];lines=z.read(name).splitlines();del lines[6]
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED)as z:z.writestr(name,b'\n'.join(lines)+b'\n')
        self.source.zips[key]=stream.getvalue()
        P.collect(self.root, files=9, read=self.source.read)
        task=self.state()['tasks'][key];start=P.clock('2025-01-01T00:00:00Z')
        self.assertEqual(task['coverage']['gaps'],[[start+5*3600000,start+6*3600000]])
        with self.assertRaisesRegex(ValueError,'export_incomplete'):
            P.export_native(self.root,['BTC/USDT:USDT'])

    def monthly_mark_with_gap(self):
        root = self.root.parent/'monthly'
        self.source = PublicFixture(symbols=('BTCUSDT',))
        P.initialize(root, '2025-01-01T00:00:00Z', '2025-01-03T00:00:00Z')
        P.discover(root, requests=100, read=self.source.read)
        month = 'data/futures/um/monthly/markPriceKlines/BTCUSDT/1h/BTCUSDT-1h-2025-01.zip'
        day = 'data/futures/um/daily/markPriceKlines/BTCUSDT/1h/BTCUSDT-1h-2025-01-01.zip'
        raw = self.source.archive(month)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name, = z.namelist()
            lines = z.read(name).splitlines()
        del lines[6:8]
        storage = io.BytesIO()
        with zipfile.ZipFile(storage, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, b'\n'.join(lines)+b'\n')
        self.source.zips[month] = storage.getvalue()
        P.collect(root, files=3, read=self.source.read)
        return root, month, day

    def test_monthly_missing_hours_use_one_daily_archive_with_originals_and_same_budget(self):
        root, month, day = self.monthly_mark_with_gap()
        start = P.clock('2025-01-01T00:00:00Z')
        until = P.clock('2025-01-03T00:00:00Z')
        entries = P.load_manifest(root)['tasks']
        self.assertEqual(entries[day]['repairs_monthly'], month)
        self.assertEqual(entries[day]['state'], 'PENDING')
        pins = deepcopy(entries[month])
        self.assertEqual(pins['coverage']['rows'], 46)
        with self.assertRaisesRegex(ValueError, 'export_incomplete'):
            P.export_native(root, ['BTC/USDT:USDT'])
        old_calls = self.source.calls.copy()
        P.collect(root, files=1, read=self.source.read)
        self.assertEqual(self.source.calls-old_calls,
                         Counter({P.ARCHIVE+day:1, P.ARCHIVE+day+'.CHECKSUM':1}))
        available = P.load_manifest(root)
        self.assertEqual(available['tasks'][month], pins)
        self.assertEqual(available['tasks'][day]['state'], 'ACQUIRED')
        self.assertEqual(available['tasks'][day]['coverage']['rows'], 24)
        output = P.export_native(root, ['BTC/USDT:USDT'])
        exported = Path(output['datadir'])/'futures'/'BTC_USDT_USDT-1h-mark.json.gz'
        rows = json.loads(gzip.decompress(exported.read_bytes()))
        self.assertEqual([row[0] for row in rows], list(range(start, until, 3600000)))
        self.assertEqual(rows[5][1:], [100.,110.,90.,101.,5.])
        self.assertEqual(output['settlement_mark'], 'UNKNOWN')
        cutoff = P.export_native(root, ['BTC/USDT:USDT'], cutoff_ms=start+5*3600000)
        limited = Path(cutoff['datadir'])/'futures'/exported.name
        frozen = json.loads(gzip.decompress(limited.read_bytes()))
        self.assertEqual(frozen[-1], [start+5*3600000, 100.,100.,100.,100.,0])
        proof = json.loads(P.pinned(output['evidence']))
        self.assertEqual(proof['tasks'][day]['originals'], available['tasks'][day]['originals'])
        old_calls = self.source.calls.copy()
        self.assertEqual(P.collect(root, files=8, read=self.source.read)['tasks'], {'ACQUIRED':4})
        self.assertEqual(self.source.calls, old_calls)
        self.assertEqual(P.export_native(root, ['BTC/USDT:USDT']), output)

    def test_missing_daily_object_and_divergent_overlap_keep_export_incomplete(self):
        root, month, day = self.monthly_mark_with_gap()
        url = P.ARCHIVE+day+'.CHECKSUM'
        self.source.failures[url] = HTTPError(url, 404, 'fixture absent', None, None)
        result = P.collect(root, files=1, read=self.source.read)
        self.assertEqual(result['tasks'], {'ACQUIRED':3, 'MISSING':1})
        with self.assertRaisesRegex(ValueError, 'export_incomplete'):
            P.export_native(root, ['BTC/USDT:USDT'])
        raw = self.source.archive(day)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name, = z.namelist()
            header, first, tail = z.read(name).split(b'\n', 2)
        storage = io.BytesIO()
        with zipfile.ZipFile(storage, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, header+b'\n'+first.replace(b',101,', b',102,')+b'\n'+tail)
        self.source.failures.clear()
        self.source.zips[day] = storage.getvalue()
        P.collect(root, files=1, retry=True, read=self.source.read)
        self.assertEqual(P.load_manifest(root)['tasks'][day]['failed_attempts'], 1)
        with self.assertRaisesRegex(ValueError, 'pit_native_daily_overlap_conflict'):
            P.export_native(root, ['BTC/USDT:USDT'])

    def test_current_exchange_info_451_does_not_erase_retired_denominator(self):
        self.discover()
        before=deepcopy(self.state()['symbols'])
        def unavailable(url):raise HTTPError(url,451,'fixture unavailable',None,None)
        receipt=P.observe_current_exchange_info(self.root,read=unavailable)
        self.assertEqual((receipt['state'],receipt['http_status']),('UNAVAILABLE',451))
        self.assertEqual(self.state()['symbols'],before)

    def test_new_perpetual_without_archive_is_added_as_pending_not_backdated(self):
        self.discover()
        source=P.canonical(dict(symbols=[dict(symbol='NEWUSDT',contractType='PERPETUAL',status='TRADING')]))
        P.observe_current_exchange_info(self.root,read=lambda url:source)
        state=self.state()
        self.assertEqual(len(state['symbols']),4)
        self.assertEqual(state['symbols']['NEWUSDT']['archive_prefixes'],[])
        self.assertEqual(state['symbols']['NEWUSDT']['pit_eligibility'],'DEFER_NOT_FAILED')
        self.assertEqual(P.summary(state)['tasks'],{'PENDING':12})

    def test_tradfi_current_metadata_adds_missing_archive_symbols_without_backdating(self):
        self.discover()
        before=deepcopy(self.state()['symbols'])
        rows=[dict(symbol=symbol,contractType='TRADIFI_PERPETUAL',status='TRADING',
                   quoteAsset='USDT',marginAsset='USDT') for symbol in ('XAUUSDT','XAGUSDT')]
        rows += [dict(symbol='DELIVERYUSDT',contractType='CURRENT_QUARTER',status='TRADING'),
                 dict(symbol='UNKNOWNUSDT',contractType='UNKNOWN',status='TRADING')]
        source=P.canonical(dict(symbols=rows))
        receipt=P.observe_current_exchange_info(self.root,read=lambda url:source)
        state=self.state()
        self.assertEqual(receipt['state'],'OBSERVED_CURRENT_ONLY')
        self.assertEqual(set(state['symbols']),set(before)|{'XAUUSDT','XAGUSDT'})
        for symbol,item in before.items():
            self.assertEqual(state['symbols'][symbol],item)
        for row in rows[:2]:
            item=state['symbols'][row['symbol']]
            self.assertEqual(item['contract_type'],'TRADIFI_PERPETUAL')
            self.assertEqual(item['current_metadata'],row)
            self.assertEqual(item['archive_prefixes'],[])
            self.assertEqual(item['pit_eligibility'],'DEFER_NOT_FAILED')
        self.assertEqual(P.summary(state)['tasks'],{'PENDING':15})

    def template(self):
        template=self.root/'plan.json'
        names=set(N.SOURCES)-{'producer/freqai_historical_strategy.py','producer/freqai_multi_target_strategy.py',
            'producer/freqai/QFMultiTargetRegressor.py'}
        names.add('producer/historical_panel_strategy.py')
        cache=self.root/'cache';cache.mkdir()
        metadata=P.canonical(dict(symbols=[{'symbol':'BTCUSDT'},{'symbol':'OLDUSDT'}]))
        (cache/'exchangeInfo.json').write_bytes(metadata)
        ledger=P.canonical(dict(schema_version=1,plan_id='a'*64,max_new_bytes=2_000_000_000,
            charged_new_bytes=len(metadata),cache=dict(bytes=len(metadata),sha256=P.digest(metadata))))
        (cache/'ledger.json').write_bytes(ledger)
        freeze=P.canonical(dict(plan_id='a'*64,endpoint=Public.ENDPOINT,metadata_sha256=P.digest(metadata)))
        (cache/'freeze.json').write_bytes(freeze)
        template.write_bytes(P.canonical(dict(schema='QF_NATIVE_RULE_HISTORY_V1',recipe_identity=dict(
            strategy='QFHistoricalPanel',timeframe='1h',pairs=['BTC/USDT:USDT','OLD/USDT:USDT'],
            lookback_hours=168,rebalance_hours=24,capital=2500,stake_amount=75,
            timerange='20250101-20260101',fee_per_side=.0007,public_metadata_sha256=P.digest(metadata)),
            source_files={n:dict(bytes=(ROOT/n).stat().st_size,sha256=P.digest((ROOT/n).read_bytes())) for n in names},
            public_cache_dir=str(cache),public_freeze=str(cache/'freeze.json'),
            public_ledger_sha256=P.digest(ledger),public_freeze_sha256=P.digest(freeze),
            backtest_valuation_grid=dict(start='2025-01-01T00:00:00Z',end='2026-01-01T00:00:00Z',step_seconds=86400),
            base_config=dict(dry_run=True,trading_mode='futures',margin_mode='isolated',timeframe='1h',
                stake_currency='USDT',max_open_trades=2,dry_run_wallet=2500,available_capital=2500,
                stake_amount=75,fee=.0007,tradable_balance_ratio=.99,datadir=str(self.root/'native'),
                exchange=dict(name='binance',pair_whitelist=['BTC/USDT:USDT','OLD/USDT:USDT'],skip_pair_validation=True),
                entry_pricing=dict(order_book_top=1,price_side='same',use_order_book=True),
                exit_pricing=dict(order_book_top=1,price_side='same',use_order_book=True),
                pairlists=[dict(method='StaticPairList')],unfilledtimeout=dict(entry=10,exit=10)))))
        return template

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_partial_day_cannot_be_registered_as_full_year(self):
        template=self.template()
        with self.assertRaisesRegex(ValueError,'native_window_coverage'):
            P.register_native(self.root,self.root/'runtime',template,hypothesis='fixture',as_of='2026-01-02T00:00:00Z')

    def test_missing_recipe_fields_never_reach_ready_registration(self):
        template=self.template();body=json.loads(template.read_bytes())
        for location, field in [('recipe_identity',key) for key in
                ('lookback_hours','rebalance_hours','capital','stake_amount')]+[(None,'base_config')]:
            changed=deepcopy(body)
            (changed[location] if location else changed).pop(field)
            template.write_bytes(P.canonical(changed))
            with self.assertRaisesRegex(ValueError,'native_template_contract'):
                P.register_native(self.root,self.root/'runtime',template,hypothesis='INVALID',as_of='2026-01-02T00:00:00Z')
        self.assertFalse((self.root/'runtime/records/qfthin_research.jsonl').exists())

    def test_archive_registration_cannot_replace_prepared_exact_funding(self):
        template = self.template()
        plan = json.loads(template.read_bytes())
        plan['recipe_identity']['timerange'] = '20260201-20260228'
        plan.update(warmup_bars=721, raw_funding_manifest={'sha256': 'a' * 64},
                    backtest_valuation_grid=dict(start='2026-02-01T00:00:00Z',
                        end='2026-02-28T00:00:00Z', step_seconds=86400))
        template.write_bytes(P.canonical(plan))
        runtime = self.root / 'runtime'
        with self.assertRaisesRegex(ValueError, 'pit_archive_projection_has_no_exact_settlement_marks'):
            P.register_native(self.root, runtime, template, hypothesis='exact funding input',
                              as_of='2026-03-01T00:00:00Z')
        self.assertFalse((runtime / 'records/qfthin_research.jsonl').exists())

    def exact_funding_input(self):
        self.root = Path(self.temp.name).resolve() / 'exact'
        self.source = PublicFixture(('BTCUSDT', 'OLDUSDT'))
        P.initialize(self.root, '2025-01-01T00:00:00Z', '2025-02-04T00:00:00Z')
        self.discover()
        P.collect(self.root, files=100, read=self.source.read)
        template = self.template()
        plan = json.loads(template.read_bytes())
        first_iso, last_iso = '2025-02-01T00:00:00Z', '2025-02-03T00:00:00Z'
        first, last = map(P.clock, (first_iso, last_iso))
        hour = 3_600_000
        runtime = self.root / 'runtime'
        data = runtime / 'records' / 'exact-input'
        (data / 'futures').mkdir(parents=True)
        data_files, sources = {}, {}
        for pair in plan['recipe_identity']['pairs']:
            market = pair.split('/')[0]
            name = market + '_USDT_USDT-1h-'
            def store(suffix, rows):
                path = data / 'futures' / (name + suffix + '.json.gz')
                raw = gzip.compress(P.canonical(rows), mtime=0)
                path.write_bytes(raw)
                data_files[path.name] = dict(bytes=len(raw), sha256=P.digest(raw))
            for suffix, seed in (('futures', N.PANEL_WARMUP_BARS), ('mark', 24)):
                series = [[t, 100., 110., 90., 101., 5.] for t in range(first - seed * hour, last, hour)]
                store(suffix, [*series, [last, 100., 100., 100., 100., 0]])
            funding_hours = list(range(first - 24 * hour, last + 1, 8 * hour))
            store('funding_rate', [[t, .0001] for t in funding_hours])
            relative = f'public-funding/{market}USDT/{funding_hours[0]}.json'
            page = data / relative
            page.parent.mkdir(parents=True)
            rows = [dict(symbol=market+'USDT', fundingTime=t+15, fundingRate='0.0001',
                         markPrice='100', rateType='Regular') for t in funding_hours]
            page.write_bytes(P.canonical(rows))
            sources[name+'funding_rate.json'] = dict(verified_original_events=True, rows=len(rows),
                event_count=len(rows), event_identity='SYMBOL_TIME_RATE_TYPE_V1', start_ms=funding_hours[0],
                end_ms=last+16, rate_types=['Regular'], raw_replay_required=False,
                pages=[dict(path=relative, bytes=page.stat().st_size, sha256=P.digest(page.read_bytes()), rows=len(rows))])
        manifest = data / 'MANIFEST.json'
        manifest.write_bytes(P.canonical(dict(download_receipt=dict(funding_completion=sources))))
        pin = dict(path=str(manifest), bytes=manifest.stat().st_size, sha256=P.digest(manifest.read_bytes()))
        plan.update(warmup_bars=N.PANEL_WARMUP_BARS, raw_funding_manifest=pin, datadir=str(data),
                    data_files=data_files, backtest_valuation_grid=dict(start=first_iso, end=last_iso, step_seconds=86400))
        plan['source_files']['producer/research_funding_clock.py'] = dict(
            bytes=(ROOT/'producer/research_funding_clock.py').stat().st_size,
            sha256=P.digest((ROOT/'producer/research_funding_clock.py').read_bytes()))
        plan['recipe_identity'].update(timerange='20250201-20250203', raw_funding_manifest_sha256=pin['sha256'],
            funding_interval_hours={pair:8 for pair in plan['recipe_identity']['pairs']},
            data_sha256={key: row['sha256'] for key, row in data_files.items()})
        template.write_bytes(P.canonical(plan))
        return template, runtime, dict(hypothesis='exact archived test input', as_of='2025-02-04T00:00:00Z')

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_prepared_exact_funding_registers_once_without_reprojecting(self):
        template, runtime, args = self.exact_funding_input()
        source = template.read_bytes()
        first = P.register_native(self.root, runtime, template, **args)
        self.assertEqual(first, P.register_native(self.root, runtime, template, **args))
        self.assertEqual(first['qualification'], 'NOT_GRANTED')
        self.assertEqual(first['settlement_mark'], 'PINNED_FUNDING_PAGE_ONLY')
        self.assertEqual(first['archive_checked'], ['candle_rows', 'funding_time_ms', 'funding_rate'])
        spec = self.origin_spec(runtime, first)
        self.assertEqual(N.pinned(spec['inputs']['plan'], limit=500000).read_bytes(), source)
        self.assertFalse((self.root / 'native').exists())
        history = F._core_supply(runtime).journal_rows(runtime / 'records/qfthin_research.jsonl')
        self.assertEqual(len(list(history)), 1)

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_exact_coverage_proof_hashes_the_pinned_manifest_bytes(self):
        # Regression: the exact coverage proof requires manifest_bytes; registration
        # must hand it the bytes it pinned, not omit them (TypeError) or reread the file.
        template, runtime, args = self.exact_funding_input()
        pin = json.loads(template.read_bytes())['raw_funding_manifest']
        seen = []
        real = N._exact_history_coverage
        def spy(*a, **kw):
            seen.append(kw.get('manifest_bytes'))
            return real(*a, **kw)
        with patch.object(N, '_exact_history_coverage', spy):
            P.register_native(self.root, runtime, template, **args)
        self.assertEqual(len(seen), 1)
        self.assertEqual((len(seen[0]), P.digest(seen[0])), (pin['bytes'], pin['sha256']))

    def test_exact_registration_refuses_caller_claim_of_acquisition(self):
        template, runtime, args = self.exact_funding_input()
        plan = json.loads(template.read_bytes())
        plan['pit_acquisition'] = {'qualification': 'PIT_VERIFIED'}
        template.write_bytes(P.canonical(plan))
        with self.assertRaisesRegex(ValueError, 'pit_exact_native_template_acquisition_claim'):
            P.register_native(self.root, runtime, template, **args)
        self.assertFalse((runtime / 'records/qfthin_research.jsonl').exists())

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_variable_funding_archive_must_match_the_acquired_object(self):
        template, runtime, args = self.exact_funding_input()
        plan = json.loads(template.read_bytes())
        plan['recipe_identity']['funding_interval_hours']['BTC/USDT:USDT'] = 'ARCHIVE_EXACT'
        manifest_path = Path(plan['raw_funding_manifest']['path'])
        manifest = json.loads(manifest_path.read_bytes())
        stream = manifest['download_receipt']['funding_completion']['BTC_USDT_USDT-1h-funding_rate.json']
        state = P.load_manifest(self.root)
        acquired = [task['originals']['archive'] for key, task in sorted(state['tasks'].items())
                    if task['kind'] == 'fundingRate' and task['symbol'] == 'BTCUSDT']

        def freeze(change):
            pins = []
            for month, pin in enumerate(acquired, 1):
                relative = f'public-funding/BTCUSDT/BTCUSDT-fundingRate-2025-{month:02d}.zip'
                copy = manifest_path.parent / relative
                copy.write_bytes(P.pinned(pin))
                if change:
                    with zipfile.ZipFile(copy, 'a') as archive:
                        archive.comment = b'different ZIP with identical settlement values'
                pins.append(dict(path=relative, bytes=copy.stat().st_size, sha256=P.digest(copy.read_bytes())))
            stream['official_settlement_archives'] = pins
            raw = P.canonical(manifest)
            manifest_path.write_bytes(raw)
            plan['raw_funding_manifest'].update(bytes=len(raw), sha256=P.digest(raw))
            plan['recipe_identity']['raw_funding_manifest_sha256'] = P.digest(raw)
            template.write_bytes(P.canonical(plan))

        freeze(change=True)
        with self.assertRaisesRegex(ValueError, 'pit_exact_native_archive_changed:BTCUSDT'):
            P.register_native(self.root, runtime, template, **args)
        self.assertFalse((runtime / 'records/qfthin_research.jsonl').exists())
        freeze(change=False)
        first = P.register_native(self.root, runtime, template, **args)
        self.assertEqual(first, P.register_native(self.root, runtime, template, **args))
        self.assertEqual(first['state'], 'READY')

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_exact_funding_plan_with_rehashed_changed_candle_is_rejected(self):
        template, runtime, args = self.exact_funding_input()
        plan = json.loads(template.read_bytes())
        name = 'BTC_USDT_USDT-1h-futures.json.gz'
        path = Path(plan['datadir']) / 'futures' / name
        rows = json.loads(gzip.decompress(path.read_bytes()))
        rows[0][4] = 102.
        raw = gzip.compress(P.canonical(rows), mtime=0)
        path.write_bytes(raw)
        plan['data_files'][name] = dict(bytes=len(raw), sha256=P.digest(raw))
        plan['recipe_identity']['data_sha256'][name] = P.digest(raw)
        template.write_bytes(P.canonical(plan))
        with self.assertRaisesRegex(ValueError, 'pit_exact_native_candles_differ:BTCUSDT:klines'):
            P.register_native(self.root, runtime, template, **args)
        self.assertFalse((runtime / 'records/qfthin_research.jsonl').exists())

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_exact_funding_rejects_clock_drift_with_unchanged_hourly_projection(self):
        template, runtime, args = self.exact_funding_input()
        plan = json.loads(template.read_bytes())
        manifest = Path(plan['raw_funding_manifest']['path'])
        original = json.loads(manifest.read_bytes())
        pin = original['download_receipt']['funding_completion']['BTC_USDT_USDT-1h-funding_rate.json']['pages'][0]
        page = manifest.parent / pin['path']
        events = json.loads(page.read_bytes())
        events[1]['fundingTime'] += 2
        raw = P.canonical(events)
        page.write_bytes(raw)
        pin.update(bytes=len(raw), sha256=P.digest(raw))
        raw = P.canonical(original)
        manifest.write_bytes(raw)
        plan['raw_funding_manifest'].update(bytes=len(raw), sha256=P.digest(raw))
        plan['recipe_identity']['raw_funding_manifest_sha256'] = P.digest(raw)
        template.write_bytes(P.canonical(plan))
        with self.assertRaisesRegex(ValueError, 'pit_exact_native_settlement_differs:BTCUSDT'):
            P.register_native(self.root, runtime, template, **args)
        self.assertFalse((runtime / 'records/qfthin_research.jsonl').exists())

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_full_fixture_uses_existing_ready_reader_and_reuses_registration(self):
        template,runtime,args=self.full_input()
        first=P.register_native(self.root,runtime,template,**args)
        second=P.register_native(self.root,runtime,template,**args)
        self.assertEqual(first,second)
        records,_=F._offline_records(runtime,[first['experiment_id']])
        self.assertEqual(records[first['experiment_id']]['latest']['result']['state'],'READY')
        spec=records[first['experiment_id']]['origin']['result']['spec']
        plan=json.loads(N.pinned(spec['inputs']['plan'],limit=500000).read_bytes())
        for pair in ('BTC','OLD'):
            values=json.loads(gzip.decompress((Path(plan['datadir'])/'futures'/f'{pair}_USDT_USDT-1h-futures.json.gz').read_bytes()))
            self.assertEqual(values[-1],[P.clock('2026-01-01T00:00:00Z'),100.,100.,100.,100.,0])
        self.assertEqual(len(list(F._core_supply(runtime).journal_rows(runtime/'records/qfthin_research.jsonl'))),1)
        self.assertEqual(first['qualification'],'NOT_GRANTED')

    def full_input(self):
        self.root=Path(self.temp.name).resolve()/'full'
        P.initialize(self.root,'2024-11-30T00:00:00Z','2026-01-02T00:00:00Z')
        self.source=PublicFixture(('BTCUSDT','OLDUSDT'))
        self.discover()
        P.collect(self.root,files=1000,read=self.source.read)
        template=self.template()
        runtime=self.root/'runtime';(runtime/'state').mkdir(parents=True)
        args=dict(hypothesis='TEST ONLY known two-peer archive momentum; not profit evidence',as_of='2026-01-02T00:00:00Z')
        return template,runtime,args

    def origin_spec(self,runtime,receipt):
        records,_=F._offline_records(runtime,[receipt['experiment_id']])
        return records[receipt['experiment_id']]['origin']['result']['spec']

    def competitors(self,runtime,requests,actual_entry=None,*,direct=False):
        context=multiprocessing.get_context('spawn')
        queue=context.Queue();barrier=context.Barrier(len(requests))
        workers=[context.Process(target=registration_worker,
            args=(queue,barrier,str(runtime),name,spec,actual_entry,direct)) for name,spec in requests]
        for worker in workers:worker.start()
        for worker in workers:
            worker.join(timeout=25)
            if worker.is_alive():
                worker.terminate();worker.join()
                self.fail('registration deadlock or exceeded bounded process test')
            self.assertEqual(worker.exitcode,0)
        result=[queue.get(timeout=3) for _ in workers]
        queue.close();queue.join_thread()
        return result

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_existing_other_id_same_recipe_rejected_without_appending(self):
        template,seed,args=self.full_input()
        first=P.register_native(self.root,seed,template,**args)
        spec=self.origin_spec(seed,first)
        runtime=self.root/'prior-runtime';(runtime/'state').mkdir(parents=True)
        F.append_trial(runtime,'existing-research-id',dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
        journal=runtime/'records/qfthin_research.jsonl';before=journal.read_bytes()
        with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):
            P.register_native(self.root,runtime,template,**args)
        self.assertEqual(journal.read_bytes(),before)
        records,_=F._offline_records(runtime,['existing-research-id'])
        self.assertEqual(records['existing-research-id']['latest']['result']['state'],'READY')

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_existing_same_id_other_recipe_cannot_return_an_unrelated_receipt(self):
        template,seed,args=self.full_input()
        first=P.register_native(self.root,seed,template,**args)
        spec=deepcopy(self.origin_spec(seed,first))
        plan=json.loads(P.pinned(spec['inputs']['plan']))
        plan['recipe_identity']['lookback_hours']=720
        spec['inputs']['plan']=P.original(self.root,P.canonical(plan),'.json')
        self.assertNotEqual(F._offline_spec_key(spec),first['recipe_key'])
        runtime=self.root/'conflict-runtime';(runtime/'state').mkdir(parents=True)
        F.append_trial(runtime,first['experiment_id'],dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
        journal=runtime/'records/qfthin_research.jsonl';before=journal.read_bytes()
        with self.assertRaises(ValueError):
            P.register_native(self.root,runtime,template,**args)
        self.assertEqual(journal.read_bytes(),before)
        records,_=F._offline_records(runtime,[first['experiment_id']])
        self.assertEqual(records[first['experiment_id']]['origin']['result']['spec'],spec)

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_same_id_changed_spec_or_inventory_pin_refuses_without_touching_journal(self):
        template,runtime,args=self.full_input()
        first=P.register_native(self.root,runtime,template,**args)
        journal=runtime/'records/qfthin_research.jsonl';before=journal.read_bytes()
        with self.assertRaisesRegex(ValueError,'changed_result_requires_correction'):
            P.register_native(self.root,runtime,template,**dict(args,hypothesis='different request text'))
        self.assertEqual(journal.read_bytes(),before)
        # Inventory growth changes the bound plan's provenance pin. It is not
        # an exact retry; reject instead of returning a misleading old receipt.
        P.observe_current_exchange_info(self.root,read=lambda url:P.canonical(dict(symbols=[
            dict(symbol='NEWUSDT',contractType='PERPETUAL',status='TRADING')])))
        with self.assertRaisesRegex(ValueError,'changed_result_requires_correction'):
            P.register_native(self.root,runtime,template,**args)
        self.assertEqual(journal.read_bytes(),before)
        records,_=F._offline_records(runtime,[first['experiment_id']])
        self.assertEqual(records[first['experiment_id']]['origin']['record_id'],first['registration_record_id'])

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_dedup_scans_past_eight_prior_recipes_and_never_rewrites_original_chain(self):
        template,seed,args=self.full_input()
        first=P.register_native(self.root,seed,template,**args)
        spec=self.origin_spec(seed,first)
        runtime=self.root/'many-prior';(runtime/'state').mkdir(parents=True)
        original_plan=json.loads(P.pinned(spec['inputs']['plan']))
        ids=[]
        for i in range(12):
            prior=deepcopy(spec);plan=deepcopy(original_plan)
            plan['recipe_identity']['stake_amount']=80+i
            prior['inputs']['plan']=P.original(self.root,P.canonical(plan),'.json')
            name=f'prior-{i}';ids.append(name)
            F.append_trial(runtime,name,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=prior))
        F.append_trial(runtime,'same-recipe-at-13',dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
        journal=runtime/'records/qfthin_research.jsonl';before=journal.read_bytes()
        with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):
            P.register_native(self.root,runtime,template,**args)
        self.assertEqual(journal.read_bytes(),before)
        for name in ids+['same-recipe-at-13']:F._offline_records(runtime,[name])

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_real_process_registration_conflicts_exact_retries_and_distinct_recipes(self):
        template,seed,args=self.full_input()
        first=P.register_native(self.root,seed,template,**args)
        spec=self.origin_spec(seed,first)
        other=deepcopy(spec);plan=json.loads(P.pinned(spec['inputs']['plan']))
        plan['recipe_identity']['lookback_hours']=720
        other['inputs']['plan']=P.original(self.root,P.canonical(plan),'.json')
        cases=[('different-id-same-recipe',[('one',spec),('two',spec)],1),
               ('same-id-exact-retry',[('one',spec),('one',spec)],1),
               ('different-recipes',[('one',spec),('two',other)],2)]
        for label,requests,rows in cases:
            with self.subTest(case=label):
                runtime=self.root/label;(runtime/'state').mkdir(parents=True)
                results=self.competitors(runtime,requests)
                successful=[r['result'] for r in results if r['ok']]
                self.assertEqual(len(successful),1 if label=='different-id-same-recipe' else 2)
                if label=='different-id-same-recipe':
                    self.assertEqual([r['reason'] for r in results if not r['ok']],['offline_recipe_already_registered'])
                if label=='same-id-exact-retry':self.assertEqual(successful[0],successful[1])
                journal=runtime/'records/qfthin_research.jsonl'
                self.assertEqual(len(list(F._core_supply(runtime).journal_rows(journal))),rows)
                F._offline_records(runtime,sorted({r['experiment_id'] for r in successful}))
        # Complete actual PIT entry points also share the same registration;
        # input projection contention does not append a second READY.
        runtime=self.root/'actual-entry';(runtime/'state').mkdir(parents=True)
        results=self.competitors(runtime,[('unused',{}),('unused',{})],
            actual_entry=(str(self.root),str(template),args))
        self.assertTrue(all(r['ok'] for r in results),results)
        self.assertEqual(results[0]['result'],results[1]['result'])
        journal=runtime/'records/qfthin_research.jsonl'
        self.assertEqual(len(list(F._core_supply(runtime).journal_rows(journal))),1)
        F._offline_records(runtime,[results[0]['result']['experiment_id']])

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_shared_writer_blocks_two_real_processes_and_keeps_distinct_cost(self):
        template,seed,args=self.full_input()
        first=P.register_native(self.root,seed,template,**args)
        spec=self.origin_spec(seed,first)
        runtime=self.root/'shared-writer'; (runtime/'state').mkdir(parents=True)
        results=self.competitors(runtime,[('one',spec),('two',spec)],direct=True)
        self.assertEqual([r['reason'] for r in results if not r['ok']],['offline_recipe_already_registered'])
        original,=[r['result'] for r in results if r['ok']]
        journal=runtime/'records/qfthin_research.jsonl'
        self.assertEqual(list(F._core_supply(runtime).journal_rows(journal)),[original])
        stressed=deepcopy(spec)
        plan=json.loads(P.pinned(spec['inputs']['plan']))
        plan['recipe_identity']['fee_per_side']=.0014
        plan.update(commission_stress_base=spec['inputs']['plan'],validation_stage='IS_COMMISSION_STRESS_2X')
        N._validate_fee(plan,backend='NATIVE_RULE_BACKTEST')
        stressed['inputs']['plan']=P.original(self.root,P.canonical(plan),'.json')
        changed=F.append_trial(runtime,'two-times-fee',dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=stressed))
        self.assertNotEqual(changed['record_id'],original['record_id'])
        F._offline_records(runtime,[original['experiment_id'],'two-times-fee'])

    @unittest.skipUnless(importlib.util.find_spec('freqtrade'), 'actual SDK is needed for the consumer settings')
    def test_exact_retry_of_running_id_reuses_original_without_resetting_it(self):
        template,runtime,args=self.full_input()
        first=P.register_native(self.root,runtime,template,**args)
        F.append_trial(runtime,first['experiment_id'],dict(kind=F.OFFLINE_BATCH_KIND,state='RUNNING',
            registration_record_id=first['registration_record_id'],recipe_key=first['recipe_key']),
            correction_of=first['registration_record_id'])
        journal=runtime/'records/qfthin_research.jsonl';before=journal.read_bytes()
        retried=P.register_native(self.root,runtime,template,**args)
        self.assertEqual(retried['state'],'RUNNING')
        self.assertEqual(retried['registration_record_id'],first['registration_record_id'])
        self.assertEqual(journal.read_bytes(),before)


if __name__ == '__main__':
    unittest.main()
