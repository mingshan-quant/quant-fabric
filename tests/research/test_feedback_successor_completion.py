"""Synthetic observation of existing receipts, never field adoption or G2."""
from pathlib import Path
from pathlib import PureWindowsPath
import copy
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_windows_supply_core import fixture, put, result_event
from test_r41_feedback_reception import document
import consume_feedback as F
import supply_core as S
import contract_v1 as C
import result_delivery as D


class Completion(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = fixture(Path(self.temp.name))
        F.consume(self.root, document([result_event()]))
        self.key = F.result_key(result_event())
        self.job = S.jobs(self.root)[0]

    def tearDown(self):
        self.temp.cleanup()

    def state(self):
        return S.load(self.root / 'state/feedback_consumed.json')

    def finish(self):
        j = self.job
        result = {k: j[k] for k in ('item', 'param_id', 'candidate_hash', 'stage', 'timerange')}
        result.update(research_status='COMPLETE')
        source = self.root / 'items' / j['item'] / 'result.json'
        put(source, result)
        doc = dict(candidate_sha256=j['candidate_hash'], original_decision='TEST',
                   result_file_sha256=S.file_hash(source), original_ref='items/' + j['item'] + '/result.json')
        identity = S.digest(C.canonical_bytes(doc))
        receipt = dict(schema_version=1, purpose='RESEARCH_RESULT_ONLY', status='VERIFIED',
                       result_sha256=identity, candidate_sha256=j['candidate_hash'], original_decision='TEST',
                       first_received_at='2026-10-25T00:00:00Z', duplicate=False,
                       execution_qualification='NOT_GRANTED', live=False,
                       receipt_id='research-result-' + S.digest(C.canonical_bytes(['test-producer', identity])))
        self.receipt_path = self.root / 'outbox/result_receipts' / (S.digest(S.canonical(receipt) + b'\n') + '.json')
        S.atomic(self.receipt_path, receipt)
        row = dict(schema_version=1, delivery_kind='RESEARCH_RESULT', producer_id='test-producer',
                   item=j['item'], param_id=j['param_id'], result_sha256=identity, result=doc,
                   status='VERIFIED', receipt=receipt, receipt_sha256=S.file_hash(self.receipt_path),
                   receipt_ref=str(self.receipt_path.relative_to(self.root)))
        self.outbox_path = self.root / 'outbox' / ('result-' + identity + '.result-queued')
        S.atomic(self.outbox_path, row)
        S.update_job(self.root, j['candidate_hash'], status='PACKAGED', delivery_kind='RESEARCH_RESULT', result_sha256=identity)
        return row

    def observe(self):
        # The original parent may have fallen out of the bounded projection.
        return F.consume(self.root, document([]))

    def test_exact_completion_is_durable_without_application_or_rederivation(self):
        self.finish()
        report = self.observe()
        f = self.state()['successor_followups'][self.key]
        self.assertEqual(f['successor_completion'], 'ALL_HUB_VERIFIED')
        self.assertEqual(report['successor_hub_verified_total'], 1)
        self.assertEqual(f['application'], 'RESERVED_NOT_YET_APPLIED')
        self.assertFalse(f['G2_improvement'])
        before = copy.deepcopy(f)
        self.assertEqual(self.observe()['applied_results'], 0)
        self.assertEqual(self.state()['successor_followups'][self.key], before)
        self.assertEqual(len(S.jobs(self.root)), 1)

    def test_old_author_duplicate_requires_the_same_explicit_local_receipt_scope(self):
        row=self.finish()
        receipt=dict(row['receipt'], duplicate=True, origin_producer_id='old-author',
                     receipt_id='research-result-' + S.digest(C.canonical_bytes(['old-author',row['result_sha256']])))
        raw=S.canonical(receipt)+b'\n';receipt_hash=S.digest(raw)
        self.receipt_path=self.root/'outbox/result_receipts'/(receipt_hash+'.json')
        self.receipt_path.write_bytes(raw)
        row.update(receipt=receipt,receipt_sha256=receipt_hash,
                   receipt_ref=str(self.receipt_path.relative_to(self.root)))
        S.atomic(self.outbox_path,row)
        self.assertEqual(self.observe()['successor_hub_verified_total'],0)
        policy=self.root/'freeze/result_delivery.json'
        for bad in ('old-author', ['unlisted-author'], ['old-author','old-author'], [True]):
            put(policy,{'allowed_receipt_producers':bad})
            self.assertEqual(self.observe()['successor_hub_verified_total'],0)
        put(policy,{'allowed_receipt_producers':['old-author']})
        self.assertEqual(self.observe()['successor_hub_verified_total'],1)
        followup=self.state()['successor_followups'][self.key]
        self.assertFalse(followup['G2_improvement'])
        self.assertEqual(followup['successor_completion'],'ALL_HUB_VERIFIED')
        self.assertEqual(followup['successor_observation']['candidates'][0]['receipt_id'],receipt['receipt_id'])
        self.assertEqual(S.load(self.outbox_path)['receipt']['first_received_at'],receipt['first_received_at'])
        # The policy can be withdrawn; the old response cannot grant scope back.
        put(policy,{})
        self.assertEqual(self.observe()['successor_hub_verified_total'],0)

    def test_reservation_execution_and_unverified_upload_stay_distinct(self):
        self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
        row = self.finish()
        row['status'] = 'RETRY'
        S.atomic(self.outbox_path, row)
        self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
        proof = self.state()['successor_followups'][self.key]['successor_observation']['candidates'][0]
        self.assertEqual(proof['state'], 'RESULT_PRESENT_RECEIPT_UNVERIFIED')

    def test_mismatched_original_receipt_outbox_and_parent_are_not_completion(self):
        original = self.finish()
        for mutation in ({'producer_id': 'other'}, {'item': '999'}, {'param_id': 'other'},
                         {'receipt_ref': '../elsewhere'}, {'receipt_sha256': '0' * 64},
                         {'receipt': dict(original['receipt'], candidate_sha256='0' * 64)}):
            S.atomic(self.outbox_path, dict(original, **mutation))
            self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
            self.assertEqual(self.state()['successor_followups'][self.key]['successor_completion'], 'UNKNOWN')
        S.atomic(self.outbox_path, original)
        S.update_job(self.root, self.job['candidate_hash'], parent_feedback={'wrong': 'owner'})
        self.assertEqual(self.observe()['successor_hub_verified_total'], 0)

    def test_changed_result_or_receipt_bytes_retract_current_observation(self):
        self.finish()
        self.assertEqual(self.observe()['successor_hub_verified_total'], 1)
        prior = self.state()['successor_followups'][self.key]['first_verified_successor']
        self.receipt_path.write_bytes(self.receipt_path.read_bytes() + b' ')
        self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
        self.assertEqual(self.state()['successor_followups'][self.key]['successor_completion'], 'UNKNOWN')
        self.assertEqual(self.state()['successor_followups'][self.key]['first_verified_successor'], prior)

    def test_failed_job_not_counted_and_bad_candidate_types_are_unknown(self):
        S.update_job(self.root, self.job['candidate_hash'], status='FAILED')
        self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
        self.assertEqual(self.state()['successor_followups'][self.key]['successor_completion'], 'EXECUTION_FAILED')
        self.assertEqual(F.successor_observation(self.root, {'successor_candidates': [{}]}, []),
                         {'state': 'UNKNOWN', 'reason': 'reservation_candidates'})

    def test_observation_does_not_finish_pending_batch_intent(self):
        self.finish()
        path = self.root / 'state/continuation.json'
        state = S.load(path)
        state['supply']['pending_batch'] = {'synthetic_unfinished': True}
        # Publish through the actual continuation writer; a logical load view
        # carries a nonpersistent storage CAS context, never business payload.
        with S.lock(self.root / 'state/.core-write.lock'):
            S.save_state(self.root, state)
        before = path.read_bytes()
        self.assertEqual(self.observe()['successor_hub_verified_total'], 1)
        self.assertEqual(path.read_bytes(), before)

    def test_real_queue_upload_and_both_platform_receipt_references(self):
        j = self.job
        result = {k: j[k] for k in ('item', 'param_id', 'candidate_hash', 'stage', 'timerange')}
        result.update(research_status='COMPLETE', completed_at='2026-10-25T00:00:00Z',
                      input_binding=dict(data_sha256={'synthetic': 'a'*64}, evaluation_sha256='b'*64))
        put(self.root / 'items' / j['item'] / 'result.json', result)
        put(self.root / 'freeze/result_delivery.json', dict(schema_version=1, enabled=True,
            path='/api/research/result', compatible_reader_commit='a'*40, authority_ref='test-only'))
        row = D.queue(self.root, j['item'], j['param_id'], result, 'TEST')
        class Signer:
            def sign(self, raw): return b'0' * 64
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return self.raw[:limit]
        class Open:
            def open(self, request, timeout):
                env = json.loads(request.data)
                receipt = dict(schema_version=1, purpose='RESEARCH_RESULT_ONLY', status='VERIFIED',
                    result_sha256=env['result_sha256'], candidate_sha256=env['result']['candidate_sha256'],
                    original_decision='TEST', first_received_at='2026-10-25T00:00:00Z', duplicate=False,
                    execution_qualification='NOT_GRANTED', live=False,
                    receipt_id='research-result-'+S.digest(C.canonical_bytes([env['producer_id'], env['result_sha256']])))
                response = Response(); response.raw = C.canonical_bytes(receipt)
                return response
        self.assertEqual(D.upload_once(self.root, opener=Open, signer=Signer())['state'], 'VERIFIED')
        path = self.root / 'outbox' / ('result-' + row['result_sha256'] + '.result-queued')
        actual = S.load(path)
        S.update_job(self.root, j['candidate_hash'], status='PACKAGED',
                     delivery_kind='RESEARCH_RESULT', result_sha256=row['result_sha256'])
        self.assertEqual(self.observe()['successor_hub_verified_total'], 1)
        actual['receipt_ref'] = str(PureWindowsPath(actual['receipt_ref']))
        S.atomic(path, actual)
        self.assertEqual(self.observe()['successor_hub_verified_total'], 1)
        for bad in ('../elsewhere', actual['receipt_ref'].replace('outbox\\', 'outbox/'),
                    'C:\\' + actual['receipt_ref']):
            S.atomic(path, dict(actual, receipt_ref=bad))
            self.assertEqual(self.observe()['successor_hub_verified_total'], 0)

    def test_non_object_originals_retract_current_completion_without_losing_first(self):
        self.finish(); self.observe()
        prior = self.state()['successor_followups'][self.key]['first_verified_successor']
        result = self.root / 'items' / self.job['item'] / 'result.json'
        handoff = self.root / 'handoff/HANDOFF.json'
        for path, reason in ((result, 'successor_result_not_object'),
                             (self.outbox_path, 'successor_outbox_not_object'),
                             (handoff, 'successor_handoff_not_object'),
                             (self.receipt_path, 'successor_receipt_not_object')):
            before = path.read_bytes(); put(path, [])
            self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
            state = self.state()['successor_followups'][self.key]
            self.assertEqual(state['successor_observation']['reason'], reason)
            self.assertEqual(state['first_verified_successor'], prior)
            path.write_bytes(before)
            self.assertEqual(self.observe()['successor_hub_verified_total'], 1)
        row = S.load(self.outbox_path)
        S.atomic(self.outbox_path, dict(row, result=[]))
        self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
        state = self.state()['successor_followups'][self.key]
        self.assertEqual(state['successor_observation']['reason'], 'successor_document_not_object')
        self.assertEqual(state['first_verified_successor'], prior)
        S.atomic(self.outbox_path, row)
        self.assertEqual(self.observe()['successor_hub_verified_total'], 1)

    def test_unavailable_supply_is_distinct_from_binding_and_recovers(self):
        self.finish(); self.observe()
        for error in (BlockingIOError('synthetic lock unavailable'), ValueError('supply_state_version')):
            with patch.object(S, 'state_locked', side_effect=error):
                self.assertEqual(self.observe()['successor_hub_verified_total'], 0)
            state = self.state()['successor_followups'][self.key]
            self.assertEqual(state['successor_observation']['reason'], 'successor_supply_state_unavailable')
            self.assertEqual(self.observe()['successor_hub_verified_total'], 1)

    def test_batch_string_does_not_match_as_a_substring(self):
        self.finish()
        followup = self.state()['successor_followups'][self.key]
        followup['successor_batches'] = self.job['batch_id'] + '-wrong'
        self.assertEqual(F.successor_observation(self.root, followup, S.jobs(self.root)),
                         {'state': 'UNKNOWN', 'reason': 'reservation_batches'})

    def test_crash_before_observation_commit_recovers_without_second_job(self):
        self.finish()
        original = S.atomic
        def interrupted(path, value):
            if (Path(path).name.startswith('key-') and
                    (value.get('successor_followups') or {}).get('successor_completion') == 'ALL_HUB_VERIFIED'):
                raise RuntimeError('synthetic before completion commit')
            return original(path, value)
        with patch.object(S, 'atomic', interrupted):
            with self.assertRaises(RuntimeError):
                self.observe()
        self.assertEqual(self.observe()['successor_hub_verified_total'], 1)
        self.assertEqual(len(S.jobs(self.root)), 1)


if __name__ == '__main__':
    unittest.main()
