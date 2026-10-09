"""Actual166 activation binding and local material contract only; no real entry."""
import contextlib
import copy
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
FIXED = ROOT/'fixed/run/b100/worker166-d-once-bound'
GEN = '9a87935346a64cbb942c105d82899034'
UPDATE_TASK = 'worker-self-update-local-01-001-145'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
sys.dont_write_bytecode = True


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_activation(value, d, publisher):
    need = d.need
    worker = value['worker']
    public_raw = value['publication_raw_utf8'].encode()
    need(sha(public_raw) == value['publication_sha256'], 'publication_raw_hash')
    publication = json.loads(public_raw)
    need(publication['phase'] == 'PUBLISHED_PENDING_NATIVE_ACTIVATION', 'publication_phase')
    need(publication['review_sha256'] == sha((ROOT/'PUBLISHER_REVIEW.json').read_bytes()), 'publication_review')
    for key in ('publisher_sha256', 'bootstrap_review_sha256', 'package_sha256', 'manifest_sha256',
                'source_hash', 'manifest_identity_hash', 'binding_delta_manifest_sha256'):
        need(publication[key] == publisher[key], 'publication_pin:'+key)
    expected = {'worker_version': d.VERSION, 'package_hash': d.PACKAGE, 'runtime_source_hash': d.WORKER_SOURCE,
                'source_hash': d.WORKER_SOURCE, 'manifest_identity_hash': d.MANIFEST_ID,
                'runtime_instance_id': GEN, 'worker_generation': GEN, 'runtime_pid': 8284,
                'process_started_at': '2026-10-09T16:53:43.239294+00:00',
                'startup_owner': 'task_scheduler_worker_host'}
    need(all(worker.get(k) == v for k, v in expected.items()), 'worker_identity')
    need(worker['canonical_authoritative'] is True and worker['identity_conflict'] is False, 'canonical_identity')
    rows = value['rows']
    for row in rows:
        payload = row.get('payload') or json.loads(row['payload_json'])
        need(payload['_v8_commit_seq'] == row['commit_seq']
             and payload['_v8_projection_ordinal'] == row['ordinal']
             and payload['_v8_payload_sha256'] == row['payload_sha256'], 'row_metadata_binding')
    def select(commit, ledger):
        found = [row for row in rows if row['commit_seq'] == commit and row['ledger_path'] == ledger]
        need(len(found) == 1, 'exact_activation_row_count')
        return found[0].get('payload') or json.loads(found[0]['payload_json'])
    activation = select(6853, '/opt/quant-fabric/14_ledgers/tasks.jsonl')
    result = select(6851, '/opt/quant-fabric/14_ledgers/results.jsonl')
    details = result['details']
    need(activation['task_id'] == result['task_id'] == UPDATE_TASK, 'activation_task')
    need(activation['status'] == 'completed' and activation['activation_state'] == 'ACTIVE_VERIFIED'
         and result['status'] == 'success' and activation['result_id'] == result['result_id'], 'activation_terminal')
    need(activation['activated_runtime_instance_id'] == GEN
         and activation['activated_runtime_pid'] == worker['runtime_pid']
         and activation['activated_process_started_at'] == worker['process_started_at'], 'activated_process')
    need(activation['activation_nonce'] == worker['activation_nonce'] == details['activation_nonce'], 'activation_nonce')
    need(activation['activation_checks'] == {k: True for k in ('activation_nonce', 'new_generation', 'package_hash', 'source_hash', 'version')}, 'activation_checks')
    need(activation['activation_target_version'] == d.VERSION
         and activation['activation_target_package_hash'] == details['actual_package_hash'] == d.PACKAGE
         and activation['activation_target_source_hash'] == details['actual_source_hash'] == d.WORKER_SOURCE,
         'activation_target_pins')
    need(details['update_state'] == 'STAGED_WAITING_RESULT_ACK' and details['status_ok'] is True
         and details['file_mismatches'] == [], 'staged_result')
    supervisor = details['supervisor_contract']
    parsed = supervisor['parsed_result']
    need(json.loads(supervisor['result']['stdout']) == parsed and supervisor['structured_result_valid'] is True,
         'supervisor_original_parse')
    need(parsed['principal'] == 'SYSTEM' and parsed['running_as_system'] is True
         and parsed['exit_code'] == supervisor['returncode'] == supervisor['result']['returncode'] == 0,
         'supervisor_principal')
    return {'generation': GEN, 'runtime_pid': worker['runtime_pid'], 'activation_commit': 6853,
            'task_id': UPDATE_TASK, 'principal_reported': parsed['principal'],
            'heartbeat_utc': worker['timestamp'], 'snapshot_not_live_dispatch_permission': True}


def main():
    with (ROOT/'TEST_OUTPUT.txt').open('x') as log, (ROOT/'TEST_RESULTS.json').open('x') as output:
        guard = load('bound_review_audit', ROOT/'review_audit.py')
        sys.addaudithook(guard.audit)
        d = load('exact_bound166', FIXED/'d_once.py')
        actual = json.loads((FIXED/'ACTIVATION_ORIGINAL.json').read_bytes())
        publisher = json.loads((ROOT/'PUBLISHER_REVIEW.json').read_bytes())
        cases = []

        class Binding(unittest.TestCase):
            def test_actual_identity_and_recorded_time_freshness(self):
                verified = verify_activation(actual, d, publisher)
                stamp = datetime.fromisoformat(actual['worker']['timestamp'])
                self.assertEqual(d.fresh(actual['worker'], now=stamp)['generation'], GEN)
                for key, value in [('runtime_instance_id', 'ecc31737e15047e3b30515d6ea3a8657'),
                                   ('worker_generation', 'f'*32), ('package_hash', '0'*64)]:
                    node = dict(actual['worker']); node[key] = value
                    with self.assertRaises(ValueError):
                        d.fresh(node, now=stamp)
                cases.append({'case': 'actual_activation_and_identity', **verified, 'fresh_checked_at': 'RECORDED_TIME_ONLY'})

            def test_activation_process_nonce_task_checks_and_supervisor_negative(self):
                variants = [('activated_runtime_pid', 9999), ('activated_runtime_instance_id', 'f'*32),
                            ('activation_nonce', 'wrong'), ('task_id', 'worker-self-update-other'),
                            ('activation_checks', {'activation_nonce': False})]
                for key, value in variants:
                    changed = copy.deepcopy(actual)
                    row = next(row for row in changed['rows'] if row['commit_seq'] == 6853)
                    row['payload'][key] = value
                    with self.assertRaises(ValueError):
                        verify_activation(changed, d, publisher)
                changed = copy.deepcopy(actual)
                row = next(row for row in changed['rows'] if row['commit_seq'] == 6851 and row['ledger_path'].endswith('/results.jsonl'))
                row['payload']['details']['supervisor_contract']['parsed_result']['principal'] = 'not-SYSTEM'
                with self.assertRaises(ValueError):
                    verify_activation(changed, d, publisher)
                cases.append({'case': 'activation_wrong_process_nonce_task_checks_supervisor', 'negative_cases': 6})

            def test_material_exact_bound_and_stale_hash_or_dependency_refused(self):
                common = load('pinned_original_common', FIXED.parents[1]/'worker163-candidate/maintenance010_common.py')
                expected = {common.SCOPE: common.PINS['scope'], common.OWNER: common.PINS['owner'],
                    common.BOOT: common.PINS['bootstrap'], common.CLI: common.PINS['CLI'],
                    d.ROOT/'11_packages/local-worker-client_windows_v1.zip': d.PACKAGE,
                    d.ROOT/'11_packages/local-worker-client_windows_v1_manifest.json': d.MANIFEST_RAW}
                with tempfile.TemporaryDirectory(dir=ROOT) as temp:
                    base = Path(temp)
                    names = ('d_once.py', 'collect.py', 'INPUT.json', 'DEPENDENCIES.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py')
                    for name in names:
                        (base/name).write_bytes((FIXED/name).read_bytes())
                    review = {'fixture_only_not_qualification': True, 'verdict': 'QUALIFIED_EXACT_WORKER166_D_READONLY_ONCE',
                        'task_id': d.TASK, 'reviewer_thread_id': 'unsigned-binding-fixture', 'blocking_findings': [],
                        'Provider_authorized': False, 'research_grant': False, 'Hermes_signature': False, 'resource_grant': False,
                        'files': {name: sha((base/name).read_bytes()) for name in names}}
                    real_pinned = common.pinned
                    calls = []
                    def pinned(path, digest):
                        path = Path(path)
                        if path in expected:
                            self.assertEqual(expected[path], digest); calls.append(str(path))
                            return b'PIN_MOCK_ONLY_NOT_PRODUCTION'
                        self.assertTrue(path.is_relative_to(base))
                        return real_pinned(path, digest)
                    def receipt():
                        raw = d.encode(review); (base/'REVIEW.json').write_bytes(raw); return sha(raw)
                    with patch.object(d, 'BASE', base), patch.object(common, 'pinned', side_effect=pinned):
                        d.validate_material(common, receipt()); self.assertEqual(len(calls), 6); calls.clear()
                        review['files']['d_once.py'] = sha((FIXED/'prebinding/d_once.py').read_bytes())
                        with self.assertRaisesRegex(ValueError, '^review_file_identity:d_once.py$'):
                            d.validate_material(common, receipt())
                        self.assertEqual(calls, [])
                        review['files']['d_once.py'] = sha((base/'d_once.py').read_bytes())
                        deps = json.loads((base/'DEPENDENCIES.json').read_bytes()); deps['fixed_generation'] = None
                        (base/'DEPENDENCIES.json').write_bytes(d.encode(deps))
                        review['files']['DEPENDENCIES.json'] = sha((base/'DEPENDENCIES.json').read_bytes())
                        with self.assertRaisesRegex(ValueError, '^dependency_generation_binding$'):
                            d.validate_material(common, receipt())
                        self.assertEqual(calls, [])
                cases.append({'case': 'bound_material_contract', 'old_source_hash_and_null_dependency_refused': True,
                              'original_pin_reads': 'MOCKED_NOT_PRODUCTION'})

        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Binding))
        report = {'independent_tests': 3, 'tests_run': result.testsRun, 'success': result.wasSuccessful(),
                  'failures': len(result.failures), 'errors': len(result.errors), 'cases': cases,
                  'blocked_attempts': guard.BLOCKED, 'full_suites_rerun': False, 'network_calls': 0,
                  'Provider_calls': 0, 'production_reads': 0, 'production_writes': 0, 'actual_CLI_calls': 0,
                  'current_idle_or_canary_qualification': 'NOT_CHECKED'}
        json.dump(report, output, indent=2); output.write('\n')
        print(json.dumps(report))
        return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
