"""No Hub calls: isolated transaction failure injection and native-runner qualification."""
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timezone, timedelta
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

D = Path(__file__).resolve().parent


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


native = load(D/'native_transaction.py', '_transaction_tests')
prepare = load(D/'prepare_bundle.py', '_bundle_tests')


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=D, prefix='fixture-')
        self.base = Path(self.temp.name)
        self.bundle = self.base/'bundle'
        with patch.object(prepare, 'OUT', self.bundle), redirect_stdout(io.StringIO()):
            prepare.main()
        self.plan = json.loads((self.bundle/'deployment-plan.json').read_bytes())
        self.root = self.base/'root'
        (self.root/'14_ledgers').mkdir(parents=True)
        for row in self.plan['changes']:
            p = self.root/row['path']; p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((self.bundle/'terminal-release-integrity/revision2/preimage'/row['path']).read_bytes())
        self.stack = ExitStack()
        self.stack.enter_context(patch.object(native, 'ROOT', self.root))
        self.stack.enter_context(patch.object(native, 'target_identity', return_value={'fixture': True}))
        self.qual = self.stack.enter_context(patch.object(native, 'qualification', return_value={'tests': 36, 'failures': 0}))
        self.before = {u: {'MainPID': '101'} for u in native.UNITS}
        self.after = {u: {'MainPID': '202'} for u in native.UNITS}
        self.stack.enter_context(patch.object(native, 'active_units', return_value=self.before))
        self.stack.enter_context(patch.object(native, 'health', return_value={'fixture_both_listeners': True}))
        self.idle = self.stack.enter_context(patch.object(native, 'worker_idle', return_value={'fixture_idle': True}))
        self.svc = self.stack.enter_context(patch.object(native, 'service', return_value={}))
        self.wait = self.stack.enter_context(patch.object(native, 'wait_healthy', return_value={'units': self.after}))
        self.behavior = self.stack.enter_context(patch.object(native, 'key_behavior', return_value={'tests': 4, 'failures': 0}))

    def tearDown(self):
        self.stack.close()
        self.temp.cleanup()

    def run_action(self, action='apply'):
        return native.transact(self.bundle, self.plan, action)

    def assert_role(self, role):
        native.assert_sources(self.root, self.plan, role)

    def test_qualify_never_changes_sources_or_services(self):
        out = self.run_action('qualify')
        self.assertEqual(out['status'], 'QUALIFIED_NOT_DEPLOYED')
        self.svc.assert_not_called(); self.assert_role('preimage')

    def test_busy_worker_blocks_before_stop_or_cas(self):
        self.idle.side_effect = ValueError('WORKER_NOT_FRESH_AUTHENTICATED_IDLE')
        out = self.run_action()
        self.assertEqual(out['status'], 'BLOCKED_NO_TRANSITION')
        self.svc.assert_not_called(); self.assert_role('preimage')

    def test_failed_native_tests_never_stops_api(self):
        self.qual.side_effect = ValueError('fixture_failed_test')
        self.assertEqual(self.run_action()['status'], 'BLOCKED_NO_TRANSITION')
        self.svc.assert_not_called(); self.assert_role('preimage')

    def test_foreign_preimage_not_overwritten(self):
        (self.root/native.API).write_bytes(b'foreign fixture')
        out = self.run_action()
        self.assertEqual(out['status'], 'BLOCKED_NO_TRANSITION')
        self.svc.assert_not_called()
        self.assertEqual((self.root/native.API).read_bytes(), b'foreign fixture')

    def test_success_and_replay_do_not_restart_twice(self):
        out = self.run_action()
        self.assertEqual(out['status'], 'DEPLOYED_HEALTH_AND_KEY_BEHAVIOR_VERIFIED')
        self.assert_role('candidate')
        self.assertEqual([c.args[0] for c in self.svc.call_args_list], ['stop', 'start'])
        self.svc.reset_mock(); self.qual.reset_mock()
        self.assertEqual(self.run_action()['status'], 'ALREADY_COMMITTED_NO_RESTART')
        self.svc.assert_not_called(); self.qual.assert_not_called()

    def test_candidate_health_failure_restores_exact_bytes_and_tests_behavior(self):
        self.wait.side_effect = [ValueError('fixture health'), {'units': self.before}]
        out = self.run_action()
        self.assertEqual(out['status'], 'TRANSITION_FAILED_RESTORED_PREIMAGE_HEALTH_AND_KEY_BEHAVIOR')
        self.assert_role('preimage')
        self.assertEqual([c.args[-1] for c in self.behavior.call_args_list], ['original', 'restored'])
        self.assertFalse(out['full_live_rollback_exercised'])

    def test_behavior_failure_restores_and_preserves_diagnostic_outcome(self):
        self.behavior.side_effect = [{'tests': 4}, ValueError('fixture behavior'), {'tests': 4}]
        out = self.run_action()
        self.assertEqual(out['rollback']['status'], 'RESTORED_PREIMAGE_HEALTH_AND_KEY_BEHAVIOR')
        self.assert_role('preimage')
        self.assertTrue((Path(out['attempt_path'])/'outcome.json').is_file())

    def test_completed_rollback_replay_does_not_restart(self):
        self.wait.side_effect = [ValueError('fixture health'), {'units': self.before}]
        self.run_action()
        self.svc.reset_mock()
        out = self.run_action('rollback')
        self.assertEqual(out['status'], 'ALREADY_RESTORED_NO_RESTART')
        self.svc.assert_not_called()

    def test_unchanged_pid_fails_and_restores(self):
        self.wait.return_value = {'units': self.before}
        out = self.run_action()
        self.assertEqual(out['transition_error_class'], 'ValueError')
        self.assert_role('preimage')

    def test_foreign_change_on_failed_transition_is_not_rolled_back(self):
        def conflict(*args):
            (self.root/native.API).write_bytes(b'foreign post-CAS fixture')
            raise ValueError('fixture health')
        self.wait.side_effect = conflict
        out = self.run_action()
        self.assertEqual(out['rollback']['status'], 'ROLLBACK_INCOMPLETE')
        self.assertEqual((self.root/native.API).read_bytes(), b'foreign post-CAS fixture')

    def test_partial_stop_failure_uses_recovery_not_commit(self):
        self.svc.side_effect = [RuntimeError('fixture partial stop'), {}, {}]
        out = self.run_action()
        self.assertEqual(out['rollback']['status'], 'RESTORED_PREIMAGE_HEALTH_AND_KEY_BEHAVIOR')
        self.assert_role('preimage')

    def test_post_commit_explicit_rollback_is_idle_gated(self):
        self.run_action()
        with patch.object(native, 'units', return_value={u: {'ActiveState': 'active'} for u in native.UNITS}):
            self.idle.side_effect = ValueError('WORKER_BUSY')
            out = self.run_action('rollback')
        self.assertEqual(out['status'], 'BLOCKED_NO_TRANSITION')
        self.assert_role('candidate')

    def test_exact_18_and_inherited_dependencies_qualify_in_copy(self):
        original = load(D/'native_transaction.py', '_native_real_qualification')
        helper = original.load_helper(self.bundle, self.plan)
        attempt = self.base/'qualify'; attempt.mkdir()
        out = original.qualification(self.bundle, self.plan, attempt, helper)
        self.assertEqual(out['tests'], 36)
        original.verify_bundle(self.bundle, self.plan)

    def test_actual_key_behavior_original_and_candidate(self):
        for role in ('preimage', 'candidate'):
            for row in self.plan['changes']:
                (self.root/row['path']).write_bytes((self.bundle/'terminal-release-integrity/revision2'/role/row['path']).read_bytes())
            output = self.base/(role+'-behavior.json')
            p = subprocess.run([sys.executable, '-B', str(D/'native_behavior.py'), '--bundle', str(self.bundle),
                                '--root', str(self.root), '--output', str(output)], capture_output=True, timeout=40)
            self.assertEqual(p.returncode, 0, p.stderr.decode()+p.stdout.decode())
            result = json.loads(output.read_bytes())
            self.assertEqual((result['tests'], result['failures'], result['errors']), (4, 0, 0))
            self.assertEqual(result['role'], role)


class IdleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=D, prefix='idle-fixture-')
        self.root = Path(self.temp.name)
        (self.root/'14_ledgers').mkdir()
        self.path = self.root/'14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.execute('CREATE TABLE outbox(commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT)')
        self.node = {'timestamp': datetime.now(timezone.utc).isoformat(), 'current_task': '', 'current_claim_id': '',
                     'canonical_authoritative': True, 'canonical_runtime_freshness_proven': True,
                     'latest_observation_authoritative': True, 'identity_conflict': False}
        self.write_node()

    def tearDown(self):
        self.temp.cleanup()

    def write_node(self):
        (self.root/'14_ledgers/latest_node_state.json').write_text(json.dumps({'workers': {'local-01': self.node}}))

    def test_idle_requires_fresh_authoritative_empty_task_and_claim(self):
        self.assertEqual(native.worker_idle(self.root)['canonical_inflight'], [])
        for key, value in [('current_task', 'fixture-active'), ('current_claim_id', 'fixture-claim'),
                           ('identity_conflict', True), ('latest_observation_authoritative', False),
                           ('timestamp', (datetime.now(timezone.utc)-timedelta(seconds=100)).isoformat())]:
            original = self.node[key]; self.node[key] = value; self.write_node()
            with self.assertRaises(ValueError): native.worker_idle(self.root)
            self.node[key] = original; self.write_node()

    def test_latest_canonical_state_not_old_claim_or_only_heartbeat(self):
        def add(seq, status):
            with sqlite3.connect(self.path) as c:
                c.execute('INSERT INTO outbox VALUES(?,?,?,?)', (seq, 0, str(self.root/'14_ledgers/tasks.jsonl'),
                    json.dumps({'task_id': 'fixture', 'target_node': 'local-01', 'status': status})))
        add(1, 'running')
        with self.assertRaisesRegex(ValueError, 'CANONICAL_WORKER_INFLIGHT'): native.worker_idle(self.root)
        add(2, 'completed')
        self.assertEqual(native.worker_idle(self.root)['canonical_inflight'], [])


if __name__ == '__main__':
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (TransactionTests, IdleTests))
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    record = {'tests': result.testsRun, 'errors': len(result.errors), 'failures': len(result.failures),
              'output': log.getvalue(), 'remote_calls': False, 'service_actions': 'MOCKED',
              'native_36_run_in_local_copy': True, 'full_live_rollback_exercised': False}
    (D/'local-runner-tests.json').write_text(json.dumps(record, indent=2)+'\n')
    print(json.dumps({k: v for k, v in record.items() if k != 'output'}, indent=2))
    if not result.wasSuccessful(): print(log.getvalue())
    raise SystemExit(not result.wasSuccessful())
