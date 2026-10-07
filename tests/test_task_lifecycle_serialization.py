"""Extract actual methods by AST, never import/start the API or any Hub service.

Threads, Events and real flock on a temporary file reproduce ordered races.
Canonical commits, auth/attestation and external effects are isolated doubles.
The negative control removes only the three lifecycle locks from CURRENT source;
it models the historical race, not a byte-for-byte copy of the production API.
Run this file directly or select this module only; never import the API.
"""
import ast
import copy
from datetime import datetime, timedelta, timezone
try:
    import fcntl
except ImportError:
    fcntl = None
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
import uuid

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/api/main.py'
FUNCTIONS = ('renew_worker_task_lease', 'task_result', 'recover_stale_current_task_if_needed')
FIXTURE = json.loads((Path(__file__).resolve().parent / 'fixtures/task_lifecycle_serialization.json').read_text(encoding='utf-8'))


def without_lifecycle_locks(source, names=FUNCTIONS):
    """Test-only mutation: preserve all decisions and remove specified lock scopes."""
    tree = ast.parse(source)
    changed = set()
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name not in names:
            continue
        for index, statement in enumerate(node.body):
            if not isinstance(statement, ast.With) or len(statement.items) != 1:
                continue
            context = statement.items[0].context_expr
            if not (isinstance(context, ast.Call) and isinstance(context.func, ast.Attribute)
                    and isinstance(context.func.value, ast.Name)
                    and context.func.value.id == 'TASK_CLAIM_LOCK' and context.func.attr == 'open'):
                continue
            first = statement.body[0]
            if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Call)
                    and isinstance(first.value.func, ast.Attribute)
                    and isinstance(first.value.func.value, ast.Name)
                    and first.value.func.value.id == 'fcntl' and first.value.func.attr == 'flock'):
                raise AssertionError('unexpected lock acquisition: ' + node.name)
            node.body[index:index + 1] = statement.body[1:]
            changed.add(node.name)
            break
    if changed != set(names):
        raise AssertionError('expected lifecycle lock missing: ' + repr(set(names) - changed))
    return ast.unparse(ast.fix_missing_locations(tree))


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail


def extract(source):
    names = set(FUNCTIONS) | {'result_fence_state', 'task_completion_truth'}
    nodes = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node = copy.deepcopy(node)
            node.decorator_list = []
            node.returns = None
            for arg in node.args.args + node.args.kwonlyargs:
                arg.annotation = None
            if node.name == 'task_result':
                node.args.defaults = [ast.Constant(value=None)]
            nodes.append(node)
    if {n.name for n in nodes} != names:
        raise AssertionError('method extraction incomplete')
    return compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), '<isolated-actual-methods>', 'exec')


class Harness:
    def __init__(self, source, directory, pause_role=None):
        self.mutex = threading.Lock()
        self.snapshot_taken = threading.Event()
        self.release_snapshot = threading.Event()
        self.pause_role = pause_role
        self.pause_used = False
        self.lock_attempts = {name: threading.Event() for name in ('lease', 'result', 'recovery')}
        self.errors, self.results, self.history, self.calls = [], [], [], []
        self.task = dict(**FIXTURE['task'],
                         lease_token_sha256=hashlib.sha256(b'fixture-token').hexdigest(), lease_fencing_required=True,
                         running_at=datetime.now(timezone.utc).isoformat(), params={})
        self.initial = copy.deepcopy(self.task)
        self.worker_state = {'current_task': self.task['task_id'], 'heartbeat_ok': True}
        self.body = SimpleNamespace(node_id='local-01', task_id=self.task['task_id'], current_task=self.task['task_id'],
                                    claim_id='same-claim', current_claim_id='same-claim', worker_generation='same-generation',
                                    runtime_instance_id='same-generation', lease_token='fixture-token',
                                    status='success', summary='governance completed', details={'runtime_pass': True})
        def flock(fd, operation):
            event = self.lock_attempts.get(threading.current_thread().name)
            if event is not None and operation == fcntl.LOCK_EX:
                event.set()
            return fcntl.flock(fd, operation)
        self.ns = {
            'datetime': datetime, 'timedelta': timedelta, 'timezone': timezone, 'uuid': uuid,
            'hashlib': hashlib, 'HTTPException': HTTPException,
            'fcntl': SimpleNamespace(flock=flock, LOCK_EX=fcntl.LOCK_EX),
            'TASK_CLAIM_LOCK': Path(directory) / 'task_claim.lock', 'PROJECT_ROOT': Path(directory),
            'TASKS_LEDGER': 'tasks', 'RESULTS_LEDGER': 'results', 'WORKER_STATE_LEDGER': 'worker_state',
            'FAILURE_PATTERNS_LEDGER': 'failures', 'INSTALL_TASK_TYPES': {'install_freqtrade_native_windows'},
            'STALE_CURRENT_TASK_SECONDS': 600, 'STATE_STALE_TASK_STATUSES': {'completed', 'failed'},
            'now_iso': lambda: datetime.now(timezone.utc).isoformat(),
            'parse_iso': lambda text: datetime.fromisoformat(text) if text else None,
            'latest_task_states': self.latest, 'task_lease_seconds': lambda task: 900,
            'worker_state_info': lambda node: copy.deepcopy(self.worker_state),
            'append_jsonl': self.append, 'v8_submit_command': self.submit,
            'v8_project_pending': lambda **kw: self.calls.append('project_pending'),
            'require_node_auth': lambda auth, node: auth,
            'require_secure_bootstrap_transport': lambda *args: None,
            'result_details_hash': lambda value: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest(),
            'result_envelope_hash': lambda body: 'envelope-hash', 'latest_node_record': lambda node: {},
            'build_producer_attestation': lambda **kw: {'attestation_status': 'VERIFIED', 'attestation_hash': 'original-attestation'},
            'find_existing_result': self.existing, 'remember_result_record': lambda record: None,
            'task_has_evidence': lambda task: False, 'latest_evidence_by_task': lambda: {},
            'task_latest_result': lambda *args: copy.deepcopy(self.results[-1]) if self.results else {},
            'latest_result_time': lambda *args: datetime.fromisoformat(self.results[-1]['timestamp']) if self.results else None,
            'latest_evidence_time': lambda *args: None,
            'write_recovery_evidence': lambda *args, **kw: {'stored_as': 'fixture-only-evidence'},
            'record_api_error': lambda *args: self.errors.append('recorded_api_error'),
        }
        exec(extract(source), self.ns)

    def latest(self):
        with self.mutex:
            snapshot = {self.task['task_id']: copy.deepcopy(self.task)}
            pause = threading.current_thread().name == self.pause_role and not self.pause_used
            if pause:
                self.pause_used = True
        if pause:
            self.snapshot_taken.set()
            if not self.release_snapshot.wait(5):
                raise AssertionError('test snapshot barrier timed out')
        return snapshot

    def append(self, ledger, row):
        with self.mutex:
            self.history.append((ledger, copy.deepcopy(row)))
            if ledger == 'tasks':
                self.task = copy.deepcopy(row)
            elif ledger == 'worker_state' and row.get('release_id'):
                self.worker_state = {'raw_current_task': self.body.task_id, 'current_task': '',
                                     'current_task_release_id': row['release_id']}

    def submit(self, command_id, command_type, projections, **kwargs):
        with self.mutex:
            for ledger, row in projections:
                self.history.append((ledger, copy.deepcopy(row)))
                if ledger == 'tasks':
                    self.task = copy.deepcopy(row)
                elif ledger == 'results':
                    self.results.append(copy.deepcopy(row))

    def existing(self, node_id, task_id, status, summary, details_hash):
        with self.mutex:
            return next((copy.deepcopy(r) for r in self.results if r['node_id'] == node_id
                         and r['task_id'] == task_id and r['status'] == status and r['details_hash'] == details_hash), None)

    def invoke(self, role):
        if role == 'lease':
            return self.ns['renew_worker_task_lease'](self.body)
        if role == 'result':
            return self.ns['task_result'](self.body, None, {})
        return self.ns['recover_stale_current_task_if_needed'](
            'local-01', {'current_task': self.body.task_id, 'heartbeat_ok': True})


def child_renewal(source, directory, entered, release, mode):
    """A separate process holds the lock INSIDE the extracted renewal method."""
    harness = Harness(source, directory)
    def snapshot():
        entered.set()
        if not release.wait(8):
            raise AssertionError('child barrier timeout')
        if mode == 'death':
            os._exit(17)
        raise OSError('isolated read exception')
    harness.ns['latest_task_states'] = snapshot
    try:
        harness.invoke('lease')
    except OSError:
        pass


@unittest.skipUnless(fcntl is not None, 'Hub lifecycle locking requires POSIX flock')
class RaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = SOURCE.read_text(encoding='utf-8')
        cls.source = without_lifecycle_locks(cls.candidate)

    def harness(self, source=None, pause_role=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Harness(source or self.candidate, directory.name, pause_role)

    def start(self, harness, role):
        done, result, failures = threading.Event(), [], []
        def target():
            try:
                result.append(harness.invoke(role))
            except BaseException as exc:
                failures.append(exc)
            finally:
                done.set()
        thread = threading.Thread(target=target, name=role, daemon=True)
        thread.start()
        return thread, done, result, failures

    def join(self, record):
        thread, done, result, failures = record
        self.assertTrue(done.wait(5), 'deadlock or test barrier failure')
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(failures, [])
        return result[0]

    def accepted(self, harness):
        self.assertEqual(harness.task['status'], 'completed')
        self.assertEqual(harness.task['result_status'], 'success')
        self.assertEqual(harness.task['result_fence_status'], 'lease_fence_match')
        self.assertEqual(harness.task['producer_attestation_status'], 'VERIFIED')
        self.assertEqual(harness.task['result_id'], harness.results[0]['result_id'])
        self.assertEqual(harness.task['claim_id'], 'same-claim')
        self.assertEqual(harness.task['worker_generation'], 'same-generation')
        terminal = next(row for ledger, row in harness.history
                        if ledger == 'tasks' and row.get('result_id'))
        for field in FIXTURE['lost_terminal_fields']:
            self.assertIn(field, terminal, field)
            self.assertEqual(harness.task[field], terminal[field], field)

    def ordered_race(self, source, paused, blocked):
        harness = self.harness(source, paused)
        first = self.start(harness, paused)
        self.assertTrue(harness.snapshot_taken.wait(5))
        second = self.start(harness, 'result')
        try:
            if blocked:
                self.assertTrue(harness.lock_attempts['result'].wait(5))
                self.assertFalse(second[1].is_set())
                self.assertEqual(harness.results, [])
            else:
                self.join(second)
        finally:
            harness.release_snapshot.set()
        self.join(first)
        if blocked:
            self.join(second)
        return harness

    def test_unlocked_control_reproduces_5984_then_5985_then_5987_loss(self):
        harness = self.ordered_race(self.source, 'lease', False)
        self.assertEqual(harness.task['status'], 'running')
        for field in FIXTURE['lost_terminal_fields']:
            self.assertNotIn(field, harness.task, field)
        harness.invoke('recovery')
        self.assertEqual(harness.task['status'], 'completed')
        for field in FIXTURE['lost_terminal_fields']:
            self.assertNotIn(field, harness.task, field)
        self.assertEqual(len(harness.results), 1)

    def test_renewal_lock_alone_still_loses_accepted_result(self):
        source = without_lifecycle_locks(self.candidate, names=('task_result', 'recover_stale_current_task_if_needed'))
        harness = self.ordered_race(source, 'lease', False)
        self.assertEqual(harness.task['status'], 'running')
        self.assertNotIn('result_id', harness.task)

    def test_shared_lock_lease_first_then_result_preserves_custody(self):
        harness = self.ordered_race(self.candidate, 'lease', True)
        self.accepted(harness)
        harness.invoke('recovery')
        self.accepted(harness)

    def test_unlocked_recovery_can_overwrite_concurrent_terminal(self):
        harness = self.ordered_race(self.source, 'recovery', False)
        self.assertEqual(harness.task['status'], 'completed')
        self.assertNotIn('result_id', harness.task)

    def test_shared_lock_recovery_read_is_fresh_and_preserves_terminal(self):
        harness = self.ordered_race(self.candidate, 'recovery', True)
        self.accepted(harness)
        harness.invoke('recovery')
        self.accepted(harness)

    def test_result_first_blocks_late_lease_and_terminal_is_absorbing(self):
        harness = self.harness(pause_role='result')
        result = self.start(harness, 'result')
        self.assertTrue(harness.snapshot_taken.wait(5))
        lease = self.start(harness, 'lease')
        try:
            self.assertTrue(harness.lock_attempts['lease'].wait(5))
            self.assertFalse(lease[1].is_set())
        finally:
            harness.release_snapshot.set()
        self.join(result)
        self.assertEqual(self.join(lease), {'renewed': False, 'reason': 'task_not_running'})
        self.accepted(harness)

    def test_duplicate_result_is_still_idempotent(self):
        harness = self.harness()
        first, second = self.start(harness, 'result'), self.start(harness, 'result')
        results = [self.join(first), self.join(second)]
        self.assertEqual(sorted(r['idempotent'] for r in results), [False, True])
        self.assertEqual(len(harness.results), 1)
        self.accepted(harness)

    def test_bad_fence_stays_409_and_unlocks_on_exception(self):
        harness = self.harness()
        harness.body.lease_token = 'wrong'
        with self.assertRaises(HTTPException) as caught:
            harness.invoke('result')
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(harness.results, [])
        harness.body.lease_token = 'fixture-token'
        self.join(self.start(harness, 'result'))
        self.accepted(harness)

    def test_unaccepted_installer_result_is_not_force_accepted(self):
        harness = self.harness()
        harness.task.update(task_type='install_freqtrade_native_windows', status='stale_current_task')
        with self.assertRaises(HTTPException) as caught:
            harness.invoke('result')
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(harness.results, [])

    def test_failed_result_remains_failed_with_original_fence(self):
        harness = self.harness()
        harness.body.status = 'failed'
        harness.invoke('result')
        harness.invoke('recovery')
        self.assertEqual(harness.task['status'], 'failed')
        self.assertEqual(harness.task['result_fence_status'], 'lease_fence_match')
        self.assertFalse(harness.invoke('lease')['renewed'])

    def test_attestation_failure_unlocks_without_accepting(self):
        harness = self.harness()
        def fail(**kwargs):
            raise ValueError('fixture attestation failure')
        harness.ns['build_producer_attestation'] = fail
        with self.assertRaises(HTTPException) as caught:
            harness.invoke('result')
        self.assertEqual(caught.exception.status_code, 500)
        self.assertTrue(self.join(self.start(harness, 'lease'))['renewed'])
        self.assertEqual(harness.results, [])

    def test_no_nested_claim_flock_in_local_call_graph(self):
        nodes = {n.name: n for n in ast.parse(self.candidate).body if isinstance(n, ast.FunctionDef)}
        lock_holders = set(FUNCTIONS) | {'claim_task_atomically', 'replay_active_claim_reply'}
        def reachable(name, visited):
            if name in visited or name not in nodes:
                return set()
            visited.add(name)
            direct = {n.func.id for n in ast.walk(nodes[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            found = set(direct)
            for child in direct:
                found |= reachable(child, visited)
            return found
        for name in FUNCTIONS:
            self.assertFalse(reachable(name, set()) & lock_holders, name)

    def test_negative_control_changes_only_three_bodies_and_preserves_fence(self):
        original = ast.parse(self.source)
        candidate = ast.parse(self.candidate)
        for tree in (original, candidate):
            tree.body = [n for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name not in FUNCTIONS]
        self.assertEqual(ast.dump(original), ast.dump(candidate))

    def process_contention(self, mode):
        harness = self.harness()
        context = multiprocessing.get_context('spawn')
        entered, release = context.Event(), context.Event()
        child = context.Process(target=child_renewal, args=(self.candidate,
                                str(harness.ns['PROJECT_ROOT']), entered, release, mode))
        child.start()
        try:
            self.assertTrue(entered.wait(8), 'child did not enter actual locked method')
            result = self.start(harness, 'result')
            self.assertTrue(harness.lock_attempts['result'].wait(5))
            self.assertFalse(result[1].is_set(), 'other process failed to exclude API result writer')
            self.assertEqual(harness.results, [])
            release.set()
            self.join(result)
            child.join(8)
            self.assertFalse(child.is_alive())
            self.assertEqual(child.exitcode, 17 if mode == 'death' else 0)
            self.accepted(harness)
        finally:
            release.set()
            child.join(2)
            if child.is_alive():
                child.terminate()
                child.join(2)

    def test_real_process_flock_contention_and_exception_release(self):
        self.process_contention('exception')

    def test_real_process_death_releases_flock(self):
        self.process_contention('death')

    def test_recovery_refreshes_worker_release_and_task_inside_lock(self):
        for changed in ({'current_task': 'different-task'},
                        {'current_task': 'governance-fixture', 'current_task_release_id': 'already-released'}):
            harness = self.harness()
            harness.invoke('result')
            harness.worker_state = changed
            count = len(harness.history)
            self.assertIsNone(harness.invoke('recovery'))
            self.assertEqual(len(harness.history), count)
            self.accepted(harness)

    def test_recovery_rechecks_canonical_release_and_is_idempotent(self):
        harness = self.harness()
        harness.invoke('result')
        harness.invoke('recovery')
        harness.worker_state = {'current_task': harness.body.task_id, 'heartbeat_ok': True}
        count = len(harness.history)
        self.assertIsNone(harness.invoke('recovery'))
        self.assertEqual(len(harness.history), count)
        self.accepted(harness)


if __name__ == '__main__':
    unittest.main()
