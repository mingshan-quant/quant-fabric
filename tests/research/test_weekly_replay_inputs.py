"""Two separately frozen, overlapping windows on the same PIT Host, all inputs synthetic."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from producer import macos_resident_host as H
from qf.research import pit_history as P


def instant(day):
    return datetime.fromisoformat(day + 'T00:00:00+00:00')


class FrozenWeeks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.release = self.home/'release'
        self.root = self.home/'.local/state/quant-fabric/pit'
        self.root.mkdir(parents=True)
        (self.release/'pit-weekly').mkdir(parents=True)
        source = Path(P.__file__).read_bytes()
        (self.release/'pit_history.py').write_bytes(source)
        self.symbols = ['ETHUSDT', 'SOLUSDT']
        self.nine = self.freeze(False)
        self.four = self.freeze(True)
        self.policy = dict(root=str(self.root), files=2, workers=1, batches=2, interval_seconds=900,
                           source_sha256=P.digest(source), weekly_replay_inputs=[self.nine, self.four])
        # Deliberately place even future receipt names on disk.
        first, last = date(2026, 11, 24), date(2027, 2, 3)
        for i in range((last-first).days + 1):
            for symbol in self.symbols:
                self.day((first+timedelta(days=i)).isoformat(), symbol)

    def freeze(self, cross):
        start = instant('2026-12-16' if cross else '2026-12-09')
        warm = instant('2026-11-30' if cross else '2026-11-24') + timedelta(hours=23)
        end = start + timedelta(weeks=7)
        cells = [['mom', i+24, 0, 168, '0.2'] for i in range(4 if cross else 9)]
        doc = dict(registered_utc='2026-11-30T12:00:00Z')
        if cross:
            doc.update(schema='R1935_FOUR_CROSS_ZERO_PROSPECTIVE', warmup_start=warm.isoformat(),
                       start=start.isoformat(), terminal_open=end.isoformat(), pool=self.symbols,
                       cells=[dict(cell=c) for c in cells])
        else:
            doc.update(status='PROSPECTIVE_COMPARISON_SPEC_FROZEN_AHEAD_OF_FIRST_OBSERVATION',
                       data=dict(warmup_start=warm.isoformat(), comparison=[start.isoformat(),end.isoformat()],
                                 fixed_30_constituents=self.symbols), evaluation=dict(recipes=cells))
        raw=P.canonical(doc); pin=P.digest(raw)
        (self.release/'pit-weekly'/(pin+'.json')).write_bytes(raw)
        return pin

    def day(self, label, symbol):
        start, end = P._closed_day_bounds(label, instant('2028-01-01'))
        blobs = self.root/'objects'
        blobs.mkdir(exist_ok=True)
        parts = {}
        for kind in P.KINDS:
            if kind == 'fundingRate':
                rows=[dict(fundingTime=t, markPrice='100', fundingRate='0.0001',
                           rateType='Regular', symbol=symbol) for t in range(start,end,28_800_000)]
            else:
                opened='100' if kind=='klines' else '104'
                rows=[[t,opened,'112','94','110','6',t+3_599_999,'600',8,'2','200',0]
                      for t in range(start,end,3_600_000)]
            raw=P.canonical(rows); pin=P.digest(raw); path=blobs/(pin+'.json')
            path.write_bytes(raw)
            parts[kind]=dict(path=str(path),bytes=len(raw),sha256=pin,rows=len(rows),
                             url=P._closed_day_url(kind,symbol,start,end))
        dest=self.root/'closed-days'/label/(symbol+'.json')
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(P.canonical(dict(originals=parts,identity=dict(
            schema='QF_PIT_CLOSED_DAY_V1',symbol=symbol,start_ms=start,end_ms=end))))

    def host(self, permitted=True):
        state={'pit_archive':{'next_at':instant('2029-01-01').timestamp()}}
        with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.release):
            return H.PublicPIT(self.policy,state,lambda _:None,lambda:permitted)

    def tick(self, host, time):
        with patch.object(H.time,'time',return_value=instant(time).timestamp()):
            host.tick()
        return host.state['pit_archive']['weekly_replay_inputs']

    def reader(self, pin):
        return P.WeeklyReplayInputs(self.release/'pit-weekly'/(pin+'.json'),pin)

    def test_real_tick_binds_due_id_no_prices_and_resumes_after_lost_status(self):
        original_read=Path.read_bytes
        def no_market_values(path):
            if path.parent == self.root/'objects':
                self.fail('Host read a price or funding value before evaluation')
            return original_read(path)
        with patch.object(Path,'read_bytes',new=no_market_values):
            paused=self.host(False)
            with patch.object(H.time,'time',return_value=instant('2026-12-10').timestamp()):
                paused.tick()
            self.assertNotIn('weekly_replay_inputs',paused.state['pit_archive'])
            h=self.host()
            a=self.tick(h,'2026-11-30')
            self.assertEqual(a[self.nine]['stage'],'WARMUP')
            self.assertEqual(a[self.four]['available_utc'],instant('2026-12-01').isoformat())
            b=self.tick(h,'2026-12-01')
            self.assertEqual(b[self.four]['stage'],'WARMUP')
            self.assertEqual(b[self.nine]['next_stage'],'FIRST_DECISION')
            c=self.tick(h,'2026-12-10')
            self.assertEqual(c[self.nine]['stage'],'FIRST_DECISION')
            self.assertEqual(c[self.four]['available_utc'],instant('2026-12-17').isoformat())
            saved=Path(c[self.nine]['receipt'])
            original=saved.stat().st_mtime_ns
            after=self.tick(self.host(),'2026-12-10')
            self.assertEqual(after[self.nine]['latest_receipt_sha256'],c[self.nine]['latest_receipt_sha256'])
            self.assertEqual(saved.stat().st_mtime_ns,original)
            e=self.tick(h,'2026-12-17')
            self.assertEqual([e[p]['stage'] for p in (self.nine,self.four)],['HOLDING_1','FIRST_DECISION'])
            for pin,receipts in [(self.nine,3),(self.four,2)]:
                self.assertEqual(len(list((self.root/'weekly-replay-inputs'/pin).glob('*.json'))),receipts)

    def test_terminal_reads_exact_boundaries_actual_pins_and_own_freeze_only(self):
        n,f=self.reader(self.nine),self.reader(self.four)
        with self.assertRaisesRegex(ValueError,'terminal_not_mature'),patch.object(P,'read_closed_day',side_effect=AssertionError):
            list(n.terminal_inputs(self.root,instant('2027-01-27')+timedelta(hours=23)))
        due=instant('2027-01-28')
        with self.assertRaisesRegex(ValueError,'stage_not_indexed'):
            list(n.terminal_inputs(self.root,due))
        for _ in range(9): n.observe(self.root,due)
        source=n.observe(self.root,due)
        self.assertEqual(source['status'],'TERMINAL_INPUTS_INDEXED')
        for _ in range(9): f.observe(self.root,due)
        with self.assertRaisesRegex(ValueError,'terminal_not_mature'):
            list(f.terminal_inputs(self.root,due))
        stream=list(n.terminal_inputs(self.root,due))
        self.assertEqual(len(stream[0]['recipes']),9)
        self.assertEqual(stream[-1]['terminal_receipt_sha256'],source['latest_receipt_sha256'])
        self.assertEqual(stream[-1]['type'],'END')
        self.assertEqual(stream[-1]['symbol_days'],len(stream)-2)
        first=stream[1];last=stream[-2]
        self.assertEqual(len(first['pages']['klines']),1)
        self.assertEqual(first['pages']['fundingRate'],[])
        self.assertEqual(last['terminal_open'],{'klines':'100','markPriceKlines':'104'})
        self.assertEqual(last['pages']['klines'],[])
        self.assertEqual([x['fundingTime'] for x in last['pages']['fundingRate']],
                         [P.clock('2027-01-27T00:00:00Z')])
        four_due=instant('2027-02-04')
        for _ in range(9): f.observe(self.root,four_due)
        second=list(f.terminal_inputs(self.root,four_due))
        self.assertEqual(second[0]['recipes'],f.recipes)
        self.assertEqual(len(second[0]['recipes']),4)
        self.assertEqual(second[-1]['freeze_sha256'],self.four)
        self.assertGreater(second[0]['decision_start_utc'],stream[0]['decision_start_utc'])
        earlier=self.root/'closed-days/2026-12-19/SOLUSDT.json'
        earlier.write_bytes(earlier.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'indexed_day_changed:2026-12-19'):
            list(n.terminal_inputs(self.root,due))

    def test_one_missing_source_or_changed_freeze_does_not_claim_that_stage(self):
        missing=self.root/'closed-days/2026-11-24/SOLUSDT.json'
        missing.unlink()
        h=self.host(); a=self.tick(h,'2026-12-17')
        self.assertEqual((a[self.nine]['status'],a[self.nine]['symbol']),('WAIT_INPUT_RECEIPT','SOLUSDT'))
        self.assertEqual(a[self.four]['stage'],'WARMUP')
        self.assertFalse((self.root/'weekly-replay-inputs'/self.nine).exists())
        self.day('2026-11-24','SOLUSDT')
        pinfile=self.release/'pit-weekly'/(self.four+'.json')
        pinfile.write_bytes(pinfile.read_bytes()+b' ')
        b=self.tick(self.host(),'2026-12-17')
        self.assertEqual(b[self.nine]['stage'],'WARMUP')
        self.assertEqual(b[self.four]['status'],'CONFIGURATION_ERROR')

    def test_malformed_day_receipt_only_blocks_its_own_freeze(self):
        bad = self.root/'closed-days/2026-11-24/SOLUSDT.json'
        original = bad.read_bytes()
        header = json.loads(original)
        for damaged in ([], dict(header, originals=list(header['originals']))):
            with self.subTest(receipt=damaged):
                bad.write_bytes(P.canonical(damaged))
                host = self.host()
                host.coarse = Mock()
                host.coarse.tick.return_value = None
                seen = self.tick(host, '2026-12-17')
                self.assertEqual(seen[self.nine], dict(status='INPUT_INDEX_UNAVAILABLE',
                                                       reason='pit_day_receipt_identity:2026-11-24:SOLUSDT'))
                self.assertEqual(seen[self.four]['status'], 'INPUTS_INDEXED')
                self.assertTrue((self.root/'weekly-replay-inputs'/self.four/'WARMUP.json').is_file())
                host.coarse.tick.assert_called_once()
                self.assertFalse((self.root/'weekly-replay-inputs'/self.nine).exists())
                reader = self.reader(self.nine)
                with self.assertRaisesRegex(ValueError, 'terminal_not_mature'):
                    next(reader.terminal_inputs(self.root, instant('2026-12-17')))
                with self.assertRaisesRegex(ValueError, 'stage_not_indexed:WARMUP'):
                    next(reader.terminal_inputs(self.root, instant('2027-01-28')))
        restored = self.root/'weekly-replay-inputs'/self.four/'WARMUP.json'
        prior = restored.stat().st_mtime_ns, restored.read_bytes()
        bad.write_bytes(original)
        self.assertEqual(self.tick(self.host(), '2026-12-17')[self.nine]['stage'], 'WARMUP')
        self.assertEqual((restored.stat().st_mtime_ns, restored.read_bytes()), prior)
