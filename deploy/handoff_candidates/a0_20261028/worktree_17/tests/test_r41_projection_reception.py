"""Original read projection/native SQLite -> v4 receiver; synthetic, no network.

These tests prove visible-row compatibility and demonstrate existing coverage
limits. They never claim that bounded rescan is a complete event stream.
"""
import json
import sqlite3
from pathlib import Path
import unittest

from tests import test_r40_native_projection as native
from tests.test_windows_supply_core import fixture, S, F
from executor.read_projection_v1 import _status_response_bytes, MAX_ROWS


@unittest.skipIf(native.Ed25519PrivateKey is None, 'real Ed25519 unavailable')
class OriginalProjectionReception(unittest.TestCase):
    def setUp(self):
        self.source = native.NativeRoundResults()
        self.source.setUp()
        self.root = fixture(self.source.root/'synthetic-producer')

    def tearDown(self):
        self.source.tearDown()

    def rounds(self, ids):
        with sqlite3.connect(self.source.native) as c:
            c.execute('DELETE FROM orders')
            c.execute('DELETE FROM trades')
            for n in ids:
                minute, second = divmod(n % 3600, 60)
                closed = '2026-10-23 11:%02d:%02d' % (minute,second)
                c.execute('INSERT INTO trades VALUES(?,?,?,?,?,?)',
                    (n,'SYNTHETICDiagnosticStrategy','ETH/USDT:USDT',0,0,closed))
                for side, suffix in (('buy','entry'),('sell','exit')):
                    c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                        (n,'ETH/USDT:USDT','dry_run_SYNTHETIC_%s_%s'%(n,suffix),
                         side,.008,'closed',0,closed))
        self.source.pin()

    def poll(self):
        # Same serializer as existing HTTP route. Signed GET is verified by
        # original ReadProjection; this is a synthetic wire-equivalent body.
        hub = self.source.read()
        raw = _status_response_bytes(hub)
        S.atomic_bytes(self.root/'inbox/hub_status.json',raw,50000)
        report = F.consume(self.root,hub,lambda *a,**kw:[])
        return hub,report,S.load(self.root/'state/feedback_consumed.json')

    def test_seven_original_sqlite_results_pass_current_contract_and_exact_source_reference(self):
        self.rounds([1,2,3,4,5,6,7])
        hub,report,state = self.poll()
        self.assertEqual(report['received_from_current_get'],7)
        self.assertEqual(report['invalid_results'],0)
        self.assertEqual(len(state['receptions']),7)
        raw = (self.root/'inbox/hub_status.json').read_bytes()
        self.assertEqual({r['source_ref']['sha256'] for r in state['receptions'].values()},{S.digest(raw)})
        self.assertTrue(all(r['source_ref']['representation']=='HTTP_BODY_AS_RECEIVED'
                            for r in state['receptions'].values()))
        self.assertEqual(state['transport']['global_coverage'],'UNKNOWN_NO_FULL_STREAM_PAGINATION_V1')
        self.assertEqual(report['applied_results'],0)

    def test_noncontiguous_trade_ids_and_out_of_order_insertions_are_all_received(self):
        ids = [91,4,47,2,19,8,100]
        self.rounds(ids)
        hub,report,state = self.poll()
        self.assertEqual(report['received_from_current_get'],7)
        self.assertEqual({r['event']['sequence'] for r in state['receptions'].values()},set(ids))
        self.assertEqual({r['event']['trade_id'] for r in state['receptions'].values()},set(ids))
        self.assertEqual(state['cursor_by_run']['SYNTHETIC-run'],0)
        self.assertFalse(hub['simulation']['result_truncated'])

    def test_changed_observer_time_is_not_new_completed_trade_or_copied_original(self):
        self.rounds(range(1,8))
        first,report,state = self.poll()
        original = {k:r['source_ref'] for k,r in state['receptions'].items()}
        self.source.gate['observed_at']='2026-10-23T11:59:56Z'
        self.source.write()
        second,report,state = self.poll()
        self.assertNotEqual(first['simulation']['result_events'][0]['observed_at'],
                            second['simulation']['result_events'][0]['observed_at'])
        self.assertEqual(report['durably_received'],0)
        self.assertEqual({k:r['source_ref'] for k,r in state['receptions'].items()},original)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),1)

    def test_newest32_projection_permanently_omits_unseen_old_event_without_claiming_coverage(self):
        self.rounds(range(1,8))
        self.poll()
        self.rounds(range(1,41))
        hub,report,state = self.poll()
        self.assertTrue(hub['simulation']['result_truncated'])
        self.assertEqual(len(hub['simulation']['result_events']),32)
        seen = {r['event']['trade_id'] for r in state['receptions'].values()}
        self.assertEqual(seen,set(range(1,41))-{8})
        again,report,state = self.poll()
        self.assertEqual(report['durably_received'],0)
        self.assertNotIn(8,{r['event']['trade_id'] for r in state['receptions'].values()})
        self.assertTrue(state['transport']['needs_rescan'])
        self.assertEqual(state['transport']['global_coverage'],'UNKNOWN_NO_FULL_STREAM_PAGINATION_V1')

    def test_more_than256_original_orders_is_unknown_not_silently_complete_empty_stream(self):
        self.rounds(range(1,130))  # 129 trades + 258 orders.
        hub,report,state = self.poll()
        self.assertEqual(hub['simulation']['result_events'],[])
        self.assertEqual(hub['simulation']['result_sources'][0]['state'],'UNKNOWN')
        self.assertEqual(report['durably_received'],0)
        self.assertFalse(state['transport']['visible_snapshot_complete'])
        self.assertNotIn('last_visible_snapshot',state['transport'])

    def test_original_run_scan_is_bounded_separately_from_result_truncation(self):
        self.rounds(range(1,8))
        with sqlite3.connect(self.source.consumer) as c:
            raw = json.loads(c.execute('SELECT record FROM runs').fetchone()[0])
            c.execute("UPDATE runs SET status='STOPPED'")
        for n in range(33):
            digest = '%064x'%(n+1)
            self.source.add_package(digest)
            record = dict(raw,package_sha256=digest,run_id='SYNTHETIC-new-run-'+str(n))
            with sqlite3.connect(self.source.consumer) as c:
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                    (digest,record['run_id'],'PREPARED','2026-10-23T11:04:00Z',native.encoded(record)))
        prepared,orders,status = self.source.projection._consumer({})
        self.assertEqual(status,'AVAILABLE')
        self.assertEqual(len(prepared),MAX_ROWS)
        self.assertNotIn('SYNTHETIC-run',{r['run_id'] for r in prepared})


if __name__=='__main__':
    unittest.main(verbosity=2)
