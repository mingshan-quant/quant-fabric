"""R41 synthetic reception/disposition boundaries; no Windows/business adoption."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_windows_supply_core import fixture, put, result_event
import consume_feedback as F
import supply_core as S


def document(rows, truncated=False, **changes):
    runs = sorted({r['run_id'] for r in rows if isinstance(r, dict) and 'run_id' in r})
    return {'schema_version': 1, 'generated_at': '2026-10-24T16:00:00Z',
            'simulation': {'consumer_source':'AVAILABLE','result_events': rows, 'result_truncated': truncated,
                           'result_sources': [{'run_id': r, 'state': 'OBSERVED'} for r in runs], **changes}}


class ReceptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = fixture(Path(self.temp.name))
    def tearDown(self):
        self.temp.cleanup()
    def state(self):
        return S.load(self.root/'state/feedback_consumed.json')
    def wait(self, *args, **kwargs):
        return []

    def test_old_pending_does_not_starve_seven_current_events(self):
        old = result_event(88, 'older')
        put(self.root/'state/feedback_consumed.json', {
            'consumed': [{'historic': True}], 'pending_result': {'event': old}, 'cursor_by_run': {'older': 44}})
        calls = []
        def empty(root, **kw):
            calls.append(kw['parent_feedback']['event_id'])
            return []
        report = F.consume(self.root, document([result_event(n) for n in range(1, 8)]), empty)
        self.assertEqual(report['durably_received'], 8)
        self.assertEqual(len(calls), 8)
        self.assertEqual(self.state()['cursor_by_run']['older'], 44)
        self.assertEqual(self.state()['pending_result']['event'], old)
        self.assertEqual(len(self.state()['successor_followups']), 8)
        self.assertTrue(all(v['application'] == 'NOT_APPLIED' for v in self.state()['receptions'].values()))

    def test_queue_full_does_not_starve_reception_or_other_disposition(self):
        calls = []
        def full(root, **kw):
            calls.append(kw['parent_feedback']['event_id'])
            raise BlockingIOError('queue')
        report = F.consume(self.root, document([result_event(1), result_event(3)]), full)
        self.assertEqual(report['durably_received'], 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual({x['status'] for x in self.state()['successor_followups'].values()}, {'WAITING_READY_CAPACITY'})

    def test_invalid_rows_are_counted_and_persisted_without_starving_valid(self):
        rows = [None, dict(result_event(), sequence=2), dict(result_event(2), reconcile='UNKNOWN'), result_event(3)]
        report = F.consume(self.root, document(rows), self.wait)
        self.assertEqual(report['invalid_results'], 3)
        self.assertEqual(report['durably_received'], 1)
        self.assertEqual(len(self.state()['rejected_results']), 3)
        self.assertTrue(all(x['source_ref']['sha256'] for x in self.state()['rejected_results'].values()))
        self.assertTrue(self.state()['transport']['needs_rescan'])
        F.consume(self.root, document(rows), self.wait)
        self.assertTrue(all(x['attempts'] == 2 for x in self.state()['rejected_results'].values()))

    def test_trade_ids_need_not_start_at_one_and_never_become_cursor(self):
        put(self.root/'state/feedback_consumed.json', {'cursor_by_run': {'r1': 12}})
        report = F.consume(self.root, document([result_event(47), result_event(91)]), self.wait)
        self.assertEqual(report['durably_received'], 2)
        self.assertEqual(self.state()['cursor_by_run']['r1'], 12)
        self.assertIn('last_visible_snapshot', self.state()['transport'])
        self.assertTrue(self.state()['transport']['needs_rescan'])
        self.assertEqual(self.state()['transport']['global_coverage'],'UNKNOWN_NO_FULL_STREAM_PAGINATION_V1')

    def test_truncated_snapshot_never_claims_complete_and_late_events_are_received(self):
        F.consume(self.root, document([result_event(91)], True), self.wait)
        self.assertNotIn('last_visible_snapshot', self.state()['transport'])
        F.consume(self.root, document([result_event(47)]), self.wait)
        self.assertEqual(len(self.state()['receptions']), 2)
        self.assertEqual(self.state()['cursor_by_run']['r1'], 0)

    def test_unknown_run_source_prevents_complete_watermark(self):
        F.consume(self.root, document([result_event(7)], result_sources=[{'run_id':'r1','state':'UNKNOWN'}]), self.wait)
        self.assertNotIn('last_visible_snapshot', self.state()['transport'])
        F.consume(self.root, document([result_event(7)], result_sources=[]), self.wait)
        self.assertNotIn('last_visible_snapshot', self.state()['transport'])

    def test_original_wire_bytes_are_saved_once_not_every_snapshot(self):
        doc = document([result_event(1)])
        import json
        raw = json.dumps(doc, indent=3).encode() + b'\r\n'
        S.atomic_bytes(self.root/'inbox/hub_status.json', raw, 50000)
        F.consume(self.root, doc, self.wait)
        first = next(iter(self.state()['receptions'].values()))
        ref = first['source_ref']
        self.assertEqual(ref['representation'], 'HTTP_BODY_AS_RECEIVED')
        self.assertEqual((self.root/ref['path']).read_bytes(), raw)
        self.assertEqual(ref['sha256'], S.digest(raw))
        updated = document([dict(result_event(1), observed_at='2026-10-24T01:00:00Z', snapshot_sha256='b'*64)])
        S.atomic_bytes(self.root/'inbox/hub_status.json', S.canonical(updated), 50000)
        report = F.consume(self.root, updated, self.wait)
        self.assertEqual(report['durably_received'], 0)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())), 1)
        self.assertEqual(next(iter(self.state()['receptions'].values()))['source_ref'], ref)

    def test_identity_conflict_is_not_another_trade_or_silent_repair(self):
        F.consume(self.root, document([result_event(1)]), self.wait)
        report = F.consume(self.root, document([dict(result_event(1), package_sha256='b'*64)]), self.wait)
        self.assertEqual(report['durably_received'], 0)
        self.assertEqual(len(self.state()['receptions']), 1)
        self.assertEqual(len(report['source_identity_conflicts']), 1)
        self.assertEqual(len(self.state()['rejected_results']), 1)

    def test_duplicate_reorder_never_duplicates_successor(self):
        F.consume(self.root, document([result_event(3), result_event(1), result_event(3)]))
        self.assertEqual(len(S.jobs(self.root)), 2)
        self.assertEqual(F.consume(self.root, document([result_event(1), result_event(3)]))['new_results'], 0)
        self.assertEqual(len(S.jobs(self.root)), 2)

    def test_crash_after_first_durable_reception_resumes_all(self):
        original = S.atomic
        hit = [False]
        def atomic(path, state):
            original(path, state)
            if Path(path).name == 'feedback_consumed.json' and state.get('receptions') and not hit[0]:
                hit[0] = True
                raise RuntimeError('after durable reception')
        with patch.object(S, 'atomic', atomic):
            with self.assertRaises(RuntimeError):
                F.consume(self.root, document([result_event(1), result_event(2)]), self.wait)
        self.assertEqual(len(self.state()['receptions']), 1)
        self.assertEqual(F.consume(self.root, document([result_event(1), result_event(2)]), self.wait)['durably_received'], 1)
        self.assertEqual(len(self.state()['receptions']), 2)

    def test_crash_after_supply_commit_before_feedback_commit_does_not_rederive(self):
        def reserve_then_crash(*args, **kw):
            S.replenish(*args, **kw)
            raise RuntimeError('after supply commit')
        with self.assertRaises(RuntimeError):
            F.consume(self.root, document([result_event()]), reserve_then_crash)
        self.assertEqual(len(S.jobs(self.root)), 1)
        self.assertEqual(next(iter(self.state()['successor_followups'].values()))['status'], 'RESERVATION_INTENT')
        report = F.consume(self.root, document([result_event()]))
        self.assertEqual(report['new_results'], 1)
        self.assertEqual(len(S.jobs(self.root)), 1)
        self.assertFalse(next(iter(self.state()['successor_followups'].values()))['G2_improvement'])

    def test_crash_before_success_commit_recovers_same_parent(self):
        original = S.atomic
        hit = [False]
        def atomic(path, state):
            if Path(path).name == 'feedback_consumed.json' and any(
                    x.get('status') == 'SUCCESSOR_RESERVED' for x in state.get('successor_followups',{}).values()) and not hit[0]:
                hit[0] = True
                raise RuntimeError('before feedback completion commit')
            original(path, state)
        with patch.object(S, 'atomic', atomic):
            with self.assertRaises(RuntimeError):
                F.consume(self.root, document([result_event()]))
        self.assertEqual(len(S.jobs(self.root)), 1)
        F.consume(self.root, document([result_event()]))
        self.assertEqual(len(S.jobs(self.root)), 1)

    def test_diagnostic_requires_exact_frozen_binding_and_does_not_force_research(self):
        event = dict(result_event(), strategy_class='QFDiagPulse')
        put(self.root/'freeze/feedback_policy.json', {'schema_version':1,'diagnostic_packages':[
            {'package_sha256':'a'*64,'strategy_class':'QFDiagPulse','reason':'TEST transport diagnostic, not economic feedback',
             'evidence_ref':'frozen-diag-test'}]})
        def forbidden(*args, **kwargs):
            raise AssertionError('diagnostic must not derive research')
        report = F.consume(self.root, document([event]), forbidden)
        self.assertEqual(report['diagnostic_no_action'], 1)
        self.assertEqual(report['applied_results'], 0)
        self.assertEqual(S.jobs(self.root), [])
        self.assertEqual(next(iter(self.state()['successor_followups'].values()))['status'], 'NO_ACTION_DIAGNOSTIC')
        self.assertEqual(F.consume(self.root, document([event]), forbidden)['diagnostic_no_action'], 0)

    def test_first_complete_empty_get_is_preserved_once(self):
        doc = document([])
        F.consume(self.root, doc, self.wait)
        ref = self.state()['first_full_get']
        self.assertEqual((self.root/ref['path']).read_bytes(), S.canonical(doc))
        doc['generated_at'] = '2026-10-24T16:01:00Z'
        F.consume(self.root, doc, self.wait)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())), 1)
        self.assertEqual(self.state()['first_full_get'], ref)

    def test_late_snapshot_receives_event_without_regressing_watermark(self):
        first = document([result_event(7)])
        F.consume(self.root, first, self.wait)
        late = document([result_event(1)])
        late['generated_at'] = '2026-10-24T15:00:00Z'
        F.consume(self.root, late, self.wait)
        self.assertEqual(len(self.state()['receptions']), 2)
        self.assertEqual(self.state()['transport']['last_visible_snapshot']['generated_at'], first['generated_at'])
        self.assertTrue(self.state()['transport']['needs_rescan'])

    def test_reservation_wait_owns_legal_oos_binding_without_pending_singleton(self):
        F.consume(self.root, document([result_event()]), self.wait)
        self.assertNotIn('pending_result', self.state())
        self.assertTrue(S.unresolved_feedback(self.root))

    def test_legacy_pending_no_action_has_immutable_reference_and_does_not_block_research(self):
        event = result_event()
        put(self.root/'state/feedback_consumed.json', {'pending_result': {'event': event}})
        put(self.root/'freeze/feedback_policy.json', {'schema_version':1,'diagnostic_packages':[
            {'package_sha256':'a'*64,'strategy_class':'QFThinP1','reason':'exact explicitly frozen diagnostic',
             'evidence_ref':'test-only-pin'}]})
        F.consume(self.root, document([]), self.wait)
        received = next(iter(self.state()['receptions'].values()))
        ref = received['source_ref']
        self.assertEqual((self.root/ref['path']).read_bytes(), S.canonical(event))
        self.assertFalse(S.unresolved_feedback(self.root))
        self.assertEqual(self.state()['pending_result']['event'], event)

    def test_bool_sequence_missing_identity_and_wrong_hash_are_rejected(self):
        rows = [dict(result_event(),sequence=True), dict(result_event(2),event_id=None),
                dict(result_event(3),package_sha256='NOT_A_HASH')]
        report = F.consume(self.root, document(rows), self.wait)
        self.assertEqual(report['invalid_results'],3)
        self.assertEqual(report['durably_received'],0)
        self.assertEqual(len(self.state()['rejected_results']),3)

    def test_missing_legacy_identity_is_not_silently_repaired(self):
        event = result_event()
        key = F.result_key(event)
        old = {'run_id':'r1','sequence':1,'result':'NO_UNTRIED_FROZEN_IS_CANDIDATE'}
        put(self.root/'state/feedback_consumed.json', {'result_events':{key:old}})
        F.consume(self.root, document([event]), self.wait)
        self.assertEqual(self.state()['result_events'][key],old)
        self.assertEqual(self.state()['successor_followups'][key]['status'],'WAITING_IDENTITY_EVIDENCE')
        self.assertEqual(len(self.state()['receptions']),1)

    def test_replaced_raw_source_is_retry_not_invented_wire_provenance(self):
        S.atomic_bytes(self.root/'inbox/hub_status.json', S.canonical(document([result_event(2)])), 50000)
        report=F.consume(self.root, document([result_event(1)]), self.wait)
        self.assertEqual(report['source_fault'],'feedback_source_changed_retry_full_get')
        self.assertEqual(report['durably_received'],0)
        self.assertFalse(self.state()['receptions'])
        self.assertNotIn('first_full_get',self.state())

    def test_current_get_rejects_forged_contract_fields_without_starvation(self):
        changes = [dict(mode='LIVE'), dict(event_type='WRONG'), dict(pair='DOGE/USDT:USDT'),
                   dict(entry_order_ids='WRONG'), dict(exit_order_ids=[]),
                   dict(entry_order_ids=['dry_run_OTHER']), dict(event_id='arbitrary-not-canonical'),
                   dict(snapshot_sha256='WRONG'), dict(observed_at='not-a-time'), dict(qualification='QUALIFIED')]
        rows = [dict(result_event(n+1), **change) for n,change in enumerate(changes)] + [result_event(100)]
        report = F.consume(self.root,document(rows),self.wait)
        self.assertEqual(report['invalid_results'],len(changes))
        self.assertEqual(report['durably_received'],1)
        self.assertEqual(len(self.state()['rejected_results']),len(changes))
        self.assertNotIn('last_visible_snapshot',self.state()['transport'])

    def conflict_rescan_does_not_duplicate_sources_or_starve_new_event(self, historical):
        first = result_event(1)
        if historical:
            put(self.root/'state/feedback_consumed.json', {'result_events':{
                F.result_key(first):{'package_sha256':first['package_sha256']}}})
            F.consume(self.root,document([]),self.wait)
        else:
            F.consume(self.root,document([first]),self.wait)
        conflict = dict(first,package_sha256='b'*64)
        with patch.object(F,'MAX_SOURCES',4):
            for n in range(3):
                hub = document([conflict],generated_at='2026-10-24T16:0'+str(n+1)+':00Z')
                F.consume(self.root,hub,self.wait)
                rejection = next(iter(self.state()['rejected_results'].values()))
                if n == 0:
                    original = dict(rejection['source_ref'])
                    original_hash = rejection['raw_sha256']
                self.assertEqual(rejection['source_ref'],original)
                self.assertEqual(rejection['raw_sha256'],original_hash)
                self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),2)
            report = F.consume(self.root,document([conflict,result_event(2)],
                generated_at='2026-10-24T16:04:00Z'),self.wait)
        self.assertEqual(report['received_from_current_get'],1)
        self.assertIn(F.result_key(result_event(2)),self.state()['receptions'])
        rejection = next(iter(self.state()['rejected_results'].values()))
        self.assertEqual(rejection['attempts'],4)
        self.assertEqual(rejection['source_ref'],original)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),3)

    def test_repeated_received_identity_conflict_preserves_first_source_and_later_receipt(self):
        self.conflict_rescan_does_not_duplicate_sources_or_starve_new_event(False)

    def test_repeated_historical_identity_conflict_preserves_first_source_and_later_receipt(self):
        self.conflict_rescan_does_not_duplicate_sources_or_starve_new_event(True)

    def test_oversized_legacy_source_is_unacknowledged_but_seven_current_events_arrive(self):
        event = dict(result_event(88,'older'),extra='x'*60000)
        put(self.root/'state/feedback_consumed.json',{'pending_result':{'event':event},
            'cursor_by_run':{'older':44},'consumed':[{'historic':True}]})
        hub = document([result_event(n) for n in range(1,8)])
        report = F.consume(self.root,hub,self.wait)
        self.assertEqual(report['received_from_current_get'],7)
        self.assertEqual(report['received_from_legacy_pending'],0)
        self.assertEqual(report['reception_status'],'SOURCE_BOUND_UNRESOLVED')
        state = self.state()
        self.assertEqual(len(state['receptions']),7)
        self.assertEqual(state['pending_result']['event'],event)
        self.assertEqual(state['cursor_by_run']['older'],44)
        self.assertEqual(state['consumed'],[{'historic':True}])
        reject = state['rejected_results'][S.digest(event)]
        self.assertEqual(reject['reason'],'SOURCE_BOUND_UNRESOLVED')
        self.assertFalse(reject['acknowledged'])
        self.assertEqual(reject['source_ref']['event_sha256'],S.digest(event))
        self.assertEqual(reject['source_ref']['state_field'],'pending_result.event')
        self.assertFalse(state['transport']['visible_snapshot_complete'])
        self.assertNotIn('last_visible_snapshot',state['transport'])
        files = list((self.root/'state/feedback_sources').iterdir())
        self.assertEqual(len(files),1)
        self.assertTrue(all(p.stat().st_size <= F.MAX_SOURCE for p in files))
        again = F.consume(self.root,hub,self.wait)
        self.assertEqual(again['durably_received'],0)
        self.assertEqual(len(self.state()['receptions']),7)
        self.assertEqual(self.state()['rejected_results'][S.digest(event)]['attempts'],2)
        self.assertEqual(list((self.root/'state/feedback_sources').iterdir()),files)

    def test_oversized_invalid_legacy_source_does_not_starve_current_rejection_or_receipt(self):
        event = dict(result_event(88,'older'),mode='LIVE',extra='x'*60000)
        put(self.root/'state/feedback_consumed.json',{'pending_result':{'event':event}})
        report = F.consume(self.root,document([dict(result_event(1),mode='LIVE'),result_event(2)]),self.wait)
        self.assertEqual(report['invalid_results'],1)
        self.assertEqual(report['received_from_current_get'],1)
        self.assertEqual(len(report['source_bound_unresolved']),1)
        self.assertEqual(len(self.state()['rejected_results']),2)
        self.assertEqual(self.state()['pending_result']['event'],event)

    def test_legacy_source_at_file_capacity_is_consolidated_without_starving_current_get(self):
        folder = self.root/'state/feedback_sources';folder.mkdir()
        for n in range(F.MAX_SOURCES-1):
            raw=S.canonical({'fixture':n})
            (folder/(S.digest(raw)+'.json')).write_bytes(raw)
        event = result_event(88,'older')
        put(self.root/'state/feedback_consumed.json',{'pending_result':{'event':event}})
        report = F.consume(self.root,document([result_event(1),result_event(2)]),self.wait)
        self.assertEqual(report['received_from_current_get'],2)
        self.assertEqual(report['received_from_legacy_pending'],1)
        self.assertFalse(report['source_bound_unresolved'])
        self.assertLess(len(list(folder.iterdir())),F.MAX_SOURCES)
        self.assertEqual(self.state()['pending_result']['event'],event)

    def test_control_state_write_and_restore_share_the_actual_524288_boundary(self):
        path = self.root/'state/boundary.json'
        value = {'padding':'x'*(S.MAX_STATE-len(S.canonical({'padding':''}))-1)}
        S.atomic(path,value)
        self.assertEqual(path.stat().st_size,524288)
        self.assertEqual(S.load(path),value)
        with self.assertRaisesRegex(ValueError,'control_state_bound'):
            S.atomic(path,{'padding':value['padding']+'x'})
        self.assertEqual(path.stat().st_size,524288)
        self.assertEqual(S.load(path),value)

    def test_unknown_consumer_and_empty_projection_is_not_complete_visible_coverage(self):
        F.consume(self.root,document([],consumer_source='UNKNOWN'),self.wait)
        transport = self.state()['transport']
        self.assertNotIn('last_visible_snapshot',transport)
        self.assertTrue(transport['needs_rescan'])
        self.assertFalse(transport['visible_snapshot_complete'])
        self.assertEqual(transport['global_coverage'],'UNKNOWN_NO_FULL_STREAM_PAGINATION_V1')

    def test_raw_atomic_rejects_oversize_and_preserves_existing_bytes(self):
        path = self.root/'inbox/hub_status.json'
        S.atomic_bytes(path,b'old',5)
        with self.assertRaises(ValueError):
            S.atomic_bytes(path,b'too large',5)
        self.assertEqual(path.read_bytes(),b'old')

    def test_unknown_source_inventory_backpressures_without_ack_or_deleting_originals(self):
        folder = self.root/'state/feedback_sources';folder.mkdir()
        for n in range(F.MAX_SOURCES):
            (folder/(str(n)+'.json')).write_bytes(b'{}')
        report=F.consume(self.root,document([result_event()]),self.wait)
        self.assertEqual(report['source_fault'],'feedback_source_directory')
        self.assertEqual(report['durably_received'],0)
        self.assertEqual(len(list(folder.iterdir())),F.MAX_SOURCES)
        self.assertFalse(self.state()['receptions'])

if __name__ == '__main__':
    unittest.main()
