"""Portable pending-activation regressions against the current checkout.

Run only this file: python3 -B tests/test_api_pending_activation.py
AST-extracted API functions and the real v8 kernel use temporary ledgers only;
the API/server is never imported, and auth/external effects are offline doubles.
POSIX flock and fork are required; other platforms explicitly skip this suite.

Migrated from pending-activation-r1/test_pending_activation_r2.py (27 tests).
Three historical-only tests remain in that original external evidence:
- test_baseline_reproduces_pending_activation_duplicate
- test_only_upgrade_generation_functions_changed_from_417
- test_736_counterexample_remains_reproducible_without_rewriting_old_evidence
The private-caller test retains current call-graph/lock assertions, without its
historical task_result AST comparison. No frozen source hash gates future fixes.
Fixture versions139/140 are synthetic identities, not deployment assertions.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
try:
    import fcntl
except ImportError:
    fcntl = None
import hashlib
import json
import multiprocessing
from pathlib import Path
import tempfile
import threading
import time
import types
import unittest
import uuid

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / 'runtime/api/main.py'
KERNEL = REPO / 'runtime/hub/v8_canonical_kernel.py'
POSIX_LOCKS = fcntl is not None and 'fork' in multiprocessing.get_all_start_methods()
NAMES = {
    'ensure_worker_upgrade_task', '_ensure_worker_upgrade_task_locked',
    'normalize_worker_version', 'self_update_task_target', 'supersede_self_update_task',
    'next_task_id', 'worker_update_retry_delay', 'latest_task_states',
    'node_heartbeat', 'worker_at_target_package',
}


def extract(path, ns):
    nodes = [n for n in ast.parse(path.read_bytes()).body
             if isinstance(n, ast.FunctionDef) and n.name in NAMES]
    if {node.name for node in nodes} != NAMES:
        raise AssertionError('API function extraction incomplete')
    for node in nodes:
        node.decorator_list = []
        node.returns = None
        if node.name == 'node_heartbeat':
            node.args.defaults = []  # Strip FastAPI Depends, retain helper defaults.
        for arg in node.args.args:
            arg.annotation = None
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), ns)


class Body(types.SimpleNamespace):
    def __getattr__(self, key):
        return None


class Fixture:
    def __init__(self, root, source=SOURCE):
        self.source = source
        self.root = root
        ledger = root / '14_ledgers'
        ledger.mkdir()
        self.tasks = ledger / 'tasks.jsonl'
        self.events = ledger / 'task_generation.jsonl'
        self.claim = ledger / 'task_claim.lock'
        self.claim.touch()
        kernel_tree = ast.parse(KERNEL.read_bytes())
        defaults = [node for node in kernel_tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == 'DEFAULT_ROOT'
                            for target in node.targets)]
        if len(defaults) != 1:
            raise AssertionError('kernel default root assignment changed')
        # Even implicit kernel defaults must stay inside this test's temp root.
        defaults[0].value = ast.Call(func=ast.Name(id='Path', ctx=ast.Load()),
                                     args=[ast.Constant(str(root))], keywords=[])
        self.kernel = {'__name__':'isolated_kernel'}
        exec(compile(ast.fix_missing_locations(kernel_tree), str(KERNEL), 'exec'), self.kernel)
        self.kernel['initialize'](root)
        self.manifest = {'worker_version':'V1.1.23.139', 'package_hash':'package139',
                         'source_hash':'source139'}
        self.identity = 'manifest139'
        self.node = {'worker_version':'V1.1.23.138','package_hash':'package138'}
        self.intervention = {}
        self.authoritative = True
        self.body = Body(node_id='local-01', worker_version='V1.1.23.138',
                         package_hash='package138', current_task='', current_claim_id='',
                         worker_generation='test-generation')
        self.ns = dict(
            fcntl=fcntl, datetime=datetime, timezone=timezone, timedelta=timedelta,
            time=time, uuid=uuid, TASK_CLAIM_LOCK=self.claim, TASKS_LEDGER=self.tasks,
            PROJECT_ROOT=root,
            v8_project_pending=lambda **kw:self.kernel['project_pending'](root=root),
            HEARTBEATS_LEDGER=ledger/'heartbeats.jsonl', WORKER_PUBLIC_BASE_URL='https://offline.invalid',
            now_iso=lambda:datetime.now(timezone.utc).isoformat(),
            ensure_failure_pattern_worker_self_update_cascade=lambda:None,
            current_worker_manifest=lambda:dict(self.manifest),
            current_worker_manifest_identity_hash=lambda:self.identity,
            current_worker_version=lambda:self.manifest['worker_version'],
            latest_node_record=lambda node_id:dict(self.node),
            persisted_worker_upgrade_intervention=lambda *a:self.intervention,
            worker_admin_recovery_proved=lambda *a:(True,'test-proof'),
            record_worker_upgrade_intervention=lambda *a:None,
            resolve_worker_upgrade_intervention=lambda *a:True,
            self_update_admin_intervention=lambda *a:{},
            worker_supports_self_update=lambda node_id:True,
            task_ledger_records=lambda:self.rows(self.tasks),
            append_task_generation=lambda row:self.append(self.events,row),
            record_worker_update_retry_delay=lambda *a:None,
            append_jsonl=self.append,
            require_node_auth=lambda auth,node:auth,
            require_secure_bootstrap_transport=lambda *a:None,
            heartbeat_identity_authority=lambda record:(self.authoritative,'isolated'),
            update_latest_node_state=lambda *a,**kw:None,
            record_registration_rejection=lambda *a:None,
            observed_worker_http_health=lambda data:{},
            renew_worker_task_lease=lambda body:{'renewed':False},
            complete_pending_worker_activation=lambda record:[],
            worker_state_info=lambda node:{'can_claim_task':True},
            recover_stale_current_task_if_needed=lambda *a:False,
            archive_orphan_worker_state_reset_tasks=lambda *a:None,
            worker_auth_response=lambda *a:{},
        )
        extract(source, self.ns)

    def append(self, path, row):
        if path == self.tasks:
            self.kernel['submit_single_projection'](path, row, root=self.root)
        else:
            with path.open('a') as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                f.write(json.dumps(row)+'\n')

    @staticmethod
    def rows(path):
        return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []

    def task(self, status='pending_activation', **kwargs):
        return dict(task_id='original-update', target_node='local-01',
                    task_type='worker_self_update', status=status,
                    params={'target_worker_version':'V1.1.23.139','package_hash':'package139',
                            'source_hash':'source139','manifest_identity_hash':'manifest139'},
                    completed_at='2026-10-01T00:00:00+00:00', **kwargs)

    def heartbeat(self):
        return self.ns['node_heartbeat'](self.body, None, {'scope':'node','credential_id':'fixture'})

    def ensure(self):
        return self.ns['ensure_worker_upgrade_task']('local-01','isolated heartbeat')

    def created(self):
        return [row for row in self.rows(self.tasks) if row.get('event')=='task_created']


def child_heartbeat(fixture, barrier, output, claim_locked=False):
    try:
        barrier.wait(timeout=10)
        if claim_locked:
            with fixture.claim.open('a+b') as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                answer = fixture.ns['_ensure_worker_upgrade_task_locked']('local-01','held claim fixture')
        else:
            answer = fixture.heartbeat()['worker_update_task_id']
        output.put(('ok',answer))
    except BaseException as exc:
        output.put(('error',type(exc).__name__))


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail


def attach_result(f):
    nodes = [n for n in ast.parse(f.source.read_bytes()).body
             if isinstance(n,ast.FunctionDef) and n.name in {'task_result','result_fence_state'}]
    if {node.name for node in nodes} != {'task_result', 'result_fence_state'}:
        raise AssertionError('result function extraction incomplete')
    for node in nodes:
        node.decorator_list = []
        node.returns = None
        if node.name == 'task_result':
            node.args.defaults = [ast.Constant(None)]
        for arg in node.args.args: arg.annotation = None
    f.ns.update(hashlib=hashlib, HTTPException=HTTPException,
                RESULTS_LEDGER=f.root/'14_ledgers/results.jsonl',
                FAILURE_PATTERNS_LEDGER=f.root/'14_ledgers/failures.jsonl',
                v8_submit_command=f.kernel['submit_command'],
                result_details_hash=lambda d:hashlib.sha256(json.dumps(d,sort_keys=True).encode()).hexdigest(),
                result_envelope_hash=lambda b:'fixture-envelope',
                find_existing_result=lambda *a:None, task_has_evidence=lambda *a:False,
                build_producer_attestation=lambda **kw:{'attestation_status':'VERIFIED','attestation_hash':'fixture'},
                self_update_admin_failure=lambda details:'',remember_result_record=lambda row:None,
                record_api_error=lambda *a:None)
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),
                 str(f.source),'exec'),f.ns)


@unittest.skipUnless(POSIX_LOCKS, 'requires POSIX flock and fork; no lock emulation')
class PendingActivationTests(unittest.TestCase):

    def fixture(self, source=SOURCE):
        temp = tempfile.TemporaryDirectory(prefix='qf-pending-activation-')
        self.addCleanup(temp.cleanup)
        return Fixture(Path(temp.name), source)

    def test_same_identity_and_task_aliases_preserve_receipt(self):
        for alias in ('worker_self_update','self-update','worker_update','upgrade_worker'):
            with self.subTest(alias=alias):
                f = self.fixture()
                row = f.task(); row['task_type'] = alias
                f.append(f.tasks,row)
                before = f.tasks.read_bytes()
                self.assertEqual([f.ensure() for _ in range(3)], ['original-update']*3)
                self.assertEqual(f.tasks.read_bytes(), before)
                self.assertEqual(f.created(), [])

    def test_different_identity_preserves_pending_and_defers_new_update(self):
        for field in ('target_worker_version','package_hash','source_hash','manifest_identity_hash'):
            with self.subTest(field=field):
                f = self.fixture()
                row = f.task(); row['params'][field] = 'other'
                f.append(f.tasks,row)
                before = f.tasks.read_bytes()
                self.assertEqual(f.ensure(), '')
                self.assertEqual(f.tasks.read_bytes(), before)
                self.assertEqual(f.rows(f.events)[-1]['skip_reason'],'pending_activation_different_identity')

    def test_missing_identity_not_false_exact_dedupe(self):
        f = self.fixture()
        row = f.task(); row['params'].pop('manifest_identity_hash')
        f.append(f.tasks,row)
        self.assertEqual(f.ensure(),'')
        self.assertEqual(f.created(),[])

    def test_other_node_and_other_task_type_do_not_block(self):
        for field,value in (('target_node','other-node'),('task_type','research_task')):
            f = self.fixture(); row = f.task(); row[field] = value
            f.append(f.tasks,row)
            self.assertTrue(f.ensure())
            self.assertEqual(len(f.created()),1)

    def test_terminal_states_do_not_dedupe_or_rewrite_history(self):
        for status in ('completed','accepted','failed','partial','superseded','stale_claim'):
            f = self.fixture(); f.append(f.tasks,f.task(status))
            before = f.tasks.read_bytes()
            self.assertNotEqual(f.ensure(),'original-update')
            self.assertEqual(len(f.created()),1)
            self.assertTrue(f.tasks.read_bytes().startswith(before))

    def test_recent_failed_terminal_keeps_existing_retry_delay(self):
        f = self.fixture(); row = f.task('failed')
        row['completed_at'] = datetime.now(timezone.utc).isoformat()
        f.append(f.tasks,row)
        self.assertEqual(f.ensure(),'')
        self.assertEqual(f.created(),[])

    def test_existing_nonactivation_active_dedupe_unchanged(self):
        for status in ('pending','claimed','running'):
            f = self.fixture(); f.append(f.tasks,f.task(status))
            self.assertEqual(f.ensure(),'original-update')
            self.assertEqual(f.created(),[])

    def test_existing_nonactivation_different_package_supersede_unchanged(self):
        f = self.fixture(); row = f.task('pending'); row['params']['package_hash']='older'
        f.append(f.tasks,row)
        self.assertTrue(f.ensure())
        self.assertEqual(len(f.created()),1)
        self.assertEqual(f.ns['latest_task_states']()['original-update']['status'],'superseded')

    def test_natural_heartbeat_path_dedupes_pending_activation(self):
        f = self.fixture(); f.append(f.tasks,f.task())
        self.assertEqual(f.heartbeat()['worker_update_task_id'],'original-update')
        self.assertEqual(f.created(),[])

    def test_nonauthoritative_heartbeat_cannot_generate(self):
        f = self.fixture(); f.authoritative = False
        self.assertEqual(f.heartbeat()['worker_update_task_id'],'')
        self.assertEqual(f.created(),[])

    def test_already_activated_worker_does_not_create(self):
        f = self.fixture(); f.node = {'worker_version':'V1.1.23.139','package_hash':'package139'}
        f.append(f.tasks,f.task('completed'))
        self.assertTrue(f.heartbeat()['desired_identity_satisfied'])
        self.assertEqual(f.created(),[])

    def test_intervention_remains_blocking(self):
        f = self.fixture(); f.intervention = {'status':'ADMIN_RECOVERY_REQUIRED'}
        f.append(f.tasks,f.task())
        before = f.tasks.read_bytes()
        self.assertEqual(f.ensure(),'')
        self.assertEqual(f.tasks.read_bytes(),before)

    def concurrent(self, f, count=4, claim_locked=False):
        ctx = multiprocessing.get_context('fork')
        barrier, output = ctx.Barrier(count), ctx.Queue()
        processes = [ctx.Process(target=child_heartbeat,args=(f,barrier,output,claim_locked))
                     for _ in range(count)]
        try:
            for process in processes: process.start()
            answers = [output.get(timeout=15) for _ in processes]
            for process in processes:
                process.join(5)
                self.assertEqual(process.exitcode,0)
            self.assertEqual([a[0] for a in answers],['ok']*count)
            return [a[1] for a in answers]
        finally:
            for process in processes:
                if process.is_alive(): process.terminate()
                process.join()
            output.close(); output.join_thread()

    def test_concurrent_process_heartbeats_create_only_one_task(self):
        f = self.fixture()
        answers = self.concurrent(f)
        self.assertEqual(len(set(answers)),1)
        self.assertEqual(len(f.created()),1)

    def test_concurrent_process_heartbeats_reuse_pending_activation(self):
        f = self.fixture(); f.append(f.tasks,f.task())
        before = f.tasks.read_bytes()
        self.assertEqual(self.concurrent(f),['original-update']*4)
        self.assertEqual(f.tasks.read_bytes(),before)

    def test_concurrent_thread_heartbeats_create_only_one_task(self):
        f = self.fixture()
        barrier = threading.Barrier(4)
        def heartbeat():
            barrier.wait(timeout=5)
            return f.heartbeat()['worker_update_task_id']
        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(lambda _:heartbeat(),range(4)))
        self.assertEqual(len(set(answers)),1)
        self.assertEqual(len(f.created()),1)

    def test_concurrent_different_identity_pending_activation_never_creates(self):
        f = self.fixture(); row = f.task(); row['params']['package_hash']='previous-package'
        f.append(f.tasks,row)
        before = f.tasks.read_bytes()
        self.assertEqual(self.concurrent(f),['']*4)
        self.assertEqual(f.tasks.read_bytes(),before)

    def test_result_caller_holding_claim_lock_does_not_self_deadlock(self):
        f = self.fixture()
        self.assertTrue(self.concurrent(f,count=1,claim_locked=True)[0])
        self.assertEqual(len(f.created()),1)

    def test_original_claim_lock_covers_fresh_state_read(self):
        f = self.fixture(); original = f.ns['task_ledger_records']
        def checked_read():
            with f.claim.open('a+b') as lock:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            return original()
        f.ns['task_ledger_records'] = checked_read
        f.ensure()
        self.assertFalse(f.claim.with_name('worker_upgrade_generation.lock').exists())

    def test_claim_lock_released_after_exception(self):
        f = self.fixture()
        original = f.ns['current_worker_manifest']
        def fail(): raise ValueError('isolated failure')
        f.ns['current_worker_manifest'] = fail
        with self.assertRaises(ValueError): f.ensure()
        f.ns['current_worker_manifest'] = original
        self.assertTrue(self.concurrent(f,count=1)[0])



    def result_fixture(self, source=SOURCE):
        f = self.fixture(source); attach_result(f)
        row = f.task('running',claimed_by='local-01',claim_id='fixture-claim',
                     worker_generation='fixture-generation',lease_fencing_required=True,
                     lease_token_sha256=hashlib.sha256(b'synthetic-token').hexdigest())
        f.append(f.tasks,row)
        body = types.SimpleNamespace(
            node_id='local-01',task_id='original-update',status='success',
            summary='staged awaiting activation',claim_id='fixture-claim',
            worker_generation='fixture-generation',lease_token='synthetic-token',
            details={'activation_pending':True,'activation_nonce':'original-nonce',
                     'target_version':'V1.1.23.139','actual_package_hash':'package139',
                     'actual_source_hash':'source139'})
        return f,body

    def start_thread(self, callback):
        done, errors, values = threading.Event(),[],[]
        def invoke():
            try: values.append(callback())
            except BaseException as exc: errors.append(exc)
            finally: done.set()
        thread = threading.Thread(target=invoke,daemon=True)
        thread.start()
        return thread,done,errors,values

    def assert_claim_locked(self,f):
        with f.claim.open('a+b') as handle:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)

    def test_result_acceptance_first_preserves_proof_and_blocks_second_installer(self):
        f,body = self.result_fixture()
        f.manifest.update(worker_version='V1.1.23.140',package_hash='package140',source_hash='source140')
        f.identity = 'manifest140'
        accepted, release = threading.Event(),threading.Event()
        submit = f.ns['v8_submit_command']
        def accept_then_hold(*args,**kwargs):
            result = submit(*args,**kwargs)
            accepted.set()
            if not release.wait(8): raise AssertionError('bounded hold timeout')
            return result
        f.ns['v8_submit_command'] = accept_then_hold
        result = self.start_thread(lambda:f.ns['task_result'](body,None,{}))
        generation = None
        try:
            self.assertTrue(accepted.wait(5))
            before = f.ns['latest_task_states']()['original-update']
            self.assertEqual(before['status'],'pending_activation')
            self.assert_claim_locked(f)
            read = threading.Event()
            records = f.ns['task_ledger_records']
            def fresh_read():
                read.set(); return records()
            f.ns['task_ledger_records'] = fresh_read
            generation = self.start_thread(f.ensure)
            self.assertFalse(read.wait(0.1))
        finally:
            release.set(); result[0].join(8)
            if generation: generation[0].join(8)
        self.assertTrue(result[1].is_set()); self.assertEqual(result[2],[])
        self.assertTrue(generation[1].is_set()); self.assertEqual(generation[2],[])
        self.assertEqual(generation[3],[''])
        self.assertEqual(f.ns['latest_task_states']()['original-update'],before)
        self.assertEqual(f.created(),[])

    def test_generation_first_same_identity_serializes_result_acceptance(self):
        f,body = self.result_fixture()
        snapshot,release = threading.Event(),threading.Event()
        def pause(*args):
            snapshot.set()
            if not release.wait(8): raise AssertionError('bounded hold timeout')
            return {}
        f.ns['self_update_admin_intervention'] = pause
        generation = self.start_thread(f.ensure)
        result = None
        try:
            self.assertTrue(snapshot.wait(5)); self.assert_claim_locked(f)
            result = self.start_thread(lambda:f.ns['task_result'](body,None,{}))
            self.assertFalse(result[1].wait(0.1))
        finally:
            release.set(); generation[0].join(8)
            if result: result[0].join(8)
        self.assertTrue(generation[1].is_set()); self.assertEqual(generation[2],[])
        self.assertTrue(result[1].is_set()); self.assertEqual(result[2],[])
        final = f.ns['latest_task_states']()['original-update']
        self.assertEqual(final['status'],'pending_activation')
        self.assertEqual(final['activation_nonce'],'original-nonce')
        self.assertEqual(final['result_fence_status'],'lease_fence_match')
        self.assertEqual(f.created(),[])

    def test_generation_first_different_identity_linearizes_before_result_not_after_acceptance(self):
        f,body = self.result_fixture()
        f.manifest.update(worker_version='V1.1.23.140',package_hash='package140',source_hash='source140')
        f.identity = 'manifest140'
        snapshot,release = threading.Event(),threading.Event()
        def pause(*args):
            snapshot.set()
            if not release.wait(8): raise AssertionError('bounded hold timeout')
            return {}
        f.ns['self_update_admin_intervention'] = pause
        generation = self.start_thread(f.ensure)
        result = None
        try:
            self.assertTrue(snapshot.wait(5)); self.assert_claim_locked(f)
            result = self.start_thread(lambda:f.ns['task_result'](body,None,{}))
            self.assertFalse(result[1].wait(0.1))
        finally:
            release.set(); generation[0].join(8)
            if result: result[0].join(8)
        self.assertTrue(generation[1].is_set()); self.assertEqual(generation[2],[])
        self.assertTrue(result[1].is_set())
        self.assertEqual(len(result[2]),1)
        self.assertEqual(result[2][0].status_code,409)
        self.assertFalse(any(r.get('status')=='pending_activation' for r in f.rows(f.tasks)))
        self.assertEqual(len(f.created()),1)

    def test_actual_unknown_handler_result_calls_held_helper_without_deadlock(self):
        f,body = self.result_fixture()
        row = f.ns['latest_task_states']()['original-update']
        row['task_type'] = 'research_task'
        f.append(f.tasks,row)
        body.summary = 'unknown type acknowledged no handler'
        body.status = 'failed'; body.details = {}
        result = self.start_thread(lambda:f.ns['task_result'](body,None,{}))
        result[0].join(5)
        self.assertTrue(result[1].is_set())
        self.assertEqual(result[2],[])
        self.assertEqual(result[3][0]['task_status'],'need_worker_upgrade')
        self.assertEqual(len(f.created()),1)


    def test_private_generation_caller_set_and_no_recursive_claim_lock(self):
        functions = {n.name:n for n in ast.parse(SOURCE.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        callers = {name for name,node in functions.items() if any(
            isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
            and n.func.id=='_ensure_worker_upgrade_task_locked' for n in ast.walk(node))}
        self.assertEqual(callers,{'ensure_worker_upgrade_task','task_result'})
        for name in callers:
            function = functions[name]
            lock_scopes = [node for node in ast.walk(function) if isinstance(node, ast.With)
                           and any(isinstance(item.context_expr, ast.Call)
                                   and isinstance(item.context_expr.func, ast.Attribute)
                                   and isinstance(item.context_expr.func.value, ast.Name)
                                   and item.context_expr.func.value.id == 'TASK_CLAIM_LOCK'
                                   and item.context_expr.func.attr == 'open' for item in node.items)]
            self.assertEqual(len(lock_scopes), 1, name)
            helper_calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Name)
                            and node.func.id == '_ensure_worker_upgrade_task_locked']
            self.assertTrue(helper_calls)
            self.assertTrue(all(call in list(ast.walk(lock_scopes[0])) for call in helper_calls))
        reached,todo = set(),['_ensure_worker_upgrade_task_locked']
        while todo:
            name = todo.pop()
            if name in reached or name not in functions: continue
            reached.add(name)
            todo.extend(n.func.id for n in ast.walk(functions[name])
                        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name))
        for name in reached:
            self.assertFalse(any(isinstance(node, ast.Name) and node.id == 'TASK_CLAIM_LOCK'
                                 for node in ast.walk(functions[name])), name)
        self.assertFalse(reached & {'ensure_worker_upgrade_task','task_result','claim_task_atomically',
                                   'renew_worker_task_lease','recover_stale_current_task_if_needed'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
