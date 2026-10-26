from pathlib import Path
import sys
TESTS=Path(__file__).resolve().parent
ROOT=TESTS.parent
# Isolated (-I) execution resolves the repository and its existing synthetic fixture.
sys.path[:0]=[str(ROOT),str(TESTS)]
import copy,json,unittest,time
from datetime import datetime,timezone
from decimal import Decimal
from unittest.mock import patch
import test_warm_authority as B
from executor import keyless_test_incident_v1 as I

class HealthOnlyBuilder(unittest.TestCase):
    def setUp(self):
        B.WarmBuilder.setUp(self)
        self.A=B.A
        prior=self.A.parse(self.kw['prior_document_raw'])
        self.original_intent=I.expected_intent(self.A.parse(self.kw['record_raw']),'2026-10-26T20:06:00Z')
        prior['target_intent']=copy.deepcopy(self.original_intent)
        self.kw['prior_document_raw']=self.A.canonical(prior)
        self.stack.enter_context(patch.object(self.A,'PRIOR_DOCUMENT',self.A.pin(self.kw['prior_document_raw'])))
        self.kw.update(health_only=True,signal_at='2026-10-26T20:06:00Z')
    def test_exact_complete_old_intent_preserved_with_real_sampler_seam(self):
        before=copy.deepcopy(self.kw);out=self.A.build_warm(**self.kw)
        doc=self.A.parse(out['files']['keyless_test_incident_r3.json'])
        self.assertEqual(out['kind'],'HEALTH_ONLY_CLOSED_NOT_ENTRY_AUTHORITY')
        self.assertFalse(out['execution_authorized']);self.assertEqual(len(self.called),1)
        self.assertEqual(doc['target_intent'],self.original_intent)
        self.assertEqual(self.A.canonical(doc['target_intent']),self.A.canonical(self.original_intent))
        self.assertEqual(doc['target_record'],self.A.parse(self.kw['record_raw']))
        self.assertEqual(self.called[0][0]['target_intent'],self.original_intent)
        self.assertEqual(self.kw,before)
    def test_after_original_window_is_health_only_same_day(self):
        self.kw['created_at']='2026-10-26T22:15:00Z'
        self.sample.side_effect=None;self.sample.return_value={'sampled_at':'2026-10-26T22:15:16Z','nonce':self.kw['nonce'],'execution_authorized':False}
        out=self.A.build_warm(**self.kw)
        self.assertEqual(self.A.parse(out['files']['keyless_test_incident_r3.json'])['target_intent'],self.original_intent)
        self.assertEqual(out['kind'],'HEALTH_ONLY_CLOSED_NOT_ENTRY_AUTHORITY')
    def test_actual_risk_view_has_no_offer_after_expiry_even_if_healthy(self):
        for at in('2026-10-26T20:07:00Z','2026-10-26T21:57:00Z','2026-10-26T22:15:16Z','2026-10-26T23:59:59Z'):
            with self.subTest(at=at):
                c=object.__new__(I.IncidentContract);c.clock=lambda:I.utc(at);c.target=copy.deepcopy(self.original_intent)
                c.record=self.A.parse(self.kw['record_raw']);c.historical_pnl=Decimal('-.89406564')
                c.basis={'peak_equity':'500','day_start_equity':'500','risk_day':'2026-10-26','day_halt':False,'drawdown_halt':False}
                c.frame={'at':at,'target_view':{'equity':'500','peak_equity':'500'},'position_margin':'0','pair_notionals':{}}
                c.target_root_state=None;c.execution_source=self.A.EXECUTION_SOURCE;c.doc={'effective_source_commit':'e'*40};c.recovering=False
                facts={'local_phase':None,'local_request_body':None,'local_order_id':None,'signal_consumed':False,'native_dispatches':[]}
                view=c.risk_view(facts)
                self.assertFalse(view['incident_new_entries_allowed']);self.assertIsNone(view['incident_request_offer'])
                self.assertFalse(I.native_incident_entry_allowed(type('Adapter',(),{'incident':c})(),view))
    def test_health_mode_cannot_select_new_signal(self):
        for signal in('2026-10-26T21:56:00Z','2026-10-26T22:01:00Z','2026-10-26T20:11:00Z'):
            with self.subTest(signal=signal),self.assertRaisesRegex(ValueError,'health_only_original_expired_intent_required'):
                self.A.build_warm(**{**self.kw,'signal_at':signal})
        self.sample.assert_not_called()
    def test_expired_intent_is_not_authorized_in_default_mode(self):
        with self.assertRaisesRegex(ValueError,'future_slot_no_backfill_or_expiry_change'):
            self.A.build_warm(**{**self.kw,'health_only':False})
        self.sample.assert_not_called()
    def test_mode_requires_exact_boolean(self):
        for value in(None,1,0,'true',[],{}):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'explicit_health_only_boolean'):
                self.A.build_warm(**{**self.kw,'health_only':value})
        self.sample.assert_not_called()
    def test_original_intent_expiry_required_before_sampling(self):
        with self.assertRaisesRegex(ValueError,'health_only_original_expired_intent_required'):
            self.A.build_warm(**{**self.kw,'created_at':'2026-10-26T20:06:59Z'})
        self.sample.assert_not_called()
    def test_actual_sample_cannot_precede_created_or_old_expiry(self):
        self.sample.side_effect=None
        for at in('2026-10-26T20:06:59Z','2026-10-26T21:36:59Z'):
            self.sample.return_value={'sampled_at':at}
            with self.subTest(at=at),self.assertRaisesRegex(ValueError,'health_only_actual_sample_after_original_expiry'):
                self.A.build_warm(**self.kw)
    def test_original_risk_day_still_blocks_next_day(self):
        self.sample.side_effect=None;self.sample.return_value={'sampled_at':'2026-10-27T00:00:00Z'}
        with self.assertRaisesRegex(ValueError,'original_risk_day26'):self.A.build_warm(**self.kw)
    def test_nonce_missing_or_wrong_type_refused(self):
        for value in(None,17,'x'*32,'1'*31,'A'*32):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'new_Main_nonce_required'):
                self.A.build_warm(**{**self.kw,'nonce':value})
        self.sample.assert_not_called()
    def test_modified_original_intent_bytes_are_rejected(self):
        changed=self.A.parse(self.kw['prior_document_raw']);changed['target_intent']['client_order_id']='qf-forged'
        with self.assertRaisesRegex(ValueError,'preserve_previous_authority_full_bytes'):
            self.A.build_warm(**{**self.kw,'prior_document_raw':self.A.canonical(changed)})
        self.sample.assert_not_called()
    def test_real_sampler_failure_is_propagated(self):
        self.sample.side_effect=ValueError('same_child_or_full_ledger_changed')
        with self.assertRaisesRegex(ValueError,'same_child_or_full_ledger_changed'):self.A.build_warm(**self.kw)
    def test_cold_proof_extension_still_refused(self):
        cfg=self.A.parse(self.kw['native_config_raw']);cfg['preflight']['valid_until']='2026-10-26T23:00:00Z'
        with self.assertRaises(ValueError):self.A.build_warm(**{**self.kw,'native_config_raw':self.A.canonical(cfg)})
        self.sample.assert_not_called()

class DonorInterpreterIdentity(unittest.TestCase):
    """Execute the real donor's identity prefix, without pretending Root health."""
    def setUp(self):
        import ast
        from types import SimpleNamespace
        self.S=SimpleNamespace;self.venv='/opt/quant-fabric/06_services/freqtrade/venv/bin/python'
        self.host='/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
        self.argv=[self.venv,'-B','-m','executor.freqtrade_native_supervisor','--supervise-fixed']
        self.exe=self.host;self.born=B.A.DONOR_PARENT[1]
        self.source=('PYTHONPATH='+B.A.RELEASES+'/'+B.A.EXECUTION_SOURCE).encode()
        tree=ast.parse(Path(B.A.__file__).read_text())
        fn=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='donor')
        body=[]
        for n in fn.body:
            if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='limits'for t in n.targets):break
            body.append(n)
        fn=copy.deepcopy(fn);fn.body=body+[ast.Return(value=ast.Constant(value=True))]
        module=ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[]))
        def need(ok,reason):
            if not ok:raise ValueError(reason)
        def proc(p):
            if p.name=='cmdline':return b'\0'.join(x.encode()for x in self.argv)+b'\0'
            if p.name=='environ':return self.source+b'\0'
            raise AssertionError('unexpected proc read')
        P=self.S(Path=Path,need=need,_unit=lambda u:{'ActiveState':'active','MainPID':str(B.A.DONOR_PARENT[0]),'ControlPID':'0','Restart':'no'},
                 _birth=lambda p:self.born,_proc_read=proc,NATIVE_CONFIG='synthetic-pinned-config',
                 protected=lambda *a,**k:b'{}',parse=lambda b:{'limits':{'host_python_entry':self.host,'python_entry':self.venv}})
        env={'P':P,'DONOR_PARENT':B.A.DONOR_PARENT,'RELEASES':B.A.RELEASES,'EXECUTION_SOURCE':B.A.EXECUTION_SOURCE,
             'os':self.S(readlink=lambda p:self.exe)}
        exec(compile(module,'<real donor identity prefix>','exec'),env)
        self.call=lambda:env['donor'](self.S(d={'native_config':{'synthetic':True}}))
    def test_observed_venv_argv_and_physical_executable_both_match(self):
        self.assertTrue(self.call())
    def test_same_physical_executable_does_not_authorize_another_argv(self):
        for argv in ([self.host,*self.argv[1:]],['/tmp/other-python',*self.argv[1:]],self.argv[:-1],
                     [self.venv,'-B','-m','other.module','--supervise-fixed']):
            with self.subTest(argv=argv):
                old=self.argv;self.argv=argv
                with self.assertRaisesRegex(ValueError,'warm_builder_original_parent_command'):self.call()
                self.argv=old
    def test_right_argv_does_not_authorize_another_or_deleted_executable(self):
        for exe in (self.venv,'/tmp/other-python',self.host+' (deleted)'):
            with self.subTest(exe=exe):
                self.exe=exe
                with self.assertRaisesRegex(ValueError,'warm_builder_original_parent_executable'):self.call()
    def test_birth_and_source_checks_are_still_required(self):
        self.born+=1
        with self.assertRaisesRegex(ValueError,'warm_builder_exact_old_parent'):self.call()
        self.born-=1;self.source=b'PYTHONPATH=/tmp/other-release'
        with self.assertRaisesRegex(ValueError,'warm_builder_original_parent_source'):self.call()

if __name__=='__main__':unittest.main(verbosity=2)
