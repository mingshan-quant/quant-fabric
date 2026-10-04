"""Synthetic matching tests, NOT real signatures, Registry acceptance or grants."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import canonical_result_binding as candidate


class Fixture:
    def __init__(self, root):
        self.root = Path(root)
        self.errors = []
        self.root_hash = 'a' * 64
        self.request = {'task_id': 'synthetic-task', 'source_id': 'synthetic-source',
                        'target_manifest': self.write('04_reports/target.json', {'synthetic': True})}
        self.capture = {'binding': {'task_id': self.request['task_id'], 'source_id': self.request['source_id'], 'run_id': 'native-run'},
                        'execution': {'origin': 'observed_process', 'reason': 'exited', 'native_exit_code': 0, 'raw_complete': True},
                        'result_available': True}
        self.record = {'phase': 'CAPTURED_AWAITING_ACCEPTANCE', 'claim_id': 'synthetic-claim',
                       'native_review_id': 'native-run', 'native_start_observed': True,
                       'claimed_at': '2026-10-04T20:00:00Z',
                       'capture_receipt': self.write('04_reports/capture.json', self.capture)}
        self.link = {'schema': 'quant-fabric/engineering-review-result-link/1',
                     'task_id': self.request['task_id'], 'source_id': self.request['source_id'],
                     'claim_id': self.record['claim_id'], 'native_run_id': self.record['native_review_id'],
                     'target_manifest': self.request['target_manifest'], 'capture_receipt': self.record['capture_receipt']}
        self.p2 = {'SYNTHETIC_NOT_ACCEPTANCE': True, 'engineering_review_result_link': self.link}
        self.sig = {'SYNTHETIC_NOT_SIGNATURE': True, 'review_id': 'acceptor-uuid-distinct-from-run',
                    'manifest_path': str(self.root/'04_reports/target.json'),
                    'manifest_sha256': self.request['target_manifest']['sha256'],
                    'active_root_sha256': self.root_hash, 'reviewed_at': '2026-10-04T20:01:00Z'}
        self.persist()

    def write(self, path, value):
        p = self.root/path; p.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(value).encode(); p.write_bytes(data)
        return {'path': path, 'sha256': hashlib.sha256(data).hexdigest()}

    def persist(self):
        ref = self.write('15_hub_acceptance/review_snapshots/p2.json', self.p2)
        self.sig.update(p2_snapshot_path=str(self.root/ref['path']), p2_snapshot_sha256=ref['sha256'])
        sigref = self.write('15_hub_acceptance/synthetic.json', self.sig)
        self.row = {'canonical_accepted': True, 'source': 'signed_hub_acceptance_v3',
                    'manifest_path': self.sig['manifest_path'], 'manifest_sha256': self.sig['manifest_sha256'],
                    'active_root_sha256': self.sig['active_root_sha256'],
                    'acceptance_evidence_path': str(self.root/sigref['path']), 'acceptance_evidence_sha256': sigref['sha256']}

    def root_sha256(self): return self.root_hash
    def refresh(self): return {'canonical_accepted': [self.row]}
    def acceptance_contract_errors(self, sig): return self.errors  # DOUBLED authority, never production evidence
    def match(self): return candidate.associate(self.root, self, self.request, self.record)


class ResultBinding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(self.tmp.name)
        self.p1 = patch('subprocess.run', side_effect=AssertionError('forbidden process'))
        self.p2 = patch('subprocess.Popen', side_effect=AssertionError('forbidden process'))
        self.p1.start(); self.p2.start(); self.addCleanup(patch.stopall)

    def test_uuid_is_distinct_and_collect_only_replay_is_read_only(self):
        before = {str(p): p.read_bytes() for p in self.f.root.rglob('*') if p.is_file()}
        record = copy.deepcopy(self.f.record)
        a = self.f.match(); b = self.f.match()
        self.assertEqual(a, b); self.assertNotEqual(a['canonical_review_id'], a['native_run_id'])
        self.assertEqual(record, self.f.record)
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.f.root.rglob('*') if p.is_file()})

    def test_each_link_identity_mismatch_is_unassociated(self):
        for key in self.f.link:
            with self.subTest(key=key):
                old = self.f.link[key]; self.f.link[key] = 'wrong'; self.f.persist()
                self.assertIsNone(self.f.match()); self.f.link[key] = old

    def test_old_p2_without_new_link_is_not_fabricated_or_adopted(self):
        self.f.p2 = {'old_snapshot_preserved': True}; self.f.persist()
        self.assertIsNone(self.f.match())

    def test_bad_signature_or_registry_row_is_not_associated(self):
        self.f.errors = ['signature_mismatch']
        with self.assertRaisesRegex(ValueError, 'existing_signature_contract'): self.f.match()
        self.f.errors = []; self.f.row['canonical_accepted'] = False
        self.assertIsNone(self.f.match())

    def test_pin_drift_and_snapshot_escape_fail_closed(self):
        (self.f.root/'15_hub_acceptance/review_snapshots/p2.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'reference_pin'): self.f.match()
        self.f.persist(); self.f.sig['p2_snapshot_path'] = '/tmp/outside.json'
        ref = self.f.write('15_hub_acceptance/synthetic.json', self.f.sig)
        self.f.row['acceptance_evidence_sha256'] = ref['sha256']
        with self.assertRaisesRegex(ValueError, 'p2_location'): self.f.match()

    def test_current_root_and_old_review_time_fail_closed(self):
        self.f.root_hash = 'b'*64
        with self.assertRaisesRegex(ValueError, 'acceptance_identity'): self.f.match()
        self.f.root_hash = 'a'*64; self.f.sig['reviewed_at'] = '2026-10-04T19:59:00Z'; self.f.persist()
        with self.assertRaisesRegex(ValueError, 'acceptance_identity'): self.f.match()

    def test_abnormal_capture_and_identity_are_rejected(self):
        original = copy.deepcopy(self.f.capture)
        for key, value in [('reason', 'timeout'), ('reason', 'interrupted'), ('native_exit_code', False), ('raw_complete', False)]:
            self.f.capture = copy.deepcopy(original); self.f.capture['execution'][key] = value
            self.f.record['capture_receipt'] = self.f.write('04_reports/capture.json', self.f.capture)
            with self.assertRaisesRegex(ValueError, 'capture_not_normal'): self.f.match()
        self.f.capture = original; self.f.capture['binding']['run_id'] = 'wrong'
        self.f.record['capture_receipt'] = self.f.write('04_reports/capture.json', self.f.capture)
        with self.assertRaisesRegex(ValueError, 'capture_identity'): self.f.match()

    def test_unknown_and_failed_phases_cannot_be_promoted(self):
        for phase in ('UNKNOWN', 'CAPTURE_FAILED', 'CLAIMED', 'DISPATCH_REQUESTED'):
            self.f.record['phase'] = phase; self.assertIsNone(self.f.match())


if __name__ == '__main__': unittest.main()
