"""Synthetic existing-claim recovery; genuine pinned capture collect/finalize.

Admission/resource/invocation projection boundaries are explicitly doubled to
reach the post-claim state machine. No valid permission, signature, grant or
accounting is constructed. A real ordinary-directory guard would reject ROOT.
No reserve/execute/submit/alive probe is permitted. All files are temporary.
"""
import ast
import copy
import hashlib
import importlib.util
import json
import os
import signal
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
R4=Path(os.environ.get('QF_INTAKE_R4','/workspace/engineering-review-intake-r4'))
CAPTURE=Path(os.environ.get('QF_INTAKE_CAPTURE','/workspace/engineering-review-receiver-r1/inspection/native_run.py'))
R4_SHA='0f487bcab4fe22dcce5b6f63b77b7053b921249adf927e9e57405cfc67eed6ff'
CAPTURE_SHA='7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
OUTCOMES=[]

def forbidden(*a,**kw):raise AssertionError('NO_PROCESS_NETWORK_NATIVE_OR_RESOURCE_START')
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class Fixture:
    def __init__(self,root,source=None,phase='UNKNOWN'):
        self.root=Path(root);self.R=load(source or HERE/'candidate/engineering_review_receiver.py','_isolated_collect_receiver')
        self.counts={k:0 for k in ('resource_reserve','capture_reserve','capture_execute','submit','submission_window','alive','collect','registry_result_read')}
        self.recovering=[]
        assert hashlib.sha256(CAPTURE.read_bytes()).hexdigest()==CAPTURE_SHA
        cp=self.root/self.R.CAPTURE_PATH;cp.parent.mkdir(parents=True);cp.write_bytes(CAPTURE.read_bytes())
        self.capture=load(cp,'_fixture_original_capture')
        def deny(name):
            def action(*a,**kw):self.counts[name]+=1;forbidden()
            return action
        self.guard=types.SimpleNamespace(reserve=deny('resource_reserve'))
        def refresh():self.counts['registry_result_read']+=1;return {'canonical_accepted':[]}
        self.registry=types.SimpleNamespace(refresh=refresh)
        target=self.ref('04_reports/SYNTHETIC-NOT-AUTHORIZED/target.json',b'SYNTHETIC offline target')
        admission=self.ref('04_reports/SYNTHETIC-NOT-AUTHORIZED/admission.json',b'SYNTHETIC NOT A PERMISSION OR GRANT')
        prompt=self.ref('04_reports/SYNTHETIC-NOT-AUTHORIZED/request.txt',b'SYNTHETIC never submitted')
        self.request={'task_id':'SYNTHETIC-offline','source_id':'SYNTHETIC-offline','target_manifest':target,
                      'permission_manifest':admission,'permission_acceptance':None,'prompt':prompt}
        self.limits={'max_bytes':4096,'max_line':1024,'max_events':10,'timeout':1,'grace':0.1,'input_timeout':0.1,'memory_mib':128}
        self.native={'revision_ref':{'path':'04_reports/SYNTHETIC-NOT-A-RESOURCE/revision.json','sha256':'0'*64}}
        cli=['/SYNTHETIC-NATIVE-NEVER-EXECUTED','chat']
        argv=['run','--state-dir',str(self.root/'04_reports/SYNTHETIC-NOT-AUTHORIZED/capture'),
              '--task-id','SYNTHETIC-task','--source-id','SYNTHETIC-source','--run-id','SYNTHETIC-review',
              '--attempt-id','SYNTHETIC-existing-attempt','--authorization-ref','SYNTHETIC-NOT-AUTHORIZATION']
        for k,v in self.limits.items():argv+=['--'+k.replace('_','-'),str(v)]
        argv+=['--']+cli
        self.args=self.capture.arguments(argv)
        self.command=['SYNTHETIC-ORIGINAL-SUBMISSION-NOT-USED']
        self.invocation={'SYNTHETIC_OFFLINE':True,'revision':self.native['revision_ref'],'purpose':'qualification'}
        self.permission={'limits':self.limits}
        def admission_boundary(root,request,reg,now,recovering=False):
            self.recovering.append(recovering)
            assert recovering is True  # Existing claims only; never fixture start authorization.
            return self.permission,b'',{'canonical_accepted':[]}
        self.R.authorize=admission_boundary
        self.R.native_resource=lambda *a,**k:(self.guard,self.native,{})
        self.R.qualified_invocation=lambda *a,**k:(self.command,self.args,self.invocation)
        self.R.submit_original=deny('submit');self.R.original_submission_window=deny('submission_window')
        self.original_collect=self.capture.collect
        def actual_collect(*a,**k):self.counts['collect']+=1;return self.original_collect(*a,**k)
        self.capture.collect=actual_collect
        self.capture.reserve=deny('capture_reserve');self.capture.execute=deny('capture_execute');self.capture.alive=deny('alive')
        self.R.module=lambda name,path:self.capture if name=='_engineering_capture' else forbidden()
        self.key=self.R.digest(self.R.encoded({'target_manifest_sha256':target['sha256']}))
        self.resource_id=self.R.digest(self.R.encoded({'original_resource_path':self.native['revision_ref']['path']}))
        self.record={'claim_id':self.key,'request':self.request,'phase':phase,'claimed_at':'2026-10-04T00:00:00+00:00',
                     'resource_id':self.resource_id,'native_resource_revision':self.native['revision_ref'],
                     'permission_sha256':admission['sha256'],'native_start_observed':False,
                     'native_review_id':self.args.run_id,'original_invocation':self.invocation,'SYNTHETIC_OFFLINE_ONLY':True}
        self.ledger={'resources':{self.resource_id:{'permission_sha256':admission['sha256'],'used':1,'maximum':1,
                    'authority':'SYNTHETIC_LOCAL_HOLD_NOT_ORIGINAL_DEBIT'}},'claims':{self.key:self.record}}
        self.ledger_path=self.root/self.R.STATE/'claims.json';self.R.atomic(self.ledger_path,self.ledger)
        binding,run_key=self.capture.identity(self.args)
        self.run=Path(self.args.state_dir)/run_key;self.run.mkdir(parents=True)
        (self.run/'lock').touch(mode=0o600)
        self.attempt=self.run/self.capture.sha(self.args.attempt_id.encode());self.attempt.mkdir(mode=0o700)
        self.manifest={'schema':self.capture.SCHEMA,'binding':dict(binding,run_key=run_key,attempt_id=self.args.attempt_id,authorization_ref=self.args.authorization_ref),
                       'mode':'run','expected_session_id':None,'wrapper_pid':999999,'limits':self.limits,
                       'input':{'bytes':0,'sha256':self.R.digest(b''),'argv_sha256':self.capture.sha(self.capture.encoded(self.args.command))},
                       'SYNTHETIC_OFFLINE_NOT_NATIVE_EXECUTION':True}
        self.write('manifest.json',self.manifest)
        (self.attempt/'stdout.raw').write_bytes(self.R.encoded({'type':'result','session_id':'SYNTHETIC-session','status':'success'})+b'\n')
        (self.attempt/'stderr.raw').write_bytes(b'')
        self.write('process.json',{'pid':999999,'SYNTHETIC_PROCESS_NOT_OBSERVED':True})
    def ref(self,path,data):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        return {'path':path,'sha256':hashlib.sha256(data).hexdigest(),'size_bytes':len(data)}
    def write(self,name,data):(self.attempt/name).write_bytes(self.capture.encoded(data))
    def execution(self,reason='exited',code=0,origin='observed_process',complete=True,wrapper_signal=None):
        e={'origin':origin,'native_exit_code':code,'reason':reason,'raw_complete':complete,'wrapper_signal':wrapper_signal,'error':None,
           'SYNTHETIC_OFFLINE_NOT_PROCESS_EVIDENCE':True}
        self.write('execution.json',e);return e
    def handle(self):return self.R.handle(self.root,self.request,authority=self.registry)
    def receipt(self):return self.capture.read_json(self.attempt/'receipt.json')
    def no_start(self,test):
        for k in ('resource_reserve','capture_reserve','capture_execute','submit','submission_window','alive'):test.assertEqual(self.counts[k],0,k)
        ledger=self.R.strict(self.ledger_path.read_bytes())
        test.assertEqual(ledger['resources'],self.ledger['resources']);test.assertEqual(len(ledger['claims']),1)
        test.assertTrue(all(self.recovering))

class CollectOutcomes(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch('subprocess.run',forbidden).start();patch('subprocess.Popen',forbidden).start()
    @classmethod
    def tearDownClass(cls):(HERE/'counterexample-outcomes.json').write_text(json.dumps(OUTCOMES,indent=2)+'\n')
    def case(self,reason,expected,code=0,origin='observed_process',complete=True,wrapper_signal=None,phase='UNKNOWN'):
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory,phase=phase);f.execution(reason,code,origin,complete,wrapper_signal)
            a=copy.deepcopy(f.handle());self.assertEqual(a['phase'],expected)
            receipt=f.receipt();before=(f.attempt/'receipt.json').read_bytes();before_manifest=(f.attempt/'manifest.json').read_bytes()
            b=f.handle();self.assertEqual(b['phase'],expected);self.assertNotEqual(b['phase'],'ACCEPTED')
            self.assertEqual((f.attempt/'receipt.json').read_bytes(),before)
            self.assertEqual((f.attempt/'manifest.json').read_bytes(),before_manifest)
            f.no_start(self)
            result={'scope':'SYNTHETIC_EXISTING_CLAIM_AND_REAL_COLLECTOR_ONLY_NOT_AUTHORIZATION','reason':reason,'native_exit_code':code,
                    'wrapper_signal':wrapper_signal,'initial_claim_phase':phase,'phase':expected,'replay_phase':b['phase'],
                    'result_available':receipt['result_available'],'calls':f.counts,'resource_counter_unchanged':True,'production_execution':False}
            if type(reason) is str and reason in ('exited','timeout','interrupted','output_limit','spawn_error','capture_error','input_error','imported','unknown_after_interruption'):
                result['original_capture_exit_code']=f.capture.exit_code(receipt,'run')
            OUTCOMES.append(result)
            return result
    def test_normal_exited_zero_retains_capture_only_then_collect_only_replay(self):
        r=self.case('exited','CAPTURED_AWAITING_ACCEPTANCE');self.assertEqual(r['original_capture_exit_code'],0)
        self.assertEqual(r['calls']['collect'],2);self.assertTrue(r['result_available'])
    def test_timeout_exit_zero_is_failed_with_real_capture_124(self):
        r=self.case('timeout','CAPTURE_FAILED');self.assertEqual(r['original_capture_exit_code'],124)
        self.assertEqual(r['calls']['collect'],1);self.assertEqual(r['calls']['registry_result_read'],0)
    def test_sigterm_interrupted_exit_zero_is_failed_with_real_capture_143(self):
        r=self.case('interrupted','CAPTURE_FAILED',wrapper_signal=signal.SIGTERM)
        self.assertEqual(r['original_capture_exit_code'],143);self.assertEqual(r['calls']['collect'],1)
    def test_other_abnormal_unknown_or_missing_reason_is_never_normal_capture(self):
        for reason in ('output_limit','spawn_error','capture_error','input_error','imported','UNKNOWN','','ExItEd',None,0,[],{}):
            self.case(reason,'CAPTURE_FAILED')
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory);e=f.execution();del e['reason'];f.write('execution.json',e)
            self.assertEqual(f.handle()['phase'],'CAPTURE_FAILED');f.no_start(self)
            OUTCOMES.append({'reason':'MISSING','phase':'CAPTURE_FAILED','production_execution':False})
    def test_old_r4_two_counterexamples_use_actual_collector_but_misclassify(self):
        source=R4/'candidate/engineering_review_receiver.py';self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),R4_SHA)
        for reason,sig,wanted_code in [('timeout',None,124),('interrupted',signal.SIGTERM,143)]:
            with tempfile.TemporaryDirectory() as directory:
                f=Fixture(directory,source=source);f.execution(reason,wrapper_signal=sig)
                result=f.handle();self.assertEqual(result['phase'],'CAPTURED_AWAITING_ACCEPTANCE')
                self.assertEqual(f.capture.exit_code(f.receipt(),'run'),wanted_code);f.no_start(self)
                OUTCOMES.append({'old_r4_sha256':R4_SHA,'reason':reason,'native_exit_code':0,'old_phase':result['phase'],
                                 'original_capture_exit_code':wanted_code,'old_bug_reproduced':True,'production_execution':False})
    def test_replay_all_existing_durable_phases_never_reserve_or_native_start(self):
        for phase in ('RESERVING_ORIGINAL_RESOURCE','CLAIMED','DISPATCH_REQUESTED','UNKNOWN'):
            self.case('exited','CAPTURED_AWAITING_ACCEPTANCE',phase=phase)
            self.case('timeout','CAPTURE_FAILED',phase=phase)
            self.case('interrupted','CAPTURE_FAILED',wrapper_signal=signal.SIGTERM,phase=phase)
    def test_unknown_exit_missing_manifest_and_existing_failure_do_not_retry(self):
        self.case('unknown_after_interruption','UNKNOWN',code=None,origin='recovery_without_exit_evidence',complete=None)
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory);(f.attempt/'manifest.json').unlink()
            self.assertEqual(f.handle()['phase'],'UNKNOWN');self.assertEqual(f.handle()['phase'],'UNKNOWN')
            f.no_start(self);self.assertEqual(f.counts['collect'],0)
            OUTCOMES.append({'case':'missing_manifest','phase':'UNKNOWN','collect_calls':0,'starts':0,'production_execution':False})
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory);f.execution('timeout');self.assertEqual(f.handle()['phase'],'CAPTURE_FAILED')
            f.execution('exited');self.assertEqual(f.handle()['phase'],'CAPTURE_FAILED')
            f.no_start(self);self.assertEqual(f.counts['collect'],1)
            OUTCOMES.append({'case':'failed_claim_not_revived_by_later_exited_fixture','phase':'CAPTURE_FAILED','starts':0,'production_execution':False})
    def test_existing_origin_exit_complete_result_start_guards_are_retained(self):
        self.case('exited','CAPTURE_FAILED',code=7)
        self.case('exited','CAPTURE_FAILED',origin='offline_jsonl')
        self.case('exited','CAPTURE_FAILED',complete=False)
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory);f.execution();(f.attempt/'stdout.raw').write_bytes(b'')
            self.assertEqual(f.handle()['phase'],'CAPTURE_FAILED');f.no_start(self)
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory);f.execution();(f.attempt/'process.json').unlink()
            self.assertEqual(f.handle()['phase'],'CAPTURE_FAILED');f.no_start(self)
    def test_source_ast_only_adds_exited_reason_and_preserves_capture_bytes(self):
        self.assertEqual(hashlib.sha256(CAPTURE.read_bytes()).hexdigest(),CAPTURE_SHA)
        before=ast.parse((R4/'candidate/engineering_review_receiver.py').read_text());after=ast.parse((HERE/'candidate/engineering_review_receiver.py').read_text())
        matches=[]
        for node in ast.walk(after):
            if isinstance(node,ast.BoolOp):
                for value in node.values:
                    if (isinstance(value,ast.Compare) and isinstance(value.left,ast.Call) and isinstance(value.left.func,ast.Attribute)
                    and value.left.func.attr=='get' and isinstance(value.left.func.value,ast.Name) and value.left.func.value.id=='e'
                    and len(value.left.args)==1 and isinstance(value.left.args[0],ast.Constant) and value.left.args[0].value=='reason'
                    and len(value.comparators)==1 and isinstance(value.comparators[0],ast.Constant) and value.comparators[0].value=='exited'):
                        matches.append((node,value))
        self.assertEqual(len(matches),1);matches[0][0].values.remove(matches[0][1])
        self.assertEqual(ast.dump(before,include_attributes=False),ast.dump(after,include_attributes=False))

if __name__=='__main__':unittest.main()
