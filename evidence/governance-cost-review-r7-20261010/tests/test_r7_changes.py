"""Affected-source/control doubles and bounded benign children only; zero Provider."""
import copy,hashlib,json,os,pathlib,sys,tempfile,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'runtime'),str(HERE)]
import task_authority as a,shared_peak_send as g,cost_review_scope as r,consumer_capture as cap
from test_cost_review import Review
from state_fixture import put

class Scoped(Review):
    def choose(self,stage='cost-cashflow-review-r7',profile='THINKING_LOW_V1'):
        self.stage=stage;self.scope['schema']='qf_cost_affected_source_independent_review_scope_v3'
        self.scope['review_stage']=stage;self.scope['reasoning_profile']=profile
        self.scope['acceptance_targets']=[x for x in self.scope['acceptance_targets'] if x['role'] in a.NEW_REVIEW_ROLES[stage]]
        pins=r.selected_sources(self.scope)
        self.scope['modules']={n:put(self.d,n,(HERE/'sources'/n).read_bytes(),True) for n in pins}
        for target in self.scope['acceptance_targets']:
            role=target['role'];criteria=a.strict(a.ref(self.d,target['criteria']));criteria['reviewed_source_hashes']=pins
            target['criteria']=put(self.d,role+'.criteria.fixture',criteria)
            manifest=a.strict(a.ref(self.d,target['manifest']));controls=manifest['affected_source_review_controls']
            controls['criteria_sha256']=target['criteria']['sha256'];controls['reviewed_source_hashes']=pins
            if role!='historical-cashflow-replay':
                epoch=manifest['consumer_migration_scope'];key='source_pins' if role=='historical-parent-source-epoch' else 'replacement_source_pins'
                old=epoch[key];del old[next(k for k in old if k.startswith('synthetic-'))];old.update(r.DEPENDENCY_SOURCES)
            target['manifest']=put(self.d,role+'.manifest.fixture',manifest)
            attest=a.strict(a.ref(self.d,target['judge_runtime_attestation']));attest['source_hashes']=pins;attest['manifest_sha256']=target['manifest']['sha256']
            target['judge_runtime_attestation']=put(self.d,role+'.attestation.fixture',attest)
        permission=a.strict(a.ref(self.d,self.scope['reviewer_permission']));permission['target_manifest_sha256s']={x['role']:x['manifest']['sha256'] for x in self.scope['acceptance_targets']}
        verifier=a.strict(a.ref(self.d,permission['original_consumer_verification']));verifier['target_manifest_sha256s']=permission['target_manifest_sha256s'];verifier['source_hashes']=pins
        for output,key in [('criteria_sha256s','criteria'),('runtime_attestation_sha256s','judge_runtime_attestation')]:verifier[output]={x['role']:x[key]['sha256'] for x in self.scope['acceptance_targets']}
        permission['original_consumer_verification']=put(self.d,'verification.fixture',verifier)
        self.scope['reviewer_permission']=put(self.d,'permission.fixture',permission)
        self.scope_ref=put(self.d,'scope-r7.fixture',self.scope)
    def new_guard(self):
        request=r.prepared_request(self.d,self.stage)
        binding={'schema':'main_governance_qualification_shared_cap100_v1','authorization_scope':'QUALIFIED_COMPLETE_TASK_NEXT_STAGE_ONLY',
            'receiver_task_id':a.RECEIVER,'currency':'CNY','provider':'deepseek','model':'deepseek-flash','main_verdict':'VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE',
            'automatic_retry':False,'auto_recovery':0,'concurrency':1,'request_sha256':r.h(request),'registration_sha256':self.r['raw_sha256'],
            'runtime':self.v['governance_source_qualification'],'resource_binding':self.v['resource_binding'],'final_wire_sha256':None}
        b=put(self.d,self.stage+'.qualification.json',binding)
        value={'schema':'qf_explicit_next_stage_financial_v1','complete_task_id':a.COMPLETE_TASK,'receiver_task_id':a.RECEIVER,'owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'journal_sha256':self.l.rows()[-1]['sha256'],'stage':self.stage,'request_sha256':r.h(request),
            'actor':'Hermes','max_potential_provider_requests':2,'local_concurrency':1,'physical_sends_max':1,'timeout_seconds':300,
            'automatic_retry':False,'qualification':b,'resource_binding':self.v['resource_binding']}
        ref=put(self.d,'stage-r7.fixture',value);guard=g.BudgetGuard(self.d,request,a.ref(self.d,b),continuation_ref=ref);guard.policy_check=lambda:None
        return guard
    def test_cash_scope_actual_bodies_only(self):
        self.choose();scope,bodies,raw=r.load_scope(self.d,self.scope_ref);request=r.build_request(scope,bodies,raw)
        self.assertEqual(set(scope['modules']),{'qf_research_cashflow.py','qf_native_execution_contract.py'})
        for name in ('research_development_publication.py','research_material_projection.py','research_development_supply.parent-r4.py'):
            self.assertNotIn(('FIXED_SOURCE '+name+' SHA256').encode(),request)
        self.assertEqual(len(r.selected_sources(scope)),2)
    def test_parent_alias_and_dependency_bound(self):
        self.choose('cost-parent-review-r7');scope,bodies,raw=r.load_scope(self.d,self.scope_ref)
        self.assertEqual(scope['modules']['research_development_supply.parent-r4.py']['sha256'],r.SOURCES['research_development_supply.parent-r4.py'])
        self.assertNotIn('research_development_supply.py',scope['modules']);self.assertIn('research_development_supply_contract.py',scope['modules'])
    def test_parent_current_supply_substitution_reject(self):
        self.choose('cost-parent-review-r7');self.scope['modules']['research_development_supply.parent-r4.py']=put(self.d,'fake-current.fixture',(HERE/'sources/research_development_supply.py').read_bytes(),True)
        self.scope_ref=put(self.d,'scope-r7.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_source_pin'):r.load_scope(self.d,self.scope_ref)
    def test_wrong_stage_role_and_extra_first_reject(self):
        self.choose();self.scope['acceptance_targets'].append({'role':'first-initial-transport'})
        with self.assertRaisesRegex(ValueError,'review_exact_stage_roles'):r.selected_sources(self.scope)
    def test_subset_decision_cannot_accept_unreviewed_sources(self):
        self.choose();scope,_,raw=r.load_scope(self.d,self.scope_ref)
        v={'schema':'qf_cost_independent_review_decision_v2','scope_sha256':r.h(raw),'active_root_sha256':scope['active_root_sha256'],
            'source_hashes':r.selected_sources(scope),'decision':'ACCEPTED',**{k:{'status':'PASS','findings':[]} for k in ['p0','p1','p2']}}
        self.assertEqual(r.validate_decision(json.dumps(v).encode(),scope,raw)['decision'],'ACCEPTED')
        v['source_hashes']=r.SOURCES
        with self.assertRaisesRegex(ValueError,'review_decision_identity'):r.validate_decision(json.dumps(v).encode(),scope,raw)
    def test_all_control_consumers_reject_old_seven_binding(self):
        self.choose();target=self.scope['acceptance_targets'][0];criteria=a.strict(a.ref(self.d,target['criteria']));criteria['reviewed_source_hashes']=r.SOURCES
        target['criteria']=put(self.d,'bad-criteria.fixture',criteria);self.scope_ref=put(self.d,'scope-r7.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_current_criteria_scope'):r.load_scope(self.d,self.scope_ref)
    def test_same_cap_new_stage_once_low_and_no_refund(self):
        self.reserve();self.l.physical('governance','1'*64);self.l.terminal('governance','UNKNOWN',local_sdk_closed=True)
        before=copy.deepcopy(self.l.rows());self.choose();r.prepare(self.d,self.scope_ref);guard=self.new_guard();guard.start_execution()
        self.assertEqual(self.l.rows()[:len(before)],before)
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND+a.REVIEW_SEND)
        self.assertEqual(guard.reasoning_profile,'THINKING_LOW_V1')
        guard.reserve(self.wire_request(guard,max_tokens=16384,thinking={'type':'enabled'},reasoning_effort='low'))
        with self.assertRaisesRegex(RuntimeError,'second_send'):guard.reserve(self.wire_request(guard,max_tokens=16384,thinking={'type':'enabled'},reasoning_effort='low'))
    def test_new_review_cannot_reserve_without_continuation(self):
        for stage in a.NEW_REVIEW_ROLES:
            with self.assertRaisesRegex(ValueError,'review_requires_fixed_continuation'):self.l.reserve_session(stage,'1'*64,'Hermes')
    def test_unknown_or_none_thinking_no_hidden_fallback(self):
        self.choose();self.scope['reasoning_profile']='none'
        with self.assertRaisesRegex(ValueError,'review_reasoning_profile'):r.selected_sources(self.scope)
    def test_legacy_scope_binding_unchanged(self):
        self.assertEqual(r.selected_sources(self.scope),r.SOURCES)
        self.prepare();self.assertEqual(r.prepared_request(self.d),r.build_request(*r.load_scope(self.d,self.scope_ref)))
    def recovery_fixture(self):
        self.choose();r.prepare(self.d,self.scope_ref);guard=self.new_guard();guard.start_execution()
        guard.reserve(self.wire_request(guard,max_tokens=16384,thinking={'type':'enabled'},reasoning_effort='low'))
        self.l.terminal(self.stage,'HELD',local_sdk_closed=True,provider_terminal_observed=True)
        scope,_,raw=r.load_scope(self.d,self.scope_ref)
        decision={'schema':'qf_cost_independent_review_decision_v2','scope_sha256':r.h(raw),'active_root_sha256':scope['active_root_sha256'],
            'source_hashes':r.selected_sources(scope),'decision':'ACCEPTED',**{k:{'status':'PASS','findings':[]} for k in ['p0','p1','p2']}}
        attempt=self.d/self.stage;native=put(attempt,'execution-native-result.private.json',{'synthetic_only':True,'final_response':json.dumps(decision)})
        put(attempt,'execution-terminal-cap100.json',{'local_sdk_closed':True,'native_result_sha256':native['sha256']})
        put(attempt,'review-consumption-intent.json',{'old_synthetic_failed_intent':True})
        root=self.d/'synthetic-root';(root/'14_ledgers').mkdir(parents=True);(root/'15_hub_acceptance').mkdir()
        acceptance=put(root/'15_hub_acceptance','original.synthetic.json',{'synthetic_signature_parser_fixture_not_accepted':True})
        t=scope['acceptance_targets'][0]
        row={'delivery_identity':'SYNTHETIC_NO_REAL_ACCEPTANCE','acceptance_evidence_path':str(root/'15_hub_acceptance/original.synthetic.json'),
            'acceptance_evidence_sha256':acceptance['sha256'],'manifest_sha256':t['manifest']['sha256'],'active_root_sha256':scope['active_root_sha256'],
            'canonical_decision':'ACCEPTED','canonical_accepted':True,'status':'CANONICAL_ACCEPTED','source':'signed_hub_acceptance_v3'}
        state=root/'14_ledgers/canonical_delivery_registry_state.json';put(state.parent,state.name,{'active_root_sha256':scope['active_root_sha256'],'canonical_accepted':[row]})
        return root,state,attempt
    def test_readonly_recovery_no_sign_refresh_or_risk_refund(self):
        root,state,attempt=self.recovery_fixture();before=self.l.path.read_bytes();intent=(attempt/'review-consumption-intent.json').read_bytes()
        with patch.object(r,'ROOT',root),patch.object(r,'consumer_paths',return_value={}),patch.object(g,'terminal_qualified',return_value=True),patch.object(g,'read_provider_observation',return_value={'synthetic_only':True}),patch.object(r,'run_original',side_effect=AssertionError('NO_SIGN_OR_REFRESH')):
            first=r.recover_readonly(self.d,self.stage);second=r.recover_readonly(self.d,self.stage)
        self.assertTrue(first['all_current_targets_consumed']);self.assertEqual(first,second)
        self.assertEqual(first['signer_calls'],0);self.assertEqual(self.l.path.read_bytes(),before);self.assertEqual((attempt/'review-consumption-intent.json').read_bytes(),intent)
    def test_partial_or_unconsumed_acceptance_held_no_resign(self):
        root,state,attempt=self.recovery_fixture();v=json.loads(state.read_text());v['canonical_accepted']=[];put(state.parent,state.name,v)
        with patch.object(r,'ROOT',root),patch.object(r,'consumer_paths',return_value={}),patch.object(g,'terminal_qualified',return_value=True),patch.object(g,'read_provider_observation',return_value={'synthetic_only':True}),patch.object(r,'run_original',side_effect=AssertionError('NO_SIGN_OR_REFRESH')):
            result=r.recover_readonly(self.d,self.stage)
        self.assertEqual(result['status'],'HELD_PARTIAL_OR_UNCONSUMED_ORIGINAL_ACCEPTANCE');self.assertFalse(result['all_current_targets_consumed'])
    def test_recovery_registry_drift_after_acceptance_read_rejected(self):
        root,state,attempt=self.recovery_fixture();original=r.original_record;changed=False
        def read(path,parent,*args):
            nonlocal changed
            raw=original(path,parent,*args)
            if parent.name=='15_hub_acceptance' and not changed:
                state.write_bytes(state.read_bytes()+b'\n');changed=True
            return raw
        with patch.object(r,'ROOT',root),patch.object(r,'consumer_paths',return_value={}),patch.object(g,'terminal_qualified',return_value=True),patch.object(g,'read_provider_observation',return_value={'synthetic_only':True}),patch.object(r,'original_record',read):
            with self.assertRaisesRegex(ValueError,'review_recovery_registry_drift'):r.recover_readonly(self.d,self.stage)
    def test_recovery_ambiguous_registry_duplicate_rejected(self):
        root,state,attempt=self.recovery_fixture();v=json.loads(state.read_text());v['canonical_accepted']*=2;put(state.parent,state.name,v)
        with patch.object(r,'ROOT',root),patch.object(r,'consumer_paths',return_value={}),patch.object(g,'terminal_qualified',return_value=True),patch.object(g,'read_provider_observation',return_value={'synthetic_only':True}):
            with self.assertRaisesRegex(ValueError,'review_recovery_ambiguous_acceptance'):r.recover_readonly(self.d,self.stage)

class Wire(unittest.TestCase):
    def body(self,**fields):
        return json.dumps({'model':'deepseek-flash','messages':[{'role':'system','content':'synthetic'},{'role':'user','content':'fixed'}],
            'max_tokens':16384,'tools':[],'stream':False,**fields}).encode()
    def test_low_matches_actual_explicit_wire_only(self):
        g.wire(self.body(thinking={'type':'enabled'},reasoning_effort='low'),'fixed',16384,131072,'THINKING_LOW_V1')
        for fields in ({},{'reasoning_effort':'high','thinking':{'type':'enabled'}},{'reasoning_effort':'none','thinking':{'type':'enabled'}},{'thinking':{'type':'disabled'}}):
            with self.assertRaisesRegex(RuntimeError,'reasoning_profile'):g.wire(self.body(**fields),'fixed',16384,131072,'THINKING_LOW_V1')
    def test_disabled_requires_explicit_disabled_no_effort(self):
        g.wire(self.body(thinking={'type':'disabled'}),'fixed',16384,131072,'THINKING_DISABLED_V1')
        for fields in ({},{'thinking':{'type':'enabled'}},{'thinking':{'type':'disabled'},'reasoning_effort':'none'}):
            with self.assertRaisesRegex(RuntimeError,'reasoning_profile'):g.wire(self.body(**fields),'fixed',16384,131072,'THINKING_DISABLED_V1')

class Capture(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.d=pathlib.Path(self.tmp.name);self.d.chmod(0o700)
    def tearDown(self):self.tmp.cleanup()
    def call(self,code,name='c',limit=32,timeout=2):
        return cap.capture([sys.executable,'-I','-B','-c',code],self.d,name,cwd=self.d,stdout_limit=limit,stderr_limit=32,timeout=timeout)
    def test_boundary_and_bplusone_originals_preserved(self):
        v=self.call('import sys;sys.stdout.write("x"*32)');self.assertTrue(v['capture_complete']);self.assertEqual(v['outputs']['stdout']['captured_bytes'],32)
        with self.assertRaisesRegex(ValueError,'consumer_output_bound'):self.call('import sys;sys.stdout.write("x"*33)',name='over')
        t=json.loads((self.d/'over.terminal.json').read_text());self.assertEqual(t['status'],'UNKNOWN_SIDE_EFFECTS');self.assertFalse(t['capture_complete'])
        self.assertEqual((self.d/'over.stdout.private').read_bytes(),b'x'*33)
    def test_registry_two_mib_actual_boundary(self):
        v=self.call('import sys;sys.stdout.buffer.write(b"x"*2097152)',limit=2097152)
        self.assertTrue(v['capture_complete']);self.assertEqual(v['outputs']['stdout']['captured_bytes'],2097152)
        with self.assertRaisesRegex(ValueError,'consumer_output_bound'):self.call('import sys;sys.stdout.buffer.write(b"x"*2097153)',name='over',limit=2097152)
    def test_late_bound_after_synthetic_effect_not_retry(self):
        code='from pathlib import Path;import sys;Path("effect.synthetic").write_text("already_written");sys.stdout.write("x"*33)'
        with self.assertRaises(ValueError):self.call(code)
        self.assertEqual((self.d/'effect.synthetic').read_text(),'already_written')
        with self.assertRaises(FileExistsError):self.call(code)
    def test_timeout_is_unknown_not_empty_complete(self):
        with self.assertRaises(TimeoutError):self.call('import time;time.sleep(2)',timeout=.02)
        v=json.loads((self.d/'c.terminal.json').read_text());self.assertFalse(v['capture_complete']);self.assertEqual(v['reason'],'TIMEOUT')
        self.assertTrue(v['local_process_exit_observed']);self.assertIsNone(v['tree_exit_confirmed'])
    def test_private_record_boundary_before_side_effects(self):
        p=self.d/'registry.synthetic';p.write_bytes(b'x'*32)
        self.assertEqual(r.original_record(p,self.d,32),b'x'*32)
        p.write_bytes(b'x'*33)
        with self.assertRaisesRegex(ValueError,'review_authority_record_identity'):r.original_record(p,self.d,32)
    def test_capture_fsync_failure_unknown_even_after_exit(self):
        import errno
        original=cap.os.fsync;calls=0
        def fail_stdout(fd):
            nonlocal calls
            calls+=1
            if calls==3:raise OSError(errno.EIO,'SYNTHETIC_FSYNC_FAILURE')
            return original(fd)
        with patch.object(cap.os,'fsync',fail_stdout):
            v=self.call('print("synthetic")')
        self.assertEqual(v['status'],'UNKNOWN_SIDE_EFFECTS');self.assertFalse(v['capture_complete'])
        self.assertTrue(v['consumer_side_effects_unknown']);self.assertIn('OSError',v['secondary_failures'])
    def test_first_cancel_survives_cleanup_second_cancel(self):
        from types import SimpleNamespace
        first=KeyboardInterrupt('SYNTHETIC_FIRST');second=SystemExit(73)
        pipe=SimpleNamespace(fileno=lambda:999,close=lambda:None)
        proc=SimpleNamespace(stdout=pipe,stderr=pipe,pid=999999,poll=lambda:None,wait=lambda **_:None)
        class Selection:
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def register(self,*_):pass
            def get_map(self):return {'synthetic':True}
            def select(self,*_):raise first
        with patch.object(cap.subprocess,'Popen',return_value=proc) as spawn,patch.object(cap.selectors,'DefaultSelector',Selection),patch.object(cap.os,'set_blocking',return_value=None),patch.object(cap.os,'killpg',side_effect=second):
            try:self.call('SYNTHETIC_NOT_EXECUTED')
            except BaseException as exc:self.assertIs(exc,first)
            else:self.fail('first cancellation not rethrown')
        spawn.assert_called_once();v=json.loads((self.d/'c.terminal.json').read_text());self.assertEqual(v['exception_type'],'KeyboardInterrupt');self.assertIn('SystemExit',v['secondary_failures'])

def load_tests(loader,tests,pattern):
    # No whole old-suite discovery. Review is a synthetic fixture builder only.
    return unittest.TestSuite(loader.loadTestsFromNames([name],klass) for klass in (Scoped,Wire,Capture)
        for name,value in klass.__dict__.items() if name.startswith('test_') and callable(value))
if __name__=='__main__':unittest.main(verbosity=2)
