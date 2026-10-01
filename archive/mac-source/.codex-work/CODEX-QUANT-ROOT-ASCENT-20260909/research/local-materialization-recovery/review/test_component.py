"""Independent local invariants; failures are findings, not acceptance.

Actual pinned v8 bytes and controller functions; synthetic canonical rows and
attestations in temporary local fixtures. No observer main or admission writes.
"""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
AREA = HERE.parent
D = AREA.parents[1]
NOW = datetime(2026, 9, 9, 18, 0, tzinfo=timezone.utc)
CAP = 'research_artifact_compact_workspace_v1'
PINS = {
    'candidate/research_program_controller.py': '55193721be223e69f3c961b72a737da27c0a455b68a0b24ca2a14654ec059e78',
    'candidate/research_program_recovery.py': '84f02358c7da4a83570b110d7bf61dc38a4102f915ee3b3c83e88a0d5767a948',
    'research/local-materialization-recovery/candidate/research_program_controller.py': '05d2b000bb6ac82c03761a7faf4dcbf35de53a6442e7ab58489d534adec65e6e',
    'research/local-materialization-recovery/candidate/research_program_recovery.py': '64e31420a5b5e6e70d6eb1a4f9b0d73175a95951ec494513a433950d78067de6',
    'research/v8-result.json': 'ea57f419b9adfdf17a36754bf2a3559a4cf508d9014097b0c3dad1cd0974aafa',
    'research/direction-control-v8/program.json': '50b2f5f18c33aa4102b7a87f35b5e48902a8f57b3fea2f6f1cd12fa5fa78caf6',
    'research/direction-control-v8/direction_control.task.json': '473d5345289ee51da75e01a129891ed2e8655ce969b49a4f74755ee58e234f4f',
    'tests/test_research_program.py': '9711551a774d8d580bd0fd8a232ff57f65a41db75ebc3436d6363bdc67acb733',
    'candidate/development_economic_interpretation.py': '1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def verify_pins():
    for relative, digest in PINS.items():
        if sha((D / relative).read_bytes()) != digest:
            raise RuntimeError('pinned_source_or_input_changed:' + relative)


verify_pins()
sys.dont_write_bytecode = True
sys.path[:0] = [str(AREA / 'candidate'), str(D / 'candidate'), str(D / 'tests')]
import research_program_recovery as r
import research_program_controller as c


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


old = module('original_program_tests', D / 'tests/test_research_program.py')
baseline = module('baseline_controller', D / 'candidate/research_program_controller.py')
baseline_recovery = module('baseline_recovery', D / 'candidate/research_program_recovery.py')
RAW = (D / 'research/v8-result.json').read_bytes()
EVIDENCE = json.loads(RAW)
PROGRAM = json.loads((D / 'research/direction-control-v8/program.json').read_bytes())
TASK_RAW = (D / 'research/direction-control-v8/direction_control.task.json').read_bytes()
OBSERVATIONS = []
TEMPORARY_DIRECTORY = tempfile.TemporaryDirectory


def isolated_directory(*args, **kwargs):
    kwargs['dir'] = HERE
    return TEMPORARY_DIRECTORY(*args, **kwargs)


def set_path(obj, path, value):
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def functions(path):
    return {n.name: ast.dump(n, include_attributes=False)
            for n in ast.parse(path.read_bytes()).body if isinstance(n, ast.FunctionDef)}


class PureTests(unittest.TestCase):
    def test_exact_inputs_and_actual_classification(self):
        verify_pins()
        before = copy.deepcopy(EVIDENCE)
        self.assertTrue(r.pre_execution_local_materialization_failure(EVIDENCE))
        self.assertFalse(r.pre_execution_transport_failure(EVIDENCE))
        self.assertEqual(EVIDENCE, before)

    def test_only_new_runtime_branch_changes_controller_functions(self):
        before = functions(D / 'candidate/research_program_controller.py')
        after = functions(AREA / 'candidate/research_program_controller.py')
        self.assertEqual(set(before), set(after))
        self.assertEqual([k for k in before if before[k] != after[k]], ['program_runtime'])
        before = functions(D / 'candidate/research_program_recovery.py')
        after = functions(AREA / 'candidate/research_program_recovery.py')
        self.assertTrue(all(after[k] == value for k, value in before.items()))
        self.assertEqual(set(after) - set(before), {
            'pre_execution_local_materialization_failure', 'validate_materialization_repair'})

    def test_legacy_transport_unchanged(self):
        legacy = copy.deepcopy(EVIDENCE)
        for errors in (['The read operation timed out'], ['artifact_transport_retry_exhausted'],
                       ['artifact_manifest_hash_mismatch'], ['ordinary_failure']):
            legacy['research_input_artifact']['errors'] = errors
            legacy['data_prepare']['artifact_errors'] = errors
            for code in ('read_timeout', 'connect_timeout', 'connection_reset', 'http_transient', 'local_io_failed'):
                legacy['research_input_artifact']['transport_failure'] = {
                    'schema_version': 'research_artifact_transport_failure_v1', 'retryable': True,
                    'stage': 'manifest_download', 'error_code': code}
                self.assertEqual(r.pre_execution_transport_failure(legacy),
                                 baseline_recovery.pre_execution_transport_failure(legacy))
                self.assertFalse(r.pre_execution_local_materialization_failure(legacy))

    def test_missing_required_booleans_or_wrong_scalar_values_deny(self):
        for key in ('status_ok', 'engine_started', 'economic_outcome', 'external_fetch_allowed', 'no_trading_started'):
            for value in (None, 'false', 0, 1, not EVIDENCE[key]):
                changed = copy.deepcopy(EVIDENCE)
                changed[key] = value
                with self.subTest(key=key, value=value):
                    self.assertFalse(r.pre_execution_local_materialization_failure(changed))

    def test_no_outcome_path_or_non_local_failure_allowed(self):
        changes = [
            (('structured_backtest_result',), {'total_trades': 0}),
            (('backtest_result_file',), 'result.zip'),
            (('research_input_artifact', 'failure_family'), 'transport'),
            (('research_input_artifact', 'failure_stage'), 'manifest_validation'),
            (('research_input_artifact', 'download_failure', 'code'), 'read_timeout'),
            (('research_input_artifact', 'download_failure', 'phase'), 'open'),
            (('research_input_artifact', 'download_failure', 'stage'), 'bundle'),
            (('research_input_artifact', 'download_failure', 'transient'), True),
            (('research_input_artifact', 'download_failure', 'economic_outcome'), True),
            (('research_input_artifact', 'download_failure', 'engine_started'), True),
            (('research_input_artifact', 'download_failure', 'retryable_same_economic_intent_only'), True),
        ]
        for path, value in changes:
            with self.subTest(path=path):
                changed = copy.deepcopy(EVIDENCE)
                set_path(changed, path, value)
                self.assertFalse(r.pre_execution_local_materialization_failure(changed))

    def test_malformed_top_level_containers_deny(self):
        for value in (None, False, [], ['x'], 'x', 1):
            self.assertFalse(r.pre_execution_local_materialization_failure(value))
        for key in ('research_input_artifact', 'backtest_command', 'data_prepare'):
            for value in (None, [], ['x'], 'x', 1):
                changed = copy.deepcopy(EVIDENCE)
                changed[key] = value
                self.assertFalse(r.pre_execution_local_materialization_failure(changed))

    def test_old_selection_outputs_unchanged(self):
        program = old.fixture()
        for status in ('pending', 'claimed', 'running', 'failed', 'stale_claim', 'completed'):
            rows = [old.task(program, 'carry', status)]
            for outcomes in ({}, {'carry': old.cash()}):
                original = copy.deepcopy((program, rows, outcomes))
                self.assertEqual(c.select_trial(program, rows, outcomes, NOW),
                                 baseline.select_trial(program, rows, outcomes, NOW))
                self.assertEqual((program, rows, outcomes), original)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = isolated_directory(prefix='runtime-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        original = copy.deepcopy(PROGRAM)
        self.write(original['trials'][0]['task_payload_path'], TASK_RAW)
        selection = {'trial': original['trials'][0],
                     'research_semantic_sha256': c.digest(original['trials'][0]['research_identity'])}
        previous = c.build_task(original, selection, self.root)
        self.previous = previous
        # Synthetic rows/attestation exercise custody checks, not authenticate Hub.
        claimed = copy.deepcopy(previous)
        claimed.update(status='claimed', claim_id='synthetic-review-claim', _v8_commit_seq=10)
        completed = copy.deepcopy(claimed)
        completed.update(status='failed', _v8_commit_seq=20)
        self.rows = [claimed, completed]
        self.program = copy.deepcopy(original)
        self.program['program_id'] = 'isolated-component-repair-fixture'
        self.successor = json.loads(TASK_RAW)
        self.successor['task_id'] += '-isolated-review-only'
        self.successor['require_worker_version'] = 'V1.1.23.109'
        self.successor['required_capabilities'].append(CAP)
        self.successor['params']['require_cashflow_worker_identity'] = {
            'version': '1.1.23.109', 'package_hash': 'a' * 64,
            'source_hash': 'b' * 64, 'manifest_identity_hash': 'c' * 64}
        self.reference = {
            'task_id': previous['task_id'], 'trial_id': 'direction_control',
            'evidence_sha256': sha(RAW), 'reason': 'pre_execution_local_materialization_repair',
            'repair': {'schema': 'explicit_local_materialization_repair_v1',
                       'required_capability': CAP,
                       'target_worker_identity': copy.deepcopy(self.successor['params']['require_cashflow_worker_identity'])}}
        self.program['engineering_predecessors'] = [self.reference]
        self.save_successor()
        self.evidence_rows = [self.received('actual-v8.json', RAW, 30)]

    def write(self, relative, raw):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def save_successor(self):
        raw = json.dumps(self.successor, sort_keys=True).encode()
        self.write('fixture/successor.json', raw)
        self.program['trials'][0].update(task_payload_path='fixture/successor.json', task_payload_sha256=sha(raw))

    def received(self, name, raw, sequence):
        self.write('03_evidence/inbox/' + name, raw)
        runtime = copy.deepcopy(self.previous['params']['require_cashflow_worker_identity'])
        runtime['worker_version'] = 'V' + runtime.pop('version')
        return {'task_id': self.previous['task_id'], 'evidence_type': 'freqtrade_min_backtest',
                'stored_as': name, 'content_sha256': sha(raw), 'kernel_commit_seq': sequence,
                'producer_attestation': {'attestation_status': 'VERIFIED', 'runtime_identity_match': True,
                    'authenticated_scope': 'node_bound', 'conflicts': [], 'runtime_identity': runtime,
                    'lineage': {'task_id': self.previous['task_id'], 'claim_id': 'synthetic-review-claim'}}}

    def run_runtime(self):
        frozen_inputs = copy.deepcopy((self.program, self.rows, self.evidence_rows))
        with patch.object(c, 'canonical_program_rows', return_value=(self.rows, self.evidence_rows)), \
                patch.object(c, 'datetime', FrozenClock):
            result = c.program_runtime(self.program, self.root)
        self.assertEqual((self.program, self.rows, self.evidence_rows), frozen_inputs)
        return result

    def replace_body(self, value):
        raw = json.dumps(value, sort_keys=True).encode()
        self.evidence_rows = [self.received('altered.json', raw, 30)]
        self.reference['evidence_sha256'] = sha(raw)

    def test_exact_raw_failed_predecessor_is_ready_only_as_explicit_repair(self):
        result, refs = self.run_runtime()
        self.assertEqual(result['status'], 'READY')
        self.assertNotIn('transport_retry_attempt', result)
        self.assertEqual(refs, {})
        self.assertEqual(r.economic_execution_identity(self.previous),
                         r.economic_execution_identity(c.build_task(self.program, result, self.root)))

    def test_no_predecessor_does_not_silently_reopen(self):
        self.program.pop('engineering_predecessors')
        self.assertEqual(self.run_runtime()[0]['status'], 'OBSERVED_IDENTITY_REQUIRES_SUCCESSOR')

    def test_failure_in_current_program_never_auto_retries_local_io(self):
        self.program = copy.deepcopy(PROGRAM)
        self.program['budget']['max_executions'] = 2
        self.program['transport_retry_policy'] = {
            'schema_version': 'pre_execution_transport_retry_v1', 'max_retries_per_trial': 1, 'cooldown_seconds': 60}
        for row in self.rows:
            row['params']['research_program_sha256'] = c.digest(self.program)
            row['timestamp'] = '2026-09-09T17:00:00Z'
        self.assertEqual(self.run_runtime()[0]['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')

    def test_existing_successor_in_flight_always_waits(self):
        result = self.run_runtime()[0]
        built = c.build_task(self.program, result, self.root)
        for status in ('pending', 'claimed', 'running', 'stale_claim'):
            with self.subTest(status=status):
                self.rows = self.rows[:2] + [dict(built, status=status)]
                self.assertEqual(self.run_runtime()[0]['status'], 'WAIT_IN_FLIGHT')

    def test_completed_successor_without_result_not_reopened(self):
        built = c.build_task(self.program, self.run_runtime()[0], self.root)
        self.rows.append(dict(built, status='completed'))
        self.assertEqual(self.run_runtime()[0]['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')

    def test_custody_authentication_sequence_and_worker_guards(self):
        original = copy.deepcopy(self.evidence_rows[0])
        mutations = [
            (('content_sha256',), '0' * 64),
            (('kernel_commit_seq',), 10),
            (('stored_as',), '../actual-v8.json'),
            (('producer_attestation', 'attestation_status'), 'UNVERIFIED'),
            (('producer_attestation', 'runtime_identity_match'), False),
            (('producer_attestation', 'authenticated_scope'), 'public'),
            (('producer_attestation', 'conflicts'), ['synthetic-conflict']),
            (('producer_attestation', 'lineage', 'claim_id'), 'unknown-claim'),
            (('producer_attestation', 'runtime_identity', 'source_hash'), '0' * 64),
        ]
        for path, value in mutations:
            with self.subTest(path=path):
                self.evidence_rows = [copy.deepcopy(original)]
                set_path(self.evidence_rows[0], path, value)
                with self.assertRaises(ValueError):
                    self.run_runtime()

    def test_artifact_identity_rejected_even_with_pinned_altered_body(self):
        value = copy.deepcopy(EVIDENCE)
        value['research_input_artifact']['bundle_sha256'] = '0' * 64
        self.replace_body(value)
        with self.assertRaisesRegex(ValueError, 'failed_local_materialization_artifact_identity'):
            self.run_runtime()

    def test_explicit_reference_failure_hash_and_cap_required(self):
        original = copy.deepcopy(self.reference)
        for key, value in [('reason', 'ordinary_failure'), ('evidence_sha256', '0' * 64), ('repair', {})]:
            with self.subTest(key=key):
                self.reference.clear()
                self.reference.update(copy.deepcopy(original))
                self.reference[key] = value
                with self.assertRaises(ValueError):
                    self.run_runtime()

    def test_ordinary_or_exposed_failure_cannot_be_first_predecessor(self):
        for key, value in [('engine_started', True), ('economic_outcome', True),
                           ('status_ok', True), ('structured_backtest_result', {'profit_abs': 1})]:
            changed = copy.deepcopy(EVIDENCE)
            changed[key] = value
            self.replace_body(changed)
            with self.assertRaisesRegex(ValueError, 'engineering_predecessor_exposed_or_unproven_failure'):
                self.run_runtime()

    def test_changed_cost_window_source_or_balance_never_repair(self):
        original = copy.deepcopy(self.successor)
        for key, value in [('fee', 0), ('timerange', '20260401-20260702'),
                           ('initial_balance', 2000), ('strategy_file_sha256', '0' * 64),
                           ('parameter_set', {'holding_hours': 24}), ('slippage_assumption', 0)]:
            with self.subTest(key=key):
                self.successor = copy.deepcopy(original)
                self.successor['params'][key] = value
                self.save_successor()
                with self.assertRaises(ValueError):
                    self.run_runtime()


class SafetyInvariants(RuntimeTests):
    # Only new safety tests in this class, not a second copy of inherited tests.
    def test_f1_later_exposure_must_invalidate_cached_predecessor_failure(self):
        changed = copy.deepcopy(EVIDENCE)
        changed.update(status_ok=True, engine_started=True, economic_outcome=True,
                       structured_backtest_result={'total_trades': 1, 'profit_total_abs': 1})
        raw = json.dumps(changed, sort_keys=True).encode()
        self.evidence_rows.append(self.received('later-exposed.json', raw, 31))
        try:
            result = self.run_runtime()[0]
        except ValueError:
            return
        OBSERVATIONS.append({'id': 'F1', 'observed': result['status'], 'expected': 'reject contradictory later exposure',
                             'fixture': 'actual raw v8 then synthetic authenticated same-claim exposed body'})
        self.fail('later exposed body was skipped after earlier cached local_io failure: ' + result['status'])

    def test_f2_all_new_worker_pins_must_be_present(self):
        identity = self.successor['params']['require_cashflow_worker_identity']
        identity.pop('package_hash')
        identity.pop('manifest_identity_hash')
        self.reference['repair']['target_worker_identity'] = copy.deepcopy(identity)
        self.save_successor()
        try:
            result = self.run_runtime()[0]
        except ValueError:
            return
        OBSERVATIONS.append({'id': 'F2', 'observed': result['status'], 'expected': 'reject missing package/manifest pins',
                             'fixture': 'explicit repair target equal to successor; two required pins absent'})
        self.fail('runtime accepted missing package_hash and manifest_identity_hash: ' + result['status'])

    def test_f3_malformed_new_stage_fields_must_deny_without_crashing(self):
        changed = copy.deepcopy(EVIDENCE)
        changed['research_input_artifact']['failure_stage'] = []
        try:
            result = r.pre_execution_local_materialization_failure(changed)
        except (TypeError, AttributeError) as error:
            OBSERVATIONS.append({'id': 'F3', 'observed': type(error).__name__, 'expected': 'False',
                                 'fixture': 'unhashable failure_stage in otherwise exact raw shape'})
            self.fail('malformed diagnostic crashes predicate: ' + type(error).__name__)
        self.assertIs(result, False)


def main():
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromModule(old),
        unittest.defaultTestLoader.loadTestsFromTestCase(PureTests),
        unittest.defaultTestLoader.loadTestsFromTestCase(RuntimeTests),
        unittest.TestSuite(SafetyInvariants(name) for name in sorted(SafetyInvariants.__dict__)
                           if name.startswith('test_f')),
    ])
    output = io.StringIO()
    with patch.object(tempfile, 'TemporaryDirectory', isolated_directory):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    verify_pins()
    receipt = {
        'schema': 'independent_local_materialization_component_review_v1',
        'observed_at_utc': datetime.now(timezone.utc).isoformat(),
        'tests': result.testsRun, 'passed': result.wasSuccessful(),
        'failures': len(result.failures), 'errors': len(result.errors),
        'test_sha256': sha(Path(__file__).read_bytes()), 'pins': PINS,
        'scope': 'Pinned actual v8 bytes, real candidate functions, isolated synthetic canonical/auth fixture; original 29 tests included',
        'findings': OBSERVATIONS, 'output': output.getvalue(),
        'canonical_writes': 0, 'network_calls': 0, 'research_executions': 0,
        'candidate_files_modified': False, 'formal_acceptance': False,
        'owner_reported_budget': {'consumed': 5, 'ceiling': 6, 'unallocated': 1, 'refund': 0},
    }
    print(json.dumps(receipt, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
