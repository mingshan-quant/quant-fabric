"""Offline proposal-boundary tests; synthetic approval is never produced."""
import copy
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import prepare_worker_binding_migration as M
import research_development_governance as G

HERE = Path(__file__).resolve().parent
DENIED = []


def boundary(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        DENIED.append(event)
        raise RuntimeError('external_calls_forbidden')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1:3]
        writing = isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        if (writing and not path.is_relative_to(HERE)) or str(path).startswith('/opt/quant-fabric'):
            DENIED.append(str(path))
            raise RuntimeError('filesystem_scope')


sys.addaudithook(boundary)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.value = json.loads((M.N/'delegation-envelope.json').read_bytes())
        self.child_raw = (M.N/'preview-child-policy-ee3e008482f6d9bc.json').read_bytes()
        self.child = json.loads(self.child_raw)
        self.base_raw = (M.N/'fresh/20260920T041628901830Z'/self.value['base_policy']['path']).read_bytes()
        self.base = json.loads(self.base_raw)
        self.child_ref = {'path': '11_packages/research_supply/'+self.child['policy_id']+'/policy.json',
                          'sha256': M.sha(self.child_raw)}
        self.manifest_raw = (HERE.parent/'package131/stage-v131/local-worker-client_windows_v1_v131_manifest.json').read_bytes()
        self.args = dict(envelope_raw=(M.N/'delegation-envelope.json').read_bytes(),
            envelope_ref=self.child['delegated_allocation']['envelope'], base_raw=self.base_raw,
            prior_children=[(self.child_ref, self.child_raw)], target_manifest_raw=self.manifest_raw,
            target_manifest_ref={'path': '11_packages/local-worker-client_windows_v1_manifest.json', 'sha256': M.sha(self.manifest_raw)},
            last_child_index=1, now=datetime(2026, 9, 20, 6, 10, tzinfo=timezone.utc))

    def proposal(self):
        return M.propose(**self.args)

    def set_manifest(self, mutate):
        value = json.loads(self.args['target_manifest_raw']); mutate(value)
        raw = M.encoded(value)
        self.args['target_manifest_raw'] = raw
        self.args['target_manifest_ref']['sha256'] = M.sha(raw)

    def test_01_real131_projection_changes_only_identity(self):
        value = self.proposal()
        child = value['next_child_preview_without_approval_binding']
        expected = M.make_child(self.value, self.base, self.args['envelope_ref'], 2,
                               self.value['history_policies']+[self.child_ref])
        self.assertEqual({k for k in child if child[k] != expected[k]}, {'worker_version', 'worker_identity'})
        self.assertEqual(child['worker_version'], '1.1.23.131')
        self.assertEqual(child['worker_identity']['manifest_identity_hash'], '87d0d9ae8471d5ab47c0f4a2a7dc76a92a5d1b4d2dab780c13043ba6ff9007bc')

    def test_02_original_policy_envelope_and_counts_unmodified(self):
        before = copy.deepcopy(self.args)
        value = self.proposal()
        self.assertEqual(self.args, before)
        request = value['request']
        self.assertEqual(request['unchanged']['caps'], {'max_proposals': 6, 'max_economic_runs': 3, 'max_worker_seconds': 7200})
        self.assertEqual(request['unchanged']['old_charges']['worker_seconds'], 1800)
        self.assertEqual(request['reservation_accounting']['existing_child_reservations_worker_seconds'], 2400)
        self.assertEqual(request['reservation_accounting']['remaining_child_reservations_worker_seconds'], 4800)
        self.assertEqual(request['first_eligible_child_index'], 2)
        self.assertEqual(request['last_eligible_child_index'], 3)

    def test_03_no_approval_admission_or_acceptance(self):
        value = self.proposal(); request = value['request']
        self.assertTrue(value['preview_is_not_admissible'])
        self.assertEqual(request['status'], 'UNSIGNED_REVIEW_REQUEST_NOT_AUTHORITY_NOT_ADMISSIBLE')
        for key in ('deployment_performed', 'governance_approved', 'independent_acceptance',
                    'new_allocation', 'budget_refund', 'economic_or_model_attempt'):
            self.assertIs(request[key], False)
        self.assertNotIn('governance_decision', request)

    def test_04_current_v1_rejects_unsigned_identity_override(self):
        policy = self.proposal()['next_child_preview_without_approval_binding']
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            root = Path(directory)
            old = root/self.child_ref['path']; old.parent.mkdir(parents=True); old.write_bytes(self.child_raw)
            with patch.object(G, 'envelope', return_value=(self.value, self.base)):
                with self.assertRaisesRegex(ValueError, 'child_policy_changed'):
                    G.verify_child(root, policy)

    def test_05_envelope_pin_change_rejected(self):
        self.args['envelope_raw'] += b' '
        with self.assertRaisesRegex(ValueError, 'envelope_raw_pin'):
            self.proposal()

    def test_06_base_pin_change_rejected(self):
        self.args['base_raw'] += b' '
        with self.assertRaisesRegex(ValueError, 'base_raw_pin'):
            self.proposal()

    def test_07_prior_policy_mutation_not_reinterpreted(self):
        old = copy.deepcopy(self.child); old['worker_version'] = '1.1.23.131'
        raw = M.encoded(old)
        self.args['prior_children'] = [({**self.child_ref, 'sha256': M.sha(raw)}, raw)]
        with self.assertRaisesRegex(ValueError, 'prior_child_requires_its_original_binding'):
            self.proposal()

    def test_08_missing_prior_child_or_skipped_index_rejected(self):
        self.args['last_child_index'] = 2
        with self.assertRaisesRegex(ValueError, 'complete_reserved_prefix_required'):
            self.proposal()

    def test_09_exhausted_or_boolean_index_rejected(self):
        for index in (0, 3, 4, True):
            with self.subTest(index=index):
                self.args['last_child_index'] = index
                with self.assertRaisesRegex(ValueError, 'remaining_child_required'):
                    self.proposal()

    def test_10_expiry_not_extended(self):
        self.args['now'] = M.timestamp(self.value['expires_at'])
        with self.assertRaisesRegex(ValueError, 'supply_policy_outside_window'):
            self.proposal()

    def test_11_manifest_raw_hash_exact(self):
        self.args['target_manifest_raw'] += b' '
        with self.assertRaisesRegex(ValueError, 'target_manifest_raw_pin'):
            self.proposal()

    def test_12_no_minimum_version_or_wildcard(self):
        for version in ('V1.1.23.130', 'V1.1.23.133', '>=1.1.23.131', 'V1.1.23.*'):
            self.set_manifest(lambda m: m.update(worker_version=version))
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'explicit_131_or_132'):
                self.proposal()

    def test_13_132_requires_distinct_exact_request_not_131_authority(self):
        old = self.proposal()
        self.set_manifest(lambda m: m.update(worker_version='V1.1.23.132'))
        new = self.proposal()
        self.assertNotEqual(old['request_sha256'], new['request_sha256'])
        self.assertEqual(new['request']['status'], old['request']['status'])
        self.assertFalse(new['request']['governance_approved'])

    def test_14_profile_changes_not_identity_only(self):
        self.set_manifest(lambda m: next(r for r in m['files'] if r['path']=='qf_research_profile_guard.mjs').update(sha256='a'*64))
        with self.assertRaisesRegex(ValueError, 'research_profile_changed'):
            self.proposal()

    def test_15_client_hash_binding(self):
        self.set_manifest(lambda m: m.update(source_hash='a'*64))
        with self.assertRaisesRegex(ValueError, 'manifest_client_binding'):
            self.proposal()

    def test_16_path_escape_rejected(self):
        self.args['target_manifest_ref']['path'] = '../outside.json'
        with self.assertRaisesRegex(ValueError, 'reference_path'):
            self.proposal()


if __name__ == '__main__':
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(MigrationTests))
    pins = {str(p): M.sha(p.read_bytes()) for p in (Path(__file__), HERE/'prepare_worker_binding_migration.py',
        M.N/'delegation-envelope.json', M.N/'preview-child-policy-ee3e008482f6d9bc.json',
        M.N/'governance-session/decision.json', M.N/'candidate/research_development_governance.py')}
    receipt = {'scope': 'OFFLINE_UNSIGNED_PROPOSAL_ONLY_NOT_RUNTIME_OR_ACCEPTANCE', 'optimize': sys.flags.optimize,
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'passed': result.wasSuccessful(), 'source_hashes': pins, 'denied_attempts': DENIED,
        'network_calls': 0, 'model_calls': 0, 'production_writes': 0, 'log': log.getvalue()}
    path = HERE/('tests-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-O'+str(sys.flags.optimize)+'.json')
    with path.open('x') as stream:
        json.dump(receipt, stream, sort_keys=True, indent=2)
    print(log.getvalue())
    print(json.dumps({'receipt': str(path), 'sha256': M.sha(path.read_bytes())}))
    raise SystemExit(not result.wasSuccessful())
