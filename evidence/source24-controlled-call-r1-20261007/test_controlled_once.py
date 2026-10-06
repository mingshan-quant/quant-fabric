"""Selected original native transaction/event/capture on disposable fixtures.

No production DB, original-role claim, SDK or Provider execution. AST dependency
stubs are explicit; WAL/CAS/flock and original capture parsing are real locally.
"""
import ast
import contextlib
import hashlib
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
import threading
import types
from typing import Optional
import unittest
import controlled_once as C
import sdk_call as S

HERE=Path(__file__).resolve().parent
NATIVE=Path(os.environ.get('QF_ONCE_NATIVE','/workspace/source24-native-request-r1-20261007/native-source/hermes_cli/kanban_db.py'))
CONNECT=Path(os.environ.get('QF_ONCE_CONNECT',str(HERE/'kanban_db_connect.original.py')))
GUARD=Path(os.environ.get('QF_ONCE_GUARD','/workspace/engineering-adapter-r1/originals/outbound_budget.py'))
CAPTURE=Path(os.environ.get('QF_ONCE_CAPTURE','/workspace/engineering-review-receiver-r1/inspection/native_run.py'))
MATERIAL=Path(os.environ.get('QF_ONCE_MATERIAL','/workspace/source24-native-request-boundary-r2-20261007'))
FROZEN=C.EXPIRES.replace(day=6,hour=21)

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def original_native():
    assert C.sha(NATIVE.read_bytes())==C.NATIVE_SHA
    assert C.sha(CONNECT.read_bytes())=='e275e08d03b8af82213452e33db4bd246f485f6cba4db52434c6cdc5944e319f'
    ns=dict(contextlib=contextlib,sqlite3=sqlite3,Optional=Optional,time=time,secrets=secrets,Path=Path,
        _json_or_null=lambda v:json.dumps(v) if v is not None else None,
        _kb=types.SimpleNamespace(_assert_not_delegated_child_mutation=lambda p:None),
        _resolve_busy_timeout_ms=lambda:3000,
        _execute_boundary_with_retry=lambda c,q:c.execute(q),_check_file_length_invariant=lambda c:None)
    # Original tracked-connect import replaced ONLY in this isolated fixture.
    pkg=types.ModuleType('hermes_cli');pkg.__path__=[]
    helper=types.ModuleType('hermes_cli.sqlite_safe_read')
    helper.connect_tracked=lambda path,connect_fn,**kwargs:connect_fn(path,**kwargs)
    sys.modules['hermes_cli']=pkg;sys.modules['hermes_cli.sqlite_safe_read']=helper
    for path,names in ((CONNECT,{'write_txn','_main_db_file','_sqlite_connect'}),(NATIVE,{'_append_event'})):
        tree=ast.parse(path.read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        assert {n.name for n in nodes}==names
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),ns)
    return types.SimpleNamespace(__file__=str(NATIVE),write_txn=ns['write_txn'],_append_event=ns['_append_event'])

def create(db):
    conn=sqlite3.connect(db);conn.row_factory=sqlite3.Row;conn.execute('PRAGMA journal_mode=WAL')
    conn.executescript('''
    CREATE TABLE tasks(id TEXT PRIMARY KEY,idempotency_key TEXT,status TEXT,body TEXT,claim_lock TEXT,current_run_id INTEGER,worker_pid INTEGER);
    CREATE TABLE task_events(id INTEGER PRIMARY KEY,task_id TEXT,run_id INTEGER,kind TEXT,payload TEXT,created_at INTEGER);
    CREATE TABLE task_runs(id INTEGER PRIMARY KEY,task_id TEXT);
    ''')
    body=(MATERIAL/'native-task-body.r2.md').read_text()
    conn.execute('INSERT INTO tasks VALUES (?,?,?,?,NULL,NULL,NULL)',(C.TASK,C.KEY,'blocked',body))
    native=original_native()
    native._append_event(conn,C.TASK,'created',{})
    native._append_event(conn,C.TASK,'blocked',{'reason':'initial_status'})
    conn.commit();conn.close();db.with_name(db.name+'.dispatch.lock').write_bytes(b'')

def open_once(db,fd,clock=lambda:FROZEN):
    conn=sqlite3.connect(db,timeout=10);conn.row_factory=sqlite3.Row
    binding=dict(role_receipt_sha256=C.sha(b'SYNTHETIC_ROLE_NOT_AUTHORIZATION'),
        installation_binding_sha256=C.sha(b'SYNTHETIC_INSTALLATION'),prompt_sha256=C.sha(b'synthetic exact prompt'),
        system_messages_sha256=C.sha(C.encoded([{'role':'system','content':'synthetic role identity'}]).encode()),db_path=str(db))
    return C.NativeOnce(original_native(),conn,(MATERIAL/'native-task-body.r2.md').read_bytes(),
        (MATERIAL/'target-manifest.unsigned.r2.json').read_bytes(),binding,fd,clock)

def wire_request(**overrides):
    v=dict(model='deepseek-flash',max_tokens=8192,thinking={'type':'disabled'},stream=False,
        messages=[{'role':'system','content':'synthetic role identity'},
                  {'role':'user','content':'synthetic exact prompt\nGOVERNANCE_REQUEST_SHA256:'+C.sha(b'synthetic exact prompt')}])
    v.update(overrides)
    raw=C.encoded(v).encode()
    return types.SimpleNamespace(read=lambda:raw,method='POST',url=types.SimpleNamespace(
        host='api.deepseek.com',scheme='https',path='/chat/completions'))

def race(db,fd,queue):
    try:
        once=open_once(Path(db),fd);once.reserve_request(wire_request().read());queue.put('PERMIT')
    except Exception as e:queue.put('REFUSED:'+str(e))

class Controlled(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.db=self.root/'fixture.db';create(self.db)
        self.lock=C.exact_dispatch_lock(self.db);self.fd=self.lock.__enter__();self.addCleanup(self.lock.__exit__,None,None,None)
        self.once=open_once(self.db,self.fd);self.addCleanup(self.once.conn.close)
        self.original=load('original952',GUARD)
    def guard(self,inspect=False):
        return C.guard_class(self.original,self.once,b'synthetic exact prompt')(self.root,inspect_only=inspect)
    def test_atomic_once_restart_and_sticky_block(self):
        self.guard().reserve(wire_request())
        fresh=open_once(self.db,self.fd);self.addCleanup(fresh.conn.close)
        with self.assertRaisesRegex(ValueError,'owner_used_no_retry'):fresh.reserve_request(b'other')
        self.assertEqual([v['phase'] for v in fresh.events()],['CONTROLLED_CLAIMED','WIRE_RESERVED'])
        self.assertEqual(fresh.task()['status'],'blocked')
        self.assertEqual(fresh.conn.execute('SELECT count(*) FROM task_runs').fetchone()[0],0)
    def test_two_process_cas_only_one_permit(self):
        # Same inherited qualified flock intentionally permits CAS contention.
        ctx=multiprocessing.get_context('fork');q=ctx.Queue()
        ps=[ctx.Process(target=race,args=(str(self.db),self.fd,q)) for _ in range(2)]
        for p in ps:p.start()
        for p in ps:p.join(10);self.assertEqual(p.exitcode,0)
        results=[q.get(timeout=1) for _ in ps]
        self.assertEqual(results.count('PERMIT'),1);self.assertEqual(len(self.once.events()),2)
    def test_final_sdk_send_thread_uses_new_native_connection(self):
        guard=self.guard();errors=[]
        def send():
            try:guard.reserve(wire_request())
            except Exception as e:errors.append(e)
        thread=threading.Thread(target=send);thread.start();thread.join(10)
        self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
        self.assertEqual(len(self.once.events()),2)
    def test_ambiguous_postcommit_spent_no_permit(self):
        real=self.once.native.write_txn
        @contextlib.contextmanager
        def unknown(conn):
            with real(conn):yield
            raise OSError('SYNTHETIC_UNKNOWN_AFTER_COMMIT')
        unknown.__wrapped__=real.__wrapped__
        self.once.native.write_txn=unknown
        with self.assertRaises(OSError):self.guard().reserve(wire_request())
        self.assertEqual(len(self.once.events()),2)
        fresh=open_once(self.db,self.fd);self.addCleanup(fresh.conn.close)
        with self.assertRaisesRegex(ValueError,'owner_used_no_retry'):fresh.reserve_request(b'retry')
    def test_expired_before_claim(self):
        self.once.clock=lambda:C.EXPIRES
        with self.assertRaisesRegex(ValueError,'expired'):self.guard().reserve(wire_request())
        self.assertEqual(self.once.events(),[])
    def test_expired_at_transaction(self):
        stamps=iter([FROZEN,C.EXPIRES]);self.once.clock=lambda:next(stamps)
        with self.assertRaisesRegex(ValueError,'expired'):self.guard().reserve(wire_request())
        self.assertEqual(self.once.events(),[])
    def test_card_body_or_dispatch_drift(self):
        for sql in ("UPDATE tasks SET body='drift'","UPDATE tasks SET status='running'","INSERT INTO task_runs(task_id) VALUES ('t_9174d027')"):
            with self.subTest(sql=sql):
                self.once.conn.execute('SAVEPOINT bad');self.once.conn.execute(sql)
                with self.assertRaises(ValueError):self.once.task()
                self.once.conn.execute('ROLLBACK TO bad');self.once.conn.execute('RELEASE bad')
    def test_owner_collision_in_other_task_fails(self):
        self.once.conn.execute('INSERT INTO task_events(task_id,kind,payload) VALUES (?,?,?)',('archived-other',C.EVENT,
            json.dumps(dict(owner_approval=C.OWNER,body_sha256=C.BODY_SHA,target_sha256=C.TARGET_SHA))))
        self.once.conn.commit()
        with self.assertRaisesRegex(ValueError,'owner_scope_conflict'):self.guard().reserve(wire_request())
    def test_duplicate_key_including_archived_fails(self):
        self.once.conn.execute('INSERT INTO tasks VALUES (?,?,?,?,NULL,NULL,NULL)',('archived',C.KEY,'archived','old'));self.once.conn.commit()
        with self.assertRaisesRegex(ValueError,'same_key'):self.guard().reserve(wire_request())
    def test_inspection_never_claims(self):
        with self.assertRaises(self.original.BudgetInspectionComplete):self.guard(True).reserve(wire_request())
        self.assertEqual(self.once.events(),[])
    def test_inspection_observes_role_without_future_hash_cycle(self):
        self.once.binding['system_messages_sha256']='0'*64
        with self.assertRaises(self.original.BudgetInspectionComplete):self.guard(True).reserve(wire_request())
        observed=json.loads((self.root/'inspection-system-binding.json').read_text())
        self.assertNotEqual(observed['system_messages_sha256'],'0'*64)
        self.assertEqual(self.once.events(),[])
        with self.assertRaisesRegex(ValueError,'original_role_system_binding'):self.guard().reserve(wire_request())
    def test_complete_prompt_refuses_missing_accepted_original(self):
        with self.assertRaises(ValueError):S.prepare_prompt(b'wrong body',b'wrong target',b'wrong source',b'pretend signature')
    def test_output_and_reasoning_ambiguity_rejected(self):
        for changes in (dict(max_tokens=8193),dict(max_tokens=True),dict(max_tokens=0),
            dict(thinking={'type':'enabled'}),dict(thinking=None),dict(reasoning_effort='high'),
            dict(thinking_budget_tokens=8192),dict(max_completion_tokens=8192),dict(n=2),dict(n=True),dict(stream=True),
            dict(best_of=2),dict(service_tier='priority')):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):self.guard().reserve(wire_request(**changes))
        self.assertEqual(self.once.events(),[])
    def test_multibyte_complete_input_and_role_drift(self):
        for changes in (dict(padding='界'*44000),dict(messages=[{'role':'user','content':'wrong'}]),
                        dict(messages=[{'role':'system','content':'another role'},wire_request_value()['messages'][-1]]),dict(tools=[{}])):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):self.guard().reserve(wire_request(**changes))
        self.assertEqual(self.once.events(),[])
    def test_missing_lock_no_creation(self):
        other=self.root/'other.db';other.touch()
        with self.assertRaises(FileNotFoundError):
            with C.exact_dispatch_lock(other):pass
        self.assertFalse(other.with_name(other.name+'.dispatch.lock').exists())
    def test_real_httpx_final_request_route_bound(self):
        import httpx
        for url in ('https://api.deepseek.com:444/chat/completions','https://api.deepseek.com/chat/completions?alternate=1'):
            with self.assertRaisesRegex(ValueError,'route_model'):
                self.guard().reserve(httpx.Request('POST',url,content=wire_request().read()))
        self.assertEqual(self.once.events(),[])
        self.guard().reserve(httpx.Request('POST','https://api.deepseek.com/chat/completions',content=wire_request().read()))
        self.assertEqual(len(self.once.events()),2)
    def test_capture_collect_success_and_failure_and_replay(self):
        for reason,exitcode,completed,finish,expected in (
            ('exited',0,True,'stop','CAPTURED_AWAITING_ORIGINAL_CONSUMER'),
            ('timeout',0,True,'stop','FAILED_OR_UNKNOWN_NO_RETRY'),
            ('interrupted',0,True,'stop','FAILED_OR_UNKNOWN_NO_RETRY'),
            ('exited',0,False,'length','FAILED_OR_UNKNOWN_NO_RETRY')):
            with self.subTest(reason=reason,completed=completed):
                d=self.root/(reason+str(completed));d.mkdir();db=d/'fixture.db';create(db)
                with C.exact_dispatch_lock(db) as fd:
                    once=open_once(db,fd);self.addCleanup(once.conn.close);r=once.reserve_request(b'final body')
                    capture=load('original_capture',CAPTURE)
                    args=capture.arguments(['run','--state-dir',str(d/'capture'),'--task-id',C.TASK,
                        '--source-id',C.TARGET_SHA,'--run-id',C.RUN,'--attempt-id',C.OWNER,
                        '--authorization-ref',C.OWNER,'--timeout','150','--','SYNTHETIC_NOT_EXECUTED'])
                    with capture.locked_run(args) as (binding,key,run):
                        attempt,manifest=capture.reserve(args,binding,key,run)
                        event=dict(type='result',session_id='SYNTHETIC_SESSION',task_id=C.TASK,source_id=C.TARGET_SHA,
                            owner_approval=C.OWNER,claim=C.RUN,role_receipt_sha256=once.binding['role_receipt_sha256'],
                            request_body_sha256=r['request_body_sha256'],completed=completed,failed=False,
                            finish_reason=finish,turn_exit_reason='text_response(finish_reason=stop)' if completed else 'max_iterations_reached(1/1)',
                            charged_output_tokens=8192,reasoning_tokens=0,decision=dict(target_sha256=C.TARGET_SHA,classification='REQUIRES_NEW_ACCEPTANCE'))
                        (attempt/'stdout.raw').write_bytes((C.encoded(event)+'\n').encode());(attempt/'stderr.raw').write_bytes(b'')
                        capture.write_json(attempt/'execution.json',dict(origin='run',native_exit_code=exitcode,reason=reason,
                            raw_complete=True,wrapper_signal=15 if reason=='interrupted' else None,error=None))
                        args.mode='collect';first=once.collect_verified(capture,args,attempt)
                        self.assertEqual(first['phase'],expected);self.assertEqual(once.collect_verified(capture,args,attempt),first)
                        self.assertEqual(len(once.events()),3)
                        with self.assertRaises(ValueError):once.reserve_request(b'never retry')
    def test_provider_usage_missing_or_nonzero_reasoning_unknown(self):
        for details in (None,{'reasoning_tokens':4},{'reasoning_tokens':False}):
            value=response();value['usage']['completion_tokens_details']=details
            o=S.provider_observation(json.dumps(value).encode());self.assertFalse(o['complete_charged_output_observed'])
            self.assertIsNone(o['actual_cost'])
    def test_sdk_exit0_incomplete_never_success(self):
        self.guard().reserve(wire_request());guard=types.SimpleNamespace(reservation=self.once.events()[1])
        o=S.provider_observation(json.dumps(response()).encode());o['request_body_sha256']=guard.reservation['request_body_sha256']
        good=dict(completed=True,failed=False,turn_exit_reason='text_response(finish_reason=stop)')
        self.assertEqual(S.final_event(good,[o],guard,'SYNTHETIC_SESSION')[1],0)
        for change in (dict(completed=False),dict(failed=True),dict(turn_exit_reason='max_iterations_reached(1/1)'),dict(turn_exit_reason='stop-ish')):
            self.assertEqual(S.final_event(dict(good,**change),[o],guard,'SYNTHETIC_SESSION')[1],2)
        o['finish_reason']='length';self.assertEqual(S.final_event(good,[o],guard,'SYNTHETIC_SESSION')[1],2)

def wire_request_value():return json.loads(wire_request().read())
def response():
    return dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(dict(
        target_sha256=C.TARGET_SHA,classification='REQUIRES_NEW_ACCEPTANCE'))))],
        usage=dict(completion_tokens=8192,completion_tokens_details=dict(reasoning_tokens=0)))

if __name__=='__main__':unittest.main(verbosity=2)
