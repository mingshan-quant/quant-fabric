"""Real local files/SQLite/locks with explicit finite API and I/O test doubles."""
import ast
import copy
from contextlib import closing
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = Path(__file__).resolve().parent
BASE_SNAPSHOT = HERE.parent/'followup-v3'
spec = importlib.util.spec_from_file_location('activation_v3', HERE/'enable_v7.py')
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)
POLICY_SHA = 'be0e651f7c146e4d4d7c6c5e63930d9939b9d6c2ef1a57b1af12327dcd0af9ca'


def native_function(filename, name, dependencies):
    receipt = json.loads((BASE_SNAPSHOT/'NATIVE_SOURCE_READBACK.json').read_text())
    pin = next(item['sha256'] for item in receipt['files'] if item['name'] == filename)
    tree = ast.parse(e.read(BASE_SNAPSHOT/'native-source'/filename, pin))
    matches = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(matches) == 1
    namespace = dict(dependencies)
    exec(compile(ast.Module(body=matches, type_ignores=[]), filename, 'exec'), namespace)
    return namespace[name]


def claim_function(name, dependencies):
    receipt = json.loads((BASE_SNAPSHOT/'CLAIM_SOURCE_READBACK.json').read_text())
    pin = next(item['sha256'] for item in receipt['functions'] if item['name'] == name)
    raw = e.read(BASE_SNAPSHOT/'claim-source'/(name+'.py'), pin)
    namespace = dict(dependencies)
    exec(compile(raw, name+'.py', 'exec'), namespace)
    return namespace[name]


class API:
    def __init__(self, root):
        self.root = root
        self.policy_sha256 = POLICY_SHA
        self.validation_error = False
        self.validation_hook = None
        self.worker_hook = None
        self.preview_hook = None
        self.worker_calls = 0
        self.identity = {'worker_version': 'V1.1.23.108', 'package_hash': 'a'*64,
                         'runtime_source_hash': 'b'*64, 'manifest_identity_hash': 'c'*64,
                         'runtime_instance_id': 'fixture-generation-108'}
        self.gate = {'dispatch_eligible': True, 'decision': 'ALLOW', 'blockers': [],
                     'canonical_runtime_age_seconds': 1, 'canonical_identity': self.identity}

    def now(self):
        return datetime(2026, 9, 9, 14, tzinfo=timezone.utc)

    def verify_claim_pin_guard(self, root, task):
        return {'scope': 'FINITE_TRANSACTION_TEST_ASSUMPTION', 'live_deployment': False}

    def check_modules(self):
        pass  # Finite synthetic API; no claim of native module integration.

    def validate_program(self, program):
        return program

    def digest(self, value):
        return e.sha(e.encoded(value))

    def build_task(self, program, selection, root):
        return {'task_id': 'fixture-v7-baseline', 'task_type': 'freqtrade_min_backtest',
                'require_worker_version': 'V1.1.23.108', 'required_capabilities': [e.CAP],
                'params': {'research_program_id': e.NEW, 'research_semantic_sha256': selection['research_semantic_sha256'],
                           'require_native_execution_contract_v1': True,
                           'require_cashflow_worker_identity': {'version': '1.1.23.108', 'package_hash': 'a'*64,
                                                               'source_hash': 'b'*64, 'manifest_identity_hash': 'c'*64}}}

    def classify(self, kind, params):
        return 'RESEARCH_EXECUTION' if kind == 'freqtrade_min_backtest' else 'RECOVERY_SAFE'

    def worker_gate(self, task, root):
        self.worker_calls += 1
        if self.worker_hook:
            self.worker_hook(self.worker_calls)
        return copy.deepcopy(self.gate)

    def preview(self, task, root, candidate, *, waiting=False):
        assert json.loads(e.read(root/e.REGISTRY))['programs'][0]['enabled'] is True
        assert candidate['programs'][-1]['path'] == e.NEW_PATH
        if self.preview_hook:
            self.preview_hook()

    def validate_registered_task(self, task, root):
        active = [r for r in json.loads(e.read(root/e.REGISTRY))['programs'] if r.get('enabled')]
        if active[0]['path'] != e.NEW_PATH:
            raise ValueError('program_admission_identity')
        if self.validation_hook:
            self.validation_hook()
        if self.validation_error:
            raise ValueError('primary_postwrite_validation')


def append_task(root, tid, status='failed', claim=None, semantic='old-carry', expiry=None, timeout=1):
    with closing(sqlite3.connect(root/e.DB, timeout=timeout)) as connection, connection:
        seq = connection.execute('SELECT coalesce(max(commit_seq),0)+1 FROM outbox').fetchone()[0]
        payload = {'task_id': tid, 'task_type': 'freqtrade_min_backtest', 'status': status,
                   'claim_id': claim, 'lease_expires_at': expiry,
                   'params': {'research_program_id': e.OLD, 'research_semantic_sha256': semantic}}
        connection.execute('INSERT INTO outbox VALUES(?,?,?,?)', (seq, 0, str(root/'14_ledgers/tasks.jsonl'), json.dumps(payload)))


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='v3-test-', dir=HERE)
        self.root = Path(self.temp.name)
        for path in ['09_configs', '10_scripts', '14_ledgers', str(Path(e.OLD_PATH).parent), str(Path(e.NEW_PATH).parent)]:
            (self.root/path).mkdir(parents=True, exist_ok=True)
        self.old = e.encoded({'program_id': e.OLD, 'fixture': True})
        (self.root/e.OLD_PATH).write_bytes(self.old)
        self.old_sha = e.sha(self.old)
        self.program = {'program_id': e.NEW, 'budget': {'max_executions': 1},
                        'trials': [{'trial_id': 'baseline', 'research_identity': {'fixture': 'one-new-baseline'}}]}
        (self.root/e.NEW_PATH).write_bytes(e.encoded(self.program))
        self.new_sha = e.sha(e.read(self.root/e.NEW_PATH))
        self.original = e.encoded({'schema_version': 'governed_research_program_registry_v1', 'retained': 'foreign-field',
                                  'programs': [{'enabled': True, 'path': e.OLD_PATH, 'sha256': self.old_sha}]})
        (self.root/e.REGISTRY).write_bytes(self.original)
        (self.root/e.POLICY).write_bytes((BASE_SNAPSHOT/'native-source/task_lifecycle_closure_audit.py').read_bytes())
        with closing(sqlite3.connect(self.root/e.DB)) as connection, connection:
            connection.execute('CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_json TEXT)')
        for tid in sorted(e.ORIGINALS):
            append_task(self.root, tid)
        self.api = API(self.root)
        self.directory = self.root/'report'
        self.observer = self.root/'observer.lock'

    def tearDown(self):
        self.temp.cleanup()

    def run_helper(self, enable=True, event=None):
        return e.run(self.root, e.sha(self.original), self.new_sha, self.api, self.directory,
                     self.observer, enable=enable, old_sha=self.old_sha, io=e.FileIO(event))

    def restore(self, event=None):
        path = self.directory/'intent.json'
        return e.restore(self.root, path, e.sha(e.read(path)), e.sha(self.original), self.api,
                         self.observer, io=e.FileIO(event))

    def status(self, name='receipt.json'):
        return json.loads(e.read(self.directory/name))['status']

    @staticmethod
    def fail_at(*events):
        def event(label):
            if label in events:
                raise OSError('injected_'+label.replace(':', '_'))
        return event

    def test_preview_no_registry_effect(self):
        result = self.run_helper(False)
        self.assertEqual(result['status'], 'PREVIEW_PASS_NOT_ENABLED')
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertFalse((self.directory/'intent.json').exists())

    def test_enable_restore_and_replay(self):
        self.assertEqual(self.run_helper()['status'], 'ENABLED_NO_ENQUEUE')
        self.assertEqual(self.restore()['status'], 'RESTORED')
        self.assertEqual(self.restore()['status'], 'PREIMAGE_VERIFIED_NO_WRITE')
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_intent_durable_before_registry_write(self):
        def event(label):
            if label == 'registry_enable:before_write':
                self.assertEqual(self.status('intent.json'), 'MUTATION_INTENT_RECOVERY_REQUIRED')
                self.assertEqual(self.status(), 'MUTATION_INTENT_RECOVERY_REQUIRED')
        self.run_helper(event=event)

    def test_final_receipt_failure_rolls_back(self):
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=self.fail_at('receipt_final:before_write'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertEqual(self.status(), 'ROLLED_BACK')
        self.assertEqual(caught.exception.result['primary_error']['code'], 'injected_receipt_final_before_write')

    def test_receipt_after_replace_failure_rolls_back(self):
        with self.assertRaises(e.ActivationFailure):
            self.run_helper(event=self.fail_at('receipt_final:after_replace'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertEqual(self.status(), 'ROLLED_BACK')

    def test_rollback_write_failure_preserves_primary_and_recovery(self):
        self.api.validation_error = True
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=self.fail_at('registry_rollback:before_write'))
        result = caught.exception.result
        self.assertEqual(result['primary_error']['code'], 'primary_postwrite_validation')
        self.assertEqual(result['recovery_error']['code'], 'injected_registry_rollback_before_write')
        self.assertEqual(result['registry_state'], 'CANDIDATE')
        self.assertEqual(self.status(), 'RECOVERY_REQUIRED')
        self.api.validation_error = False
        self.assertEqual(self.restore()['status'], 'RESTORED')

    def test_rollback_after_replace_is_not_durability_success(self):
        self.api.validation_error = True
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=self.fail_at('registry_rollback:after_replace'))
        self.assertEqual(caught.exception.result['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(caught.exception.result['registry_state'], 'PREIMAGE')
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_registry_after_replace_failure_recovered(self):
        with self.assertRaises(e.ActivationFailure):
            self.run_helper(event=self.fail_at('registry_enable:after_replace'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertEqual(self.status(), 'ROLLED_BACK')

    def test_intent_write_failure_has_no_mutation(self):
        with self.assertRaises(OSError):
            self.run_helper(event=self.fail_at('intent:before_write'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertFalse((self.directory/'receipt.json').exists())

    def test_report_directory_durability_failure_has_no_mutation(self):
        with self.assertRaises(OSError):
            self.run_helper(event=self.fail_at('report_directory:before_fsync'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertFalse((self.directory/'intent.json').exists())

    def test_receipt_intent_write_failure_has_no_mutation(self):
        with self.assertRaises(e.ActivationFailure):
            self.run_helper(event=self.fail_at('receipt_intent:before_write'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertNotEqual(self.status(), 'PREVIEW_PASS_NOT_ENABLED')

    def test_failed_failure_receipt_leaves_intent_and_separate_evidence(self):
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=self.fail_at('receipt_final:before_write', 'receipt_failure:before_write'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertEqual(self.status(), 'MUTATION_INTENT_RECOVERY_REQUIRED')
        self.assertEqual(self.status('failure.json'), 'ROLLED_BACK')
        self.assertTrue(caught.exception.result['evidence_write_errors'])

    def test_total_postmutation_evidence_failure_still_has_intent(self):
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=self.fail_at('receipt_final:before_write', 'recovery_intent:before_write',
                                               'failure_evidence:before_write', 'receipt_failure:before_write'))
        self.assertEqual(caught.exception.result['registry_state'], 'CANDIDATE')
        self.assertEqual(self.status(), 'MUTATION_INTENT_RECOVERY_REQUIRED')
        self.assertEqual(self.status('intent.json'), 'MUTATION_INTENT_RECOVERY_REQUIRED')
        self.assertEqual(self.restore()['status'], 'RESTORED')

    def test_foreign_write_after_enable_is_never_rolled_back(self):
        foreign = e.encoded({'foreign': 'writer'})
        def foreign_write():
            (self.root/e.REGISTRY).write_bytes(foreign)
            raise ValueError('primary_postwrite_validation')
        self.api.validation_hook = foreign_write
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper()
        self.assertEqual(e.read(self.root/e.REGISTRY), foreign)
        self.assertEqual(caught.exception.result['status'], 'FOREIGN_WRITE_PRESERVED')

    def test_foreign_write_at_restore_cas_is_preserved(self):
        self.api.validation_error = True
        foreign = e.encoded({'foreign': 'before-CAS'})
        def event(label):
            if label == 'registry_rollback:before_replace':
                (self.root/e.REGISTRY).write_bytes(foreign)
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=event)
        self.assertEqual(e.read(self.root/e.REGISTRY), foreign)
        self.assertEqual(caught.exception.result['status'], 'FOREIGN_WRITE_PRESERVED')

    def test_foreign_write_at_enable_cas_is_preserved(self):
        foreign = e.encoded({'foreign': 'before-enable-CAS'})
        def event(label):
            if label == 'registry_enable:before_replace':
                (self.root/e.REGISTRY).write_bytes(foreign)
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_helper(event=event)
        self.assertEqual(e.read(self.root/e.REGISTRY), foreign)
        self.assertEqual(caught.exception.result['status'], 'FOREIGN_WRITE_PRESERVED')

    def test_restore_requires_exact_intent_pin(self):
        self.run_helper()
        candidate = e.read(self.root/e.REGISTRY)
        with self.assertRaisesRegex(ValueError, 'CAS:intent.json'):
            e.restore(self.root, self.directory/'intent.json', 'f'*64, e.sha(self.original), self.api, self.observer)
        self.assertEqual(e.read(self.root/e.REGISTRY), candidate)

    def test_explicit_restore_failure_never_reenables(self):
        self.run_helper()
        with self.assertRaises(e.ActivationFailure) as caught:
            self.restore(event=self.fail_at('receipt_final:before_write'))
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertEqual(caught.exception.result['status'], 'RESTORED_WITH_RECEIPT_ERROR')

    def test_explicit_restore_uncertain_fsync_is_not_success(self):
        self.run_helper()
        with self.assertRaises(e.ActivationFailure) as caught:
            self.restore(event=self.fail_at('registry_restore:after_replace'))
        self.assertEqual(caught.exception.result['status'], 'RECOVERY_REQUIRED_PREIMAGE_OBSERVED')
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_restore_retry_reuses_exact_intent(self):
        self.run_helper()
        with self.assertRaises(e.ActivationFailure):
            self.restore(event=self.fail_at('registry_restore:before_write'))
        self.assertEqual(self.restore()['status'], 'RESTORED')

    def test_reused_intent_must_be_durable_before_restore(self):
        self.run_helper()
        with self.assertRaises(e.ActivationFailure):
            self.restore(event=self.fail_at('registry_restore:before_write'))
        candidate = e.read(self.root/e.REGISTRY)
        with self.assertRaises(OSError):
            self.restore(event=self.fail_at('restore_intent_reuse:before_fsync'))
        self.assertEqual(e.read(self.root/e.REGISTRY), candidate)
        self.assertEqual(self.status('restore-intent.json'), 'RESTORE_INTENT_RECOVERY_REQUIRED')

    def test_preimage_recovery_must_confirm_durability(self):
        self.run_helper()
        with self.assertRaises(e.ActivationFailure):
            self.restore(event=self.fail_at('registry_restore:after_replace'))
        with self.assertRaises(OSError):
            self.restore(event=self.fail_at('preimage_confirm:before_fsync'))
        self.assertFalse((self.directory/'recovery-readback.json').exists())
        result = self.restore()
        self.assertEqual(result['status'], 'PREIMAGE_VERIFIED_NO_WRITE')
        self.assertEqual(result['mutation_outcome'], 'VERIFIED_PREIMAGE')

    def test_restore_refuses_foreign_write(self):
        self.run_helper()
        foreign = e.encoded({'foreign': True})
        (self.root/e.REGISTRY).write_bytes(foreign)
        with self.assertRaisesRegex(ValueError, 'foreign_registry_write_preserved'):
            self.restore()
        self.assertEqual(e.read(self.root/e.REGISTRY), foreign)

    def test_restore_refuses_admitted_task(self):
        self.run_helper()
        append_task(self.root, 'fixture-v7-baseline', 'pending')
        with self.assertRaisesRegex(ValueError, 'cannot_cancel'):
            self.restore()

    def test_abrupt_process_death_leaves_intent_recoverable(self):
        code = """import os,sys;from pathlib import Path
sys.path.insert(0,sys.argv[1]);from test_transactions import e,API
root=Path(sys.argv[2]);api=API(root)
def crash(label):
    if label=='registry_enable:after_fsync': os._exit(77)
e.run(root,e.sha(e.read(root/e.REGISTRY)),e.sha(e.read(root/e.NEW_PATH)),api,root/'report',root/'observer.lock',enable=True,old_sha=e.sha(e.read(root/e.OLD_PATH)),io=e.FileIO(crash))
"""
        run = subprocess.run([sys.executable, '-B', '-c', code, str(HERE), str(self.root)], capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 77, run.stderr.decode())
        self.assertEqual(self.status(), 'MUTATION_INTENT_RECOVERY_REQUIRED')
        self.assertNotEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertEqual(self.restore()['status'], 'RESTORED')

    def test_live_native_policy_literal_input(self):
        self.assertEqual(e.sha(e.read(self.root/e.POLICY)), POLICY_SHA)
        self.assertIn('stale_claim', e.policy(self.root, POLICY_SHA)['TERMINAL'])
        self.assertEqual(e.policy(self.root, POLICY_SHA)['ACTIVE'], {'pending', 'claimed', 'running', 'need_worker_upgrade'})

    def test_expired_claim_is_charged_not_active(self):
        tid = sorted(e.ORIGINALS)[0]
        append_task(self.root, tid, 'stale_claim', 'one', expiry='2026-09-02T06:00:00+00:00')
        append_task(self.root, tid, 'stale_claim', 'two', expiry='2026-09-06T02:51:00+00:00')
        result = self.run_helper(False)['canonical_recount']
        self.assertEqual(result['consumed_attempts'], 4)
        self.assertFalse(result['retry_authorized'])

    def test_invalid_stale_expiry_refuses(self):
        for expiry in [None, '2026-09-10T00:00:00+00:00', '2026-09-01T00:00:00']:
            with self.subTest(expiry=expiry):
                append_task(self.root, sorted(e.ORIGINALS)[0], 'stale_claim', expiry=expiry)
                with self.assertRaisesRegex(ValueError, 'stale_claim_expiry_unproven'):
                    self.run_helper(False)

    def test_reopened_or_unknown_current_status_refuses(self):
        for status in ['pending', 'NEW_UNKNOWN_STATE']:
            with self.subTest(status=status):
                append_task(self.root, sorted(e.ORIGINALS)[0], status)
                with self.assertRaisesRegex(ValueError, 'competing_economic_attempt'):
                    self.run_helper(False)

    def test_ceiling_and_semantic_replay_refuse(self):
        for i in range(3):
            append_task(self.root, 'root-ascent-extra-'+str(i))
        with self.assertRaisesRegex(ValueError, 'six_attempt_ceiling'):
            self.run_helper()

    def test_baseline_semantic_replay_refuses(self):
        semantic = self.api.digest(self.program['trials'][0]['research_identity'])
        append_task(self.root, 'old-observed-baseline', semantic=semantic)
        with self.assertRaisesRegex(ValueError, 'baseline_semantic'):
            self.run_helper()

    def test_worker_106_or_stale_is_not_faked(self):
        self.api.gate.update(dispatch_eligible=False, decision='DEFER_EXTERNAL_BLOCKER', blockers=['canonical_runtime_stale'])
        self.api.identity['worker_version'] = 'V1.1.23.106'
        with self.assertRaisesRegex(ValueError, 'worker_dispatch_gate_not_allow'):
            self.run_helper()
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_exact_worker_identity_mismatch_refuses(self):
        self.api.identity['package_hash'] = 'd'*64
        with self.assertRaisesRegex(ValueError, 'worker_exact_identity'):
            self.run_helper()

    def test_policy_change_after_final_recount_refuses(self):
        def hook(count):
            if count == 2:
                (self.root/e.POLICY).write_bytes(e.read(self.root/e.POLICY)+b'\n')
        self.api.worker_hook = hook
        with self.assertRaisesRegex(ValueError, 'CAS:task_lifecycle'):
            self.run_helper()
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_canonical_write_bypassing_admission_flock_is_fenced(self):
        outcomes = []
        def hook(count):
            if count == 2:
                def writer():
                    try:
                        append_task(self.root, 'noncooperating-writer', 'pending', timeout=0.05)
                        outcomes.append('COMMITTED')
                    except sqlite3.OperationalError:
                        outcomes.append('LOCKED')
                thread = threading.Thread(target=writer)
                thread.start(); thread.join(timeout=2)
                self.assertFalse(thread.is_alive())
        self.api.worker_hook = hook
        self.run_helper()
        self.assertEqual(outcomes, ['LOCKED'])

    def test_native_readonly_program_query_does_not_deadlock_fence(self):
        query = native_function('research_program_controller.py', 'canonical_program_rows', {
            'ROOT': self.root, 'sqlite3': sqlite3, 'time': time, 'json': json, 'digest': self.api.digest})
        with e.canonical_write_fence(self.root):
            self.assertEqual(query(self.program, self.root), ([], []))

    def test_native_ingestion_refuses_stale_worker_before_pending(self):
        self.check_native_normalization_gate('canonical_runtime_stale', pool_deferred=True)

    def test_native_ingestion_refuses_106_before_pending(self):
        self.check_native_normalization_gate('required_worker_version_mismatch', pool_deferred=False)

    def check_native_normalization_gate(self, blocker, pool_deferred):
        calls = []
        pending_reached = []
        def gate(target, **kwargs):
            calls.append((target, kwargs))
            # Explicit negative dispatch inputs. This is not a live Worker probe.
            return {'dispatch_eligible': False, 'blockers': [blocker],
                    'decision': 'DEFER_EXTERNAL_BLOCKER' if pool_deferred else 'BLOCK'}
        normalize = native_function('safe_task_ingestion.py', 'normalize_task', {
            'classify_task_risk': self.api.classify, 'active_hot_lane': lambda: {},
            'RESEARCH_WORKER_NODES': {'local-01'}, 'ACTIVE_WORKER_DEFAULT': 'local-01',
            'evaluate_worker_dispatch': gate, '_task_type_slug': str,
            'stale_bootstrap_bridge_allowed': lambda *args: False,
            'latest_status_by_id': lambda: {},
            'now': lambda: pending_reached.append(True),
        })
        task = self.api.build_task(self.program, {'research_semantic_sha256': 'fixture-semantic'}, self.root)
        task['target_node'] = 'local-01'
        with self.assertRaisesRegex(ValueError, 'worker_pool_dispatch_deferred' if pool_deferred else 'worker_dispatch_blocked'):
            normalize(task, 'observer_candidate_bridge_v2')
        self.assertEqual(pending_reached, [])
        self.assertEqual(calls[0][1]['required_version'], 'V1.1.23.108')
        self.assertIn(e.CAP, calls[0][1]['required_capabilities'])
        self.assertEqual(len(calls), 2)

    def test_native_registry_planning_repeats_without_admitting(self):
        candidate = e.encoded(e.candidate_registry(self.original, self.new_sha, self.old_sha))
        (self.root/e.REGISTRY).write_bytes(candidate)
        selection = {'status': 'READY', 'trial': self.program['trials'][0], 'research_semantic_sha256': 'fixture-semantic'}
        def build(program, chosen):
            return dict(self.api.build_task(program, chosen, self.root), params={'pair': 'BTC/USDT:USDT'})
        observer_candidate = native_function('research_program_controller.py', 'observer_candidate', {
            'datetime': datetime, 'timezone': timezone, 'REGISTRY': self.root/e.REGISTRY,
            'load': lambda path: json.loads(e.read(path)), 'resolve': lambda path: self.root/path,
            'file_sha': lambda path: e.sha(e.read(path)), 'validate_program': lambda p, now: p,
            'program_runtime': lambda p: (selection, {}), 'build_task': build,
            'SCHEMA': 'fixture-controller', 'STATE': self.root/'program_state.json',
            'os': os, 'json': json,
        })
        self.program['review_consumer'] = 'fixture-review-only'
        (self.root/e.NEW_PATH).write_bytes(e.encoded(self.program))
        updated = e.candidate_registry(self.original, e.sha(e.encoded(self.program)), self.old_sha)
        (self.root/e.REGISTRY).write_bytes(e.encoded(updated))
        before = e.canonical_rows(self.root)
        first = observer_candidate()
        second = observer_candidate()
        self.assertEqual(first, second)
        self.assertEqual(e.canonical_rows(self.root), before)
        self.assertEqual(e.read(self.root/e.REGISTRY), e.encoded(updated))
        # This proves the native planning boundary only, not pre-emit/claim success.

    def test_native_claim_version_does_not_distinguish_106_from_108(self):
        node = {'worker_version': 'V1.1.23.106'}
        parse = claim_function('parse_worker_version', {})
        check = claim_function('task_worker_version_state', {
            'latest_node_record': lambda nid: node, 'parse_worker_version': parse})
        task = {'require_worker_version': 'V1.1.23.108'}
        # Observed native gap: fourth version component is discarded. This is
        # not changed here and is not evidence that other claim gates allow 106.
        self.assertEqual(parse('1.1.23.106'), parse('1.1.23.108'))
        self.assertTrue(check(task, 'local-01')[0])
        node['worker_version'] = 'V1.1.23.108'
        self.assertTrue(check(task, 'local-01')[0])

    def test_native_claim_version_is_minimum_not_exact_identity(self):
        parse = claim_function('parse_worker_version', {})
        check = claim_function('task_worker_version_state', {
            'latest_node_record': lambda nid: {'worker_version': 'V1.1.23.109'},
            'parse_worker_version': parse})
        self.assertTrue(check({'require_worker_version': 'V1.1.23.108'}, 'local-01')[0])

    def test_native_claim_requires_native108_capability_fixture(self):
        node = {'capabilities': [], 'supported_task_types': ['freqtrade_min_backtest']}
        check = claim_function('task_capability_state', {'latest_node_record': lambda nid: node})
        task = {'task_type': 'freqtrade_min_backtest', 'required_capabilities': [e.CAP]}
        self.assertFalse(check(task, 'local-01')[0])
        node['capabilities'] = [e.CAP]
        self.assertTrue(check(task, 'local-01')[0])

    def test_native_claim_target_package_rejects_wrong_hash_fixture(self):
        node = {'worker_version': 'V1.1.23.108', 'package_hash': 'wrong-fixture-hash'}
        check = claim_function('worker_at_target_package', {
            'latest_node_record': lambda nid: node,
            'normalize_worker_version': lambda v: str(v).lstrip('Vv')})
        self.assertFalse(check('local-01', '1.1.23.108', 'expected-fixture-hash')[0])
        node['package_hash'] = 'expected-fixture-hash'
        self.assertTrue(check('local-01', '1.1.23.108', 'expected-fixture-hash')[0])

    def test_native_adapter_cannot_be_embedded(self):
        with self.assertRaisesRegex(ValueError, 'native_adapter_cli_only'):
            e.NativeAPI(self.root, {}, POLICY_SHA)

    def test_no_frozen_adapter_or_unittest_patch_in_helper(self):
        text = (HERE/'enable_v7.py').read_text()
        self.assertNotIn('unittest.mock', text)
        self.assertNotIn('activation_frozen_v1', text)
        self.assertNotIn('patch.object', text)
        ast.parse(text)


if __name__ == '__main__':
    unittest.main(verbosity=2)

