"""Builder-only fixtures: no live state, network, model, or economic execution."""
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tracemalloc
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE/'candidate'))
import observer_knowledge_projection as k
import mission_live_facts as facts
from qf_knowledge_publication import contract as c
NOW=datetime(2026,9,14,3,0,tzinfo=timezone.utc)
MEASUREMENTS=[]

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

class Fixture(unittest.TestCase):
    def setUp(self):
        (HERE/'test-runtime').mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=HERE/'test-runtime')
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.out=self.root/k.OUTPUT_REL;self.out.mkdir(parents=True)
        self.program={'schema_version':'governed_research_program_v1','program_id':'bounded-fixture',
                      'owner_contract':k.MISSION,'sample_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
                      'research_only':True,'no_real_funds':True,'no_automatic_promotion':True,
                      'expires_at':(NOW+timedelta(days=1)).isoformat()}
        self.state={'schema_version':'governed_research_program_v1','task_owner':'observer_candidate_bridge',
                    'generated_at':NOW.isoformat(),'programs':[{'program_id':self.program['program_id'],
                    'status':'BUDGET_COMPLETE','evidence':{}}]}
        self.release={'worker_version':'1.1.23.118','package_hash':'a'*64,'source_hash':'b'*64}
        self.save()
        raw=(c.HEADER+json.dumps(k.base_meta(1))+' -->\n# Isolated fixture\n').encode()
        (self.out/'latest_handoff.md').write_bytes(raw)
        (self.out/'publication.json').write_bytes(k.json_bytes(k.make_manifest(raw)))

    def put(self,relative,value):
        p=self.root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(k.json_bytes(value))
    def save(self):
        path='11_packages/research_programs/storage-revision/program.json'
        self.put(path,self.program)
        self.put(k.REGISTRY_REL,{'schema_version':'governed_research_program_registry_v1',
                                'programs':[{'enabled':True,'path':path,'sha256':c.digest((self.root/path).read_bytes())}]})
        self.put(k.STATE_REL,self.state);self.put(k.RELEASE_REL,self.release)
    def project(self,now=NOW):return k.project_status(self.root,now)
    def commit(self,**kwargs):return k.commit_projection(self.out,self.project(),**kwargs)
    def large(self,size):
        self.state['programs'][0]['evidence']={'fixture-trial':{'sha256':'e'*64,
            'development_interpretation':{'fixture_only':'PRIVATE_SENTINEL'+'x'*size}}}
        self.put(k.STATE_REL,self.state)
    def coordination(self,change=None,raw=None,sha=None):
        data={'schema':'qf_coordination_v1','at':NOW.isoformat(),'mission':k.MISSION,
              'state':'NEGATIVE_RESULT_CORRECTED_PENDING_RESOURCE_DECISION',
              'corrected_reconciliation':'net = gross_filled - fees + funding',
              'withdrawn_inferences':['two losing arms prove no positive expectancy'],
              'preferred_successor':'DIRECTION_RULE_ATTRIBUTION_NOT_INDEPENDENT'}
        if change:data.update(change)
        body=raw if raw is not None else k.json_bytes(data)
        rel='knowledge-closure-fixture/coordination.json';base=self.root/'04_reports'/k.MISSION
        p=base/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
        self.put(str((base/'knowledge/delivery-checkpoint.json').relative_to(self.root)),
                 {'schema':'mission-knowledge-index/v1','mission':k.MISSION,
                  'entries':[{'role':'coordination','path':rel,'sha256':sha or c.digest(body),'recorded_at':NOW.isoformat()}]})

class Bounds(Fixture):
    def test_normal_single_state_parse_and_full_identity(self):
        original=k.parse_json;counts=[]
        def read(raw):
            value=original(raw)
            if value.get('task_owner')=='observer_candidate_bridge':counts.append(1)
            return value
        with patch.object(k,'parse_json',side_effect=read):p=self.project()
        self.assertEqual(len(counts),1)
        s=p['payload']['runtime_facts']['program_state_source']
        self.assertEqual(s['sha256'],c.digest((self.root/k.STATE_REL).read_bytes()))
        self.assertEqual(s['bytes'],(self.root/k.STATE_REL).stat().st_size)

    def test_large_reasonable_growth_no_truncation_bounded_output(self):
        for n in (6*1024*1024,12*1024*1024):
            with self.subTest(bytes=n):
                self.large(n);tracemalloc.start();started=time.monotonic()
                p=self.project();elapsed=time.monotonic()-started
                _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
                MEASUREMENTS.append({'fixture_payload_bytes':n,'peak_traced_bytes':peak,'seconds':elapsed})
                self.assertLess(peak,180*1024*1024);self.assertLess(elapsed,5)
                self.assertEqual(p['payload']['evidence_reference_count'],1)
                raw=k.render(p,2);self.assertLess(len(raw),65536)
                self.assertNotIn(b'PRIVATE_SENTINEL',raw)
                self.assertEqual(p['payload']['runtime_facts']['program_state_source']['sha256'],c.digest((self.root/k.STATE_REL).read_bytes()))

    def test_high_node_count_within_budget(self):
        self.state['programs'][0]['evidence']={'fixture':{'development_interpretation':{'cashflow_fixture':[{'v':i} for i in range(100000)]}}}
        self.put(k.STATE_REL,self.state);started=time.monotonic()
        tracemalloc.start();self.project();_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        elapsed=time.monotonic()-started
        MEASUREMENTS.append({'fixture':'100000_objects','peak_traced_bytes':peak,'seconds':elapsed})
        self.assertLess(peak,180*1024*1024);self.assertLess(elapsed,5)

    def test_node_budget_exhaustion_visible_not_partial(self):
        p=self.root/k.STATE_REL
        p.write_bytes(b'{"ignored":['+b'0,'*1000000+b'0]}')
        result=self.project()['payload']
        self.assertEqual(result['program_state_status'],'CACHE_INPUT_INVALID')
        self.assertEqual(result['runtime_facts']['program_state_source']['status'],'PROGRAM_STATE_STRUCTURE_LIMIT')
        self.assertIsNone(result['evidence_reference_count'])

    def test_cap_exact_and_plus_one_are_distinct(self):
        p=self.root/k.STATE_REL;raw=p.read_bytes()
        p.write_bytes(raw+b' '*(k.PROGRAM_STATE_LIMIT-len(raw)))
        self.assertEqual(self.project()['payload']['runtime_facts']['program_state_source']['bytes'],k.PROGRAM_STATE_LIMIT)
        with p.open('ab') as f:f.write(b' ')
        before=(self.out/'publication.json').read_bytes()
        with self.assertRaisesRegex(c.ContractError,'^PROGRAM_STATE_TOO_LARGE$'):self.commit()
        self.assertEqual(before,(self.out/'publication.json').read_bytes())

    def test_unrelated_small_input_limit_unchanged(self):
        p=self.root/k.REGISTRY_REL;p.write_bytes(p.read_bytes()+b' '*65536)
        with self.assertRaisesRegex(c.ContractError,'NON_BOUNDED_REGULAR_INPUT'):self.project()

    def test_malformed_duplicate_nonfinite_depth_and_missing_not_fresh(self):
        p=self.root/k.STATE_REL
        cases=[(b'{','INVALID_JSON'),(b'{"a":1,"a":2}','DUPLICATE_JSON_KEY'),
               (b'{"a":NaN}','NON_FINITE_JSON'),(b'[]','JSON_OBJECT_REQUIRED'),
               (b'{"a":'+b'['*70+b'0'+b']'*70+b'}','PROGRAM_STATE_STRUCTURE_LIMIT')]
        for raw,code in cases:
            p.write_bytes(raw);result=self.project()['payload']
            self.assertTrue(result['program_state_stale'])
            self.assertEqual(result['program_state_status'],'CACHE_INPUT_INVALID')
            self.assertEqual(result['runtime_facts']['program_state_source']['status'],code)
            self.assertIsNone(result['selector_source_generated_at'])
        p.unlink();result=self.project()['payload']
        self.assertEqual(result['program_state_status'],'MISSING_PROGRAM_STATE')
        self.assertIsNone(result['runtime_facts']['program_state_source']['sha256'])

    def test_future_stale_and_re_read_never_retime_source(self):
        for stamp,status in ((NOW-timedelta(hours=2),'BUDGET_COMPLETE'),(NOW+timedelta(hours=2),'CACHE_RECORD_INVALID')):
            self.state['generated_at']=stamp.isoformat();self.save()
            result=self.project()['payload'];self.assertTrue(result['program_state_stale'])
            self.assertEqual(result['program_state_status'],status)
            if status=='BUDGET_COMPLETE':self.assertEqual(result['selector_source_generated_at'],stamp.isoformat())

    def test_evidence_count_exact_1000_no_silent_truncation(self):
        self.state['programs'][0]['evidence']={str(i):{'opaque':True} for i in range(1000)}
        self.save();self.assertEqual(self.project()['payload']['evidence_reference_count'],1000)
        self.state['programs'][0]['evidence']['1000']={};self.save()
        self.assertEqual(self.project()['payload']['program_state_status'],'CACHE_RECORD_INVALID')

    def test_concurrent_replacement_inplace_and_missing_creation(self):
        for mode in ('replace','inplace','create','samebytes'):
            self.save();p=self.root/k.STATE_REL
            if mode=='create':p.unlink()
            original=facts.collect
            def changed(*args,**kwargs):
                value=original(*args,**kwargs)
                if mode in ('replace','samebytes'):
                    q=p.with_suffix('.swap');q.write_bytes(p.read_bytes() if mode=='samebytes' else b'{}');q.replace(p)
                elif mode=='inplace':p.write_bytes(b'{}')
                else:p.write_bytes(b'{}')
                return value
            with patch.object(facts,'collect',side_effect=changed):
                with self.assertRaisesRegex(c.ContractError,'INPUT_CHANGED_DURING_PROJECTION'):self.commit()
            self.assertEqual(json.loads((self.out/'publication.json').read_bytes())['revision'],1)

    def test_fifo_symlink_rejected_without_blocking(self):
        p=self.root/k.STATE_REL;p.unlink();os.mkfifo(p)
        with self.assertRaisesRegex(c.ContractError,'PROGRAM_STATE_NOT_REGULAR'):self.project()
        p.unlink();p.symlink_to(self.root/k.RELEASE_REL)
        with self.assertRaisesRegex(c.ContractError,'PROGRAM_STATE_NON_REGULAR_PATH'):self.project()

class Semantics(Fixture):
    def test_current_coordination_without_numbers_hardcoded(self):
        self.coordination();p=self.project();v=p['payload']['runtime_facts']
        self.assertEqual(v['current_coordination']['status'],'HASH_BOUND_ATTRIBUTED_CLAIMS')
        rendered=k.render(p,2).decode()
        self.assertIn('net = gross_filled - fees + funding',rendered)
        self.assertIn('not independently recomputed cashflow',rendered)
        self.assertIn('separate identity',rendered)
        self.assertEqual(v['acceptance']['status'],'UNKNOWN')
        self.assertEqual(v['next_research'],'GOVERNANCE_RECEIPT_NOT_PROVEN_NO_AUTOMATIC_REFILL')

    def test_actual_c1_safe_contract_is_consumed(self):
        capture=json.loads((HERE/'coordination-20260913T193747197592Z.json').read_text())
        data=json.loads(capture['coordination']['text']);data['at']=NOW.isoformat()
        self.coordination(change=data);view=self.project()['payload']['runtime_facts']['current_coordination']
        self.assertEqual(view['claims']['corrected_reconciliation'],data['corrected_reconciliation'])
        self.assertEqual(view['claims']['withdrawn_inferences'],data['withdrawn_inferences'])

    def test_hash_wrong_identity_future_malformed_and_unknown_scope(self):
        for kwargs,expected in (({'sha':'0'*64},'MISSING_OR_UNVERIFIED'),
                                ({'change':{'mission':'other'}},'UNSUPPORTED_OR_INVALID_CONTRACT'),
                                ({'change':{'at':(NOW+timedelta(hours=1)).isoformat()}},'SOURCE_TIME_IN_FUTURE'),
                                ({'raw':b'{broken'},'MALFORMED_COORDINATION'),
                                ({'change':{'schema':'other'}},'UNSUPPORTED_OR_INVALID_CONTRACT')):
            self.coordination(**kwargs);v=self.project()['payload']['runtime_facts']['current_coordination']
            self.assertEqual(v['status'],expected);self.assertEqual(v['claims'],{})

    def test_no_silent_text_truncation_or_field_exfiltration(self):
        self.coordination(change={'state':'x'*1001,'protected_outcome':'SECRET_SENTINEL'})
        p=self.project();self.assertEqual(p['payload']['runtime_facts']['current_coordination']['status'],'FIELD_CONTRACT_GAP')
        self.assertNotIn(b'SECRET_SENTINEL',k.render(p,2))

    def test_same_content_stale_transition_and_replay(self):
        self.coordination();a=self.project();self.assertEqual(a,self.project())
        later=self.project(NOW+timedelta(hours=2))
        self.assertEqual(later['payload']['runtime_facts']['current_coordination']['freshness'],'STALE')
        self.assertEqual(later['payload']['runtime_facts']['current_coordination']['source_generated_at'],NOW.isoformat())

class PublicationRecovery(Fixture):
    def test_clock_only_producer_rewrite_preserves_exact_published_provenance(self):
        self.large(70000);first=self.commit()
        before=(self.out/'latest_handoff.md').read_bytes()
        manifest=(self.out/'publication.json').read_bytes()
        old_hash=c.digest((self.root/k.STATE_REL).read_bytes())
        self.state['generated_at']=(NOW+timedelta(minutes=5)).isoformat();self.save()
        later=self.project(NOW+timedelta(minutes=5))
        self.assertNotEqual(later['payload']['runtime_facts']['program_state_source']['sha256'],old_hash)
        result=k.commit_projection(self.out,later)
        self.assertEqual(result['status'],'DEDUP_NOOP');self.assertEqual(result['revision'],first['revision'])
        self.assertEqual((self.out/'latest_handoff.md').read_bytes(),before)
        self.assertEqual((self.out/'publication.json').read_bytes(),manifest)
        self.assertIn(old_hash.encode(),before)
        self.state['programs'][0]['status']='READY';self.save()
        result=k.commit_projection(self.out,self.project(NOW+timedelta(minutes=5)))
        self.assertEqual(result['status'],'UPDATED')
        self.assertIn(c.digest((self.root/k.STATE_REL).read_bytes()).encode(),(self.out/'latest_handoff.md').read_bytes())

    def test_dedup_still_rejects_coordinated_body_manifest_edit(self):
        self.commit();p=self.out/'latest_handoff.md';content=p.read_bytes()+b'\nNOT_FROM_MANAGED_RENDERER\n'
        p.write_bytes(content);(self.out/'publication.json').write_bytes(k.json_bytes(k.make_manifest(content)))
        with self.assertRaisesRegex(c.ContractError,'MANAGED_HANDOFF_CONTENT_CONFLICT'):self.commit()

    def test_fault_each_boundary_recovers_without_duplicate_revision(self):
        for stage in ('after_journal','after_document','after_manifest','before_journal_remove'):
            def fail(at):
                if at==stage:raise RuntimeError('fixture_crash')
            self.state['programs'][0]['status']='READY' if stage in ('after_journal','after_manifest') else 'BUDGET_COMPLETE'
            self.save()
            with self.assertRaisesRegex(RuntimeError,'fixture_crash'):self.commit(fault=fail)
            result=self.commit();self.assertTrue(result['recovered_transaction'])
            self.assertEqual(self.commit()['status'],'DEDUP_NOOP')

    def test_legacy_pending_recovery_and_exact_renderer_compatibility(self):
        old=load('old_projection',HERE/'preimage/observer_knowledge_projection.py')
        oldfacts=load('old_facts',HERE/'preimage/mission_live_facts.py')
        with patch.dict(sys.modules,{'mission_live_facts':oldfacts}):
            p=old.project_status(self.root,NOW);raw=old.render(p,2)
            def fail(at):
                if at=='after_document':raise RuntimeError('crash')
            with self.assertRaises(RuntimeError):old.commit_projection(self.out,p,fail)
        self.assertEqual(raw,k.render(p,2))
        self.assertTrue(self.commit()['recovered_transaction'])
        self.assertEqual(self.commit()['status'],'DEDUP_NOOP')

    def test_functional_exact_bytes_rollback(self):
        runtime=self.root/'isolated-runtime';runtime.mkdir()
        shutil.copytree(HERE/'candidate',runtime,dirs_exist_ok=True)
        script='import json,sys; from pathlib import Path; import observer_knowledge_projection as p; from datetime import datetime; v=p.project_status(Path(sys.argv[1]),datetime.fromisoformat(sys.argv[2])); print(json.dumps({"status":v["payload"]["program_state_status"],"count":v["payload"]["evidence_reference_count"]}))'
        def run():
            return subprocess.run([sys.executable,'-B','-c',script,str(self.root),NOW.isoformat()],cwd=runtime,capture_output=True,text=True,timeout=8)
        self.large(6*1024*1024);r=run();self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout)['count'],1)
        for name in ('observer_knowledge_projection.py','mission_live_facts.py'):
            shutil.copyfile(HERE/'preimage'/name,runtime/name)
            self.assertEqual((runtime/name).read_bytes(),(HERE/'preimage'/name).read_bytes())
        restored=run();self.assertNotEqual(restored.returncode,0)
        self.assertIn('NON_BOUNDED_REGULAR_INPUT',restored.stderr)
        self.state['programs'][0]['evidence']={};self.save()
        restored=run();self.assertEqual(restored.returncode,0,restored.stderr)
        self.assertEqual(json.loads(restored.stdout),{'status':'BUDGET_COMPLETE','count':0})
        MEASUREMENTS.append({'rollback':'EXACT_TWO_PREIMAGE_BYTES_LARGE_KNOWN_FAILURE_NORMAL_BEHAVIOR_RESTORED'})

# Execute the retained 17 historical facts tests against these new modules.
prior=load('retained_live_facts_tests',HERE/'test_dependencies/test_live_facts.py')
prior.facts=facts;prior.projection=k
class RetainedFacts(prior.LiveFactsTests):
    def setUp(self):
        factory=tempfile.TemporaryDirectory
        with patch.object(prior.tempfile,'TemporaryDirectory',side_effect=lambda:factory(dir=HERE/'test-runtime')):
            super().setUp()

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    receipt={'classification':'BUILDER_TESTS_NOT_INDEPENDENT_ACCEPTANCE','tests_run':result.testsRun,
             'failures':len(result.failures),'errors':len(result.errors),'success':result.wasSuccessful(),
             'measurements':MEASUREMENTS,'output':stream.getvalue(),'Hub_writes':0,'economic_executions':0}
    path=HERE/('test-results-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('x') as f:json.dump(receipt,f,indent=2)
    print(stream.getvalue());print(json.dumps({'receipt':str(path),**{k:v for k,v in receipt.items() if k!='output'}}))
    sys.exit(not result.wasSuccessful())
