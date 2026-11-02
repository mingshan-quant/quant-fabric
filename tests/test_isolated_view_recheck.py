"""Synthetic recheck fixtures; no Root, trading keys, network or runtime claims."""
import importlib.util,json,os,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('original_isolated_fixture',HERE/'test_isolated_history.py')
F=importlib.util.module_from_spec(sp);sp.loader.exec_module(F)
A,N,P,I=F.A,F.N,F.P,F.I

class ViewRecheck(F.Fixture):
    def set_status(self,status):
        with self.c.connect()as c:c.execute('UPDATE runs SET status=? WHERE digest=?',(status,self.record['package_sha256']))
    def status(self):
        with self.c.connect()as c:return c.execute('SELECT status FROM runs WHERE digest=?',(self.record['package_sha256'],)).fetchone()[0]
    def view(self,stage='view'):
        with self.c.connect()as c:
            c.execute('BEGIN');return A._isolated_history_guard(self.c,self.record,c,self.ref,stage=stage,uid=os.getuid())
    def test_view_rechecks_unknown_current_without_health_promotion(self):
        self.set_status('UNVERIFIED');before=self.old_dump_without_current()
        self.assertEqual(self.view(),{9001});self.assertEqual(self.status(),'UNVERIFIED')
        self.assertEqual(self.old_dump_without_current(),before)
    def old_dump_without_current(self):
        with self.c.connect()as c:
            return [c.execute('SELECT * FROM '+n+' ORDER BY 1').fetchall()for n in ('account_gate_scope','account_gate_intents','order_events')]
    def test_native_slot_still_rejects_unknown(self):
        self.set_status('UNVERIFIED')
        with self.assertRaisesRegex(F.ContractError,'new_run_binding'):self.view('native_slot')
    def test_after_start_still_rejects_unknown(self):
        self.set_status('UNVERIFIED')
        with self.assertRaisesRegex(F.ContractError,'new_run_binding'):self.view('after_start')
    def test_default_projection_still_rejects_unknown(self):
        self.set_status('UNVERIFIED')
        with self.c.connect()as c:
            c.execute('BEGIN')
            with self.assertRaisesRegex(F.ContractError,'new_run_binding'):A._isolated_stream_root(c,self.record,self.ref)
    def test_other_status_not_recovered(self):
        for state in ('STOPPED','REJECTED','UNKNOWN','LIVE'):
            self.set_status(state)
            with self.assertRaises(F.ContractError):self.view()
    def test_current_record_mismatch_still_rejects(self):
        self.set_status('UNVERIFIED')
        with self.c.connect()as c:c.execute('UPDATE runs SET record=? WHERE digest=?',(b'{}',self.record['package_sha256']))
        with self.assertRaisesRegex(F.ContractError,'new_run_binding'):self.view()
    def test_old_financial_state_change_still_rejects(self):
        self.set_status('UNVERIFIED')
        with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='SETTLED' WHERE intent_id='old-held'")
        with self.assertRaisesRegex(F.ContractError,'old_root_projection'):self.view()
    def test_old_status_change_still_rejects(self):
        self.set_status('UNVERIFIED')
        with self.c.connect()as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old[0]['digest'],))
        with self.assertRaisesRegex(F.ContractError,'old_root_projection'):self.view()
    def test_old_sdk_content_change_still_rejects(self):
        self.set_status('UNVERIFIED');p=next(iter(self.ref['databases']));rid,name=p.split('/')
        old=next(v for v in self.old if v['run_id']==rid);(self.root/old['digest']/'state'/name).write_bytes(b'changed')
        with self.assertRaises(F.ContractError):self.view()
    def test_kernel_failure_does_not_recover_or_write_status(self):
        self.set_status('UNVERIFIED')
        with patch.object(A,'_isolated_kernel',side_effect=F.ContractError('synthetic_kernel_changed')):
            with self.assertRaisesRegex(F.ContractError,'kernel_changed'):self.view()
        self.assertEqual(self.status(),'UNVERIFIED')
    def test_truthy_non_boolean_recheck_rejects(self):
        with self.assertRaisesRegex(F.ContractError,'recheck_mode'):
            A._isolated_new_delta('runs',{},self.record,recheck_current='yes')
    def run_original_serve(self,*,healthy_second):
        spec=importlib.util.spec_from_file_location('native_limits_fixture',HERE/'test_native_supervisor.py')
        fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
        s=object.__new__(N.NativeSupervisor);s.consumer=self.c;s.limits=fixture.limits()
        s._inspect=lambda _: {'ActiveState':'active'};s.plan=lambda _: {};s._verify_unit=lambda *_:None
        def no_start(*args,**kwargs):raise AssertionError('must never launch child during view recovery')
        s.start_or_resume=no_start;calls=[]
        def observe(record):
            calls.append(1)
            if len(calls)==1:raise F.ContractError('synthetic_transient')
            self.view()
            return {'native_snapshot':{'synthetic':True},'control':{'reconciliation':'PASS'if healthy_second else'UNKNOWN_OR_FAILED'}}
        s.observe_once=observe
        class Stop:
            def __init__(self):self.n=0
            def is_set(self):return self.n>=2
            def wait(self,_):self.n+=1
        with patch.object(I,'load_optional',return_value=None):
            s.serve(self.record,Stop(),local_preflight={'synthetic':'unchanged; not used to start'})
        self.assertEqual(len(calls),2)
    def test_only_original_serve_promotes_after_fresh_pass(self):
        before=self.old_dump_without_current();self.run_original_serve(healthy_second=True)
        self.assertEqual(self.status(),'RUNNING');self.assertEqual(self.old_dump_without_current(),before)
    def test_original_serve_does_not_promote_without_reconciliation(self):
        self.run_original_serve(healthy_second=False);self.assertEqual(self.status(),'UNVERIFIED')

if __name__=='__main__':unittest.main()
