"""Only new deadline/completeness boundaries; no old19 suite, SDK or egress."""
import contextlib
from datetime import timedelta
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
import controlled_once as C
import sdk_call as S

R1=Path(os.environ.get('QF_ONCE_R1','/workspace/source24-controlled-call-r1-20261007'))
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
assert C.sha((R1/'test_controlled_once.py').read_bytes())=='49bd690ff09daad7eb5ab7b97f887116ad60ee7b30e69a415fb39400db63d67c'
F=load('r1_fixture_helpers_only',R1/'test_controlled_once.py')
B=load('frozen_r1_deadline_baseline',R1/'controlled_once.py')
OLD_S=load('frozen_r1_completion_baseline',R1/'sdk_call.py')

def deny_egress(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system'):
        raise RuntimeError('R2_SYNTHETIC_EGRESS_FORBIDDEN:'+event)
sys.addaudithook(deny_egress)

class Clock:
    def __init__(self):self.value=C.EXPIRES-timedelta(microseconds=100)
    def __call__(self):return self.value
    def advance(self):self.value=C.EXPIRES+timedelta(microseconds=100)

def complete():
    return dict(target_sha256=C.TARGET_SHA,classification='REQUIRES_NEW_ACCEPTANCE',
        reasons=['Changed source hash is not the accepted original.'],
        missing_real_inputs=['Actual remaining resource ledger'],
        resource_applicability=dict(status='UNKNOWN',reasons=['No resource record supplied; no grant inferred.']))

def final(decision):
    guard=types.SimpleNamespace(reservation=dict(claim=C.RUN,request_body_sha256=C.sha(b'synthetic final body'),
        binding=dict(role_receipt_sha256=C.sha(b'SYNTHETIC_ROLE_NOT_AUTHORIZATION'))))
    result=dict(completed=True,failed=False,turn_exit_reason='text_response(finish_reason=stop)')
    observation=dict(finish_reason='stop',charged_output_tokens=20,reasoning_tokens=0,
        complete_charged_output_observed=True,request_body_sha256=guard.reservation['request_body_sha256'],decision=decision)
    return result,[observation],guard,'SYNTHETIC_SESSION'

class R2(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def once(self,label='new',baseline=False):
        db=self.root/(label+'.db');F.create(db)
        lock=C.exact_dispatch_lock(db);fd=lock.__enter__();self.addCleanup(lock.__exit__,None,None,None)
        seed=F.open_once(db,fd);self.addCleanup(seed.conn.close)
        if not baseline:return seed
        return B.NativeOnce(seed.native,seed.conn,seed.body,seed.target,seed.binding,fd,seed.clock)
    def advance_after_commit(self,once,clock):
        real=once.native.write_txn
        @contextlib.contextmanager
        def crossing(conn):
            with real(conn):yield
            clock.advance()  # Real original transaction has committed by here.
        crossing.__wrapped__=real.__wrapped__
        once.native.write_txn=crossing;once.clock=clock
    def spent(self,once):
        self.assertEqual([v['phase'] for v in once.events()],['CONTROLLED_CLAIMED','WIRE_RESERVED'])
        self.assertTrue(once.events()[1]['no_refund'])
        self.assertEqual(once.task()['status'],'blocked')
        self.assertEqual(once.conn.execute('SELECT COUNT(*) FROM task_runs').fetchone()[0],0)
    def test_reproduce_r1_commit_crossing_and_r2_spent_refusal(self):
        old=self.once('old',True);clock=Clock();self.advance_after_commit(old,clock)
        self.assertEqual(old.reserve_request(b'exact')['phase'],'WIRE_RESERVED')
        self.assertGreater(clock(),C.EXPIRES);self.spent(old)
        new=self.once();clock=Clock();self.advance_after_commit(new,clock)
        with self.assertRaisesRegex(ValueError,'expired_after_commit_spent'):new.reserve_request(b'exact')
        self.spent(new)
        with self.assertRaisesRegex(ValueError,'expired'):new.reserve_request(b'retry forbidden')
        self.spent(new)
    def test_guard_final_close_window_refuses_without_refund(self):
        once=self.once();clock=Clock();once.clock=clock
        original=F.load('original952_deadline',F.GUARD)
        guard=C.guard_class(original,once,b'synthetic exact prompt')(self.root)
        real=once.reserve_on_transport_thread
        def after_close(raw):
            value=real(raw);clock.advance();return value
        once.reserve_on_transport_thread=after_close
        with self.assertRaisesRegex(ValueError,'expired_final_boundary_spent'):guard.reserve(F.wire_request())
        self.spent(once);self.assertEqual(guard.sent,1)
        self.assertEqual(guard.reservation['phase'],'WIRE_RESERVED')
    def test_r1_incomplete_reproduced_and_r2_preserves_original(self):
        decision=dict(target_sha256=C.TARGET_SHA,classification='REQUIRES_NEW_ACCEPTANCE')
        raw=C.encoded(decision)
        self.assertEqual(OLD_S.final_event(*final(decision))[1],0)
        event,code=S.final_event(*final(decision));self.assertEqual(code,2)
        self.assertFalse(event['decision_complete']);self.assertIn('decision_missing_fields',event['decision_error'])
        self.assertEqual(C.encoded(event['decision']),raw);self.assertIsNone(event['actual_cost']);self.assertFalse(event['acceptance'])
    def test_required_types_and_target_fail_closed(self):
        for key in ('target_sha256','classification','reasons','missing_real_inputs','resource_applicability'):
            d=complete();del d[key]
            with self.subTest(missing=key):self.assertEqual(S.final_event(*final(d))[1],2)
        for key,value in (('target_sha256','0'*64),('classification','ACCEPTED'),('reasons',[]),('reasons','reason'),
            ('reasons',[False]),('reasons',[' ']),('missing_real_inputs',None),('missing_real_inputs',[{}]),
            ('resource_applicability',{}),('resource_applicability','UNKNOWN'),
            ('resource_applicability',dict(status=False,reasons=['x'])),
            ('resource_applicability',dict(status='UNKNOWN',reasons=[]))):
            with self.subTest(key=key,value=value):
                d=complete();d[key]=value;self.assertEqual(S.final_event(*final(d))[1],2)
    def test_complete_unknown_resource_is_candidate_not_acceptance(self):
        for missing in ([],['Actual remaining ledger']):
            d=complete();d['missing_real_inputs']=missing
            e,code=S.final_event(*final(d));self.assertEqual(code,0);self.assertTrue(e['decision_complete'])
            self.assertFalse(e['acceptance']);self.assertIsNone(e['actual_cost'])
    def test_capture_collect_rejects_incomplete_exit0_preserves_spent(self):
        for good in (False,True):
            once=self.once('capture'+str(good));r=once.reserve_request(b'synthetic final body')
            capture=F.load('exact_original_capture_r2',F.CAPTURE)
            args=capture.arguments(['run','--state-dir',str(self.root/('capture'+str(good))),
                '--task-id',C.TASK,'--source-id',C.TARGET_SHA,'--run-id',C.RUN,'--attempt-id',C.OWNER,
                '--authorization-ref',C.OWNER,'--timeout','150','--','SYNTHETIC_NOT_EXECUTED'])
            with capture.locked_run(args) as (binding,key,run):
                attempt,manifest=capture.reserve(args,binding,key,run)
                event=dict(type='result',session_id='SYNTHETIC_SESSION',task_id=C.TASK,source_id=C.TARGET_SHA,
                    owner_approval=C.OWNER,claim=C.RUN,role_receipt_sha256=once.binding['role_receipt_sha256'],
                    request_body_sha256=r['request_body_sha256'],completed=True,failed=False,
                    finish_reason='stop',turn_exit_reason='text_response(finish_reason=stop)',
                    charged_output_tokens=20,reasoning_tokens=0,decision=complete() if good else dict(
                        target_sha256=C.TARGET_SHA,classification='REQUIRES_NEW_ACCEPTANCE'))
                stdout=(C.encoded(event)+'\n').encode();(attempt/'stdout.raw').write_bytes(stdout);(attempt/'stderr.raw').write_bytes(b'')
                capture.write_json(attempt/'execution.json',dict(origin='run',native_exit_code=0,reason='exited',raw_complete=True,wrapper_signal=None,error=None))
                args.mode='collect';first=once.collect_verified(capture,args,attempt)
                self.assertEqual(first['phase'],'CAPTURED_AWAITING_ORIGINAL_CONSUMER' if good else 'FAILED_OR_UNKNOWN_NO_RETRY')
                self.assertEqual(once.collect_verified(capture,args,attempt),first)
                self.assertEqual((attempt/'stdout.raw').read_bytes(),stdout)
                with self.assertRaisesRegex(ValueError,'owner_used'):once.reserve_request(b'no retry')
                self.assertEqual(len(once.events()),3)

if __name__=='__main__':unittest.main(verbosity=2)
