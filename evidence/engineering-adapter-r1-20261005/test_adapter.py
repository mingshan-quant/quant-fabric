"""Synthetic authority/provider; genuine pinned kernel and native collector.

No acceptance signature, paid call or real process is created by these tests.
"""
import copy
import hashlib
import importlib.util
import json
import os
import pathlib
import tempfile
import types
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import engineering_adapter as A


def module(name,path,expected=None):
    if expected is not None:
        assert hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()==expected,'source pin before import'
    spec=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


HERE=pathlib.Path(__file__).parent
SOURCES=pathlib.Path(os.environ.get('QF_PINNED_SOURCE_ROOT','/workspace/quant-fabric'))
K=module('pinned_kernel',SOURCES/'runtime/hub/v8_canonical_kernel.py',A.KERNEL_SHA)
C=module('pinned_capture',SOURCES/'candidates/g1g2/continuation-20260928-r71-r4/native-run/native_run.py',A.CAPTURE_SHA)


class Fixture:
    def __init__(self,root):
        self.root=pathlib.Path(root); self.errors=[]; self.rootsha='a'*64; self.calls=0; self.interrupt=False
        self.sdk={'completed':True,'failed':False,'finish_reason':'stop','turn_exit_reason':'completed'}
        self.cap={'maximum_calls':1,'parallel':1,'maximum_tool_calls':0,'seconds':150,'output_tokens':8192,
                  'provider':'SYNTHETIC','model':'SYNTHETIC','currency':'CNY','maximum_cost':'2.07'}
        self.request={'schema':'quant-fabric/engineering-native-request/1','task_id':'synthetic-task','source_id':'synthetic-source',
                      'economic_execution':False,'target_manifest':self.ref('04_reports/target.json',{'synthetic':True}),
                      'native_argv':['/SYNTHETIC_NOT_EXECUTED','chat'],
                      'prompt':self.ref('04_reports/prompt.txt',b'SYNTHETIC offline')}
        self.request_ref=self.ref('04_reports/request.json',self.request)
        govresult=self.ref('04_reports/governance-result.jsonl',dict(self.sdk,SYNTHETIC_NOT_NATIVE=True))
        gov={'schema':'native-run/v1','authority':'capture_only_not_acceptance',
             'binding':{'task_id':'synthetic-governance-task','source_id':'synthetic-governance-source','run_id':'synthetic-governance-run'},
             'result_slice':{'file':'governance-result.jsonl','sha256':govresult['sha256'],'bytes':len((self.root/govresult['path']).read_bytes())},
             'execution':{'origin':'observed_process','reason':'exited','native_exit_code':0,'raw_complete':True},'result_available':True,
             'SYNTHETIC_NOT_EXECUTION':True}
        decision={'schema':'quant-fabric/hermes-engineering-decision/1','verdict':'AUTHORIZE_ENGINEERING_NATIVE',
                  'request':self.request_ref,'limits':self.cap,'active_root_sha256':self.rootsha,
                  'native_run_id':gov['binding']['run_id'],'native_result_sha256':gov['result_slice']['sha256']}
        executor=self.root/'10_scripts/synthetic_executor.py'; executor.parent.mkdir(parents=True); executor.write_text('# synthetic offline executor, NOT provider\n')
        now=datetime.now(timezone.utc)
        self.grant={'schema':'quant-fabric/engineering-native-resource/1','issuer':'cloud-hub-01 / Hermes',
                    'purpose':'ENGINEERING_NATIVE_ONLY','request':self.request_ref,'economic_execution':False,'automatic_retry':False,
                    'not_before':(now-timedelta(minutes=1)).isoformat(),'expires_at':(now+timedelta(hours=1)).isoformat(),
                    'limits':self.cap,'governance_decision':self.ref('04_reports/decision.json',decision),
                    'governance_capture':self.ref('04_reports/governance.json',gov),
                    'executor_source':{'path':str(executor.relative_to(self.root)),'sha256':A.sha(executor.read_bytes())}}
        self.executor=types.SimpleNamespace(__file__=str(executor),preflight=lambda r,g:{'version':'0.21.5','method':'PROVIDER_BOUNDARY_INTERCEPTION','limits':g['limits']},
                                           capture_path=self.capture_path,run_captured=self.run)
        self.persist_grant(); self.engine=A.Adapter(self.root,self,K,C,self.executor)

    def ref(self,path,value):
        p=self.root/path; p.parent.mkdir(parents=True,exist_ok=True)
        b=value if type(value) is bytes else A.encoded(value); p.write_bytes(b)
        return {'path':path,'sha256':A.sha(b)}

    def persist_grant(self):
        self.grant_ref=self.ref('04_reports/grant.json',self.grant)
        self.sig={'SYNTHETIC_NOT_SIGNATURE':True,'manifest_path':str(self.root/self.grant_ref['path']),
                  'manifest_sha256':self.grant_ref['sha256'],'active_root_sha256':self.rootsha}
        self.accept_ref=self.ref('15_hub_acceptance/synthetic.json',self.sig)

    def acceptance_contract_errors(self,sig):return self.errors  # explicit authority double
    def root_sha256(self):return self.rootsha
    def refresh(self):
        return {'canonical_accepted':[{'canonical_accepted':True,'source':'signed_hub_acceptance_v3',
               'manifest_sha256':self.grant_ref['sha256'],'manifest_path':self.sig['manifest_path'],
               'acceptance_evidence_sha256':self.accept_ref['sha256'],'acceptance_evidence_path':str(self.root/self.accept_ref['path']),
               'active_root_sha256':self.rootsha}]}

    def admit(self):return self.engine.admit(self.request_ref,self.grant_ref,self.accept_ref)

    def args(self,r,record):
        return C.arguments(['run','--state-dir',str(self.root/'04_reports/native'), '--task-id',r['task_id'],'--source-id',r['source_id'],
                            '--run-id',record['native_review_id'],'--attempt-id','only','--authorization-ref',A.capture_authorization(record),
                            '--timeout','150','--',*r['native_argv']])

    def capture_path(self,r,record):
        args=self.args(r,record); _,key=C.identity(args)
        return str(pathlib.Path(args.state_dir)/key/C.sha(b'only')/'receipt.json')

    def run(self,capture,request,grant,record,data,authorizer):
        authorizer('SYNTHETIC','SYNTHETIC','CNY','2.07'); self.calls+=1
        args=self.args(request,record)
        with C.locked_run(args) as (binding,key,run):
            attempt,manifest=C.reserve(args,binding,key,run)
            manifest['input']={'bytes':len(data),'sha256':C.sha(data),'argv_sha256':C.sha(C.encoded(args.command))}; C.write_json(attempt/'manifest.json',manifest)
            (attempt/'stdout.raw').write_bytes(C.encoded(dict(self.sdk,type='result',session_id='SYNTHETIC',status='success')))
            (attempt/'stderr.raw').write_bytes(b'')
            C.write_json(attempt/'process.json',{'pid':999999,'SYNTHETIC_NOT_PROCESS':True})
            C.finalize(attempt,manifest,{'origin':'observed_process','reason':'exited','native_exit_code':0,'raw_complete':True,'wrapper_signal':None,'error':None})
        if self.interrupt:raise OSError('synthetic after-capture interruption')
        p=pathlib.Path(self.capture_path(request,record))
        return {'path':str(p.relative_to(self.root)),'sha256':A.sha(p.read_bytes())}


class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.f=Fixture(tmp.name)
        patch('subprocess.run',side_effect=AssertionError('NO PROCESS')).start()
        patch('subprocess.Popen',side_effect=AssertionError('NO PROCESS')).start();self.addCleanup(patch.stopall)

    def test_claim_start_and_replay_use_original_kernel_and_collector(self):
        claim=self.f.admit();done=self.f.engine.start(claim['work'])
        self.assertEqual(done['phase'],'CAPTURED_AWAITING_ACCEPTANCE');self.assertEqual(done['provider_calls'],1)
        self.assertEqual(self.f.engine.start(claim['work']),done);self.assertEqual(self.f.calls,1)
        self.assertEqual(len(list((self.f.root/'14_ledgers').glob('*.sqlite3'))),1)

    def test_second_provider_outbound_is_denied_not_idempotent_permission(self):
        claim=self.f.admit()
        def twice(c,r,g,rec,data,authorize):
            authorize('SYNTHETIC','SYNTHETIC','CNY','2.07')
            authorize('SYNTHETIC','SYNTHETIC','CNY','2.07')
        self.f.executor.run_captured=twice
        done=self.f.engine.start(claim['work'])
        self.assertEqual(done['phase'],'UNKNOWN');self.assertEqual(done['provider_calls'],1)
        self.assertEqual(done['error_reason'],'engineering_adapter:provider_call_already_spent')

    def test_unknown_recovery_after_expiry_never_restarts(self):
        claim=self.f.admit();self.f.interrupt=True;unknown=self.f.engine.start(claim['work'])
        self.assertEqual(unknown['phase'],'UNKNOWN');self.assertEqual(self.f.engine.start(claim['work']),unknown)
        p=pathlib.Path(unknown['expected_capture_path']);ref={'path':str(p),'sha256':A.sha((self.f.root/p).read_bytes())}
        # Clock after expiry; reads may recover without refilling or new admission.
        with patch.object(A,'datetime') as clock:
            clock.now.return_value=datetime.now(timezone.utc)+timedelta(hours=2)
            clock.fromisoformat.side_effect=datetime.fromisoformat
            done=self.f.engine.recover(claim['work'],ref)
        self.assertEqual(done['phase'],'CAPTURED_AWAITING_ACCEPTANCE');self.assertEqual(self.f.calls,1)

    def test_missing_signature_expiry_and_false_scope_fail_before_kernel_claim(self):
        self.f.errors=['signature_mismatch']
        with self.assertRaises(ValueError):self.f.admit()
        self.assertEqual(self.f.engine.history(),[])
        self.f.errors=[];self.f.grant['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat();self.f.persist_grant()
        with self.assertRaises(ValueError):self.f.admit()
        self.assertEqual(self.f.engine.history(),[])

    def test_wrong_decision_or_builder_only_output_does_not_authorize(self):
        decision=A.read(self.f.root,self.f.grant['governance_decision']);decision['verdict']='PROPOSE_ONLY'
        self.f.grant['governance_decision']=self.f.ref('04_reports/decision.json',decision);self.f.persist_grant()
        with self.assertRaisesRegex(ValueError,'actual_decision_binding'):self.f.admit()

    def test_missing_provider_enforcer_never_dispatches(self):
        claim=self.f.admit();self.f.engine.executor=None
        with self.assertRaisesRegex(ValueError,'verified_provider_executor_missing'):self.f.engine.start(claim['work'])
        self.assertEqual(self.f.calls,0);self.assertEqual(self.f.engine.history()[-1]['phase'],'CLAIMED')
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);f.engine.executor=None
            with self.assertRaisesRegex(ValueError,'verified_provider_executor_missing'):f.admit()
            self.assertEqual(f.engine.history(),[])
            self.assertIn('verified_provider_executor_missing',(f.root/'14_ledgers/results.jsonl').read_text())

    def test_global_target_and_resource_cannot_be_reset_by_new_ids(self):
        claim=self.f.admit();self.f.engine.start(claim['work'])
        self.f.request['task_id']='renamed-task';self.f.request_ref=self.f.ref('04_reports/request2.json',self.f.request)
        self.f.grant['request']=self.f.request_ref
        d=A.read(self.f.root,self.f.grant['governance_decision']);d['request']=self.f.request_ref
        self.f.grant['governance_decision']=self.f.ref('04_reports/decision2.json',d);self.f.persist_grant()
        with self.assertRaisesRegex(ValueError,'duplicate_conflict'):self.f.admit()

    def test_cost_model_and_pin_drift_fail_closed(self):
        claim=self.f.admit()
        def bad(c,r,g,rec,data,authorize):authorize('OTHER','SYNTHETIC','CNY','2.07')
        self.f.executor.run_captured=bad
        done=self.f.engine.start(claim['work']);self.assertEqual(done['phase'],'UNKNOWN');self.assertEqual(done['provider_calls'],0)
        with self.assertRaises(ValueError):self.f.engine.outbound(claim['work'],'SYNTHETIC','SYNTHETIC','CNY','2.08')

    def test_single_original_governance_run_cannot_refill_via_new_decision_file(self):
        claim=self.f.admit();self.f.engine.start(claim['work'])
        self.f.request['target_manifest']=self.f.ref('04_reports/other-target.json',{'other':True})
        self.f.request_ref=self.f.ref('04_reports/other-request.json',self.f.request)
        self.f.grant['request']=self.f.request_ref
        d=A.read(self.f.root,self.f.grant['governance_decision']);d['request']=self.f.request_ref
        self.f.grant['governance_decision']=self.f.ref('04_reports/other-decision.json',d);self.f.persist_grant()
        with self.assertRaisesRegex(ValueError,'resource_spent_no_refill'):self.f.admit()

    def test_boolean_nonfinite_limits_and_economic_scope_are_rejected(self):
        for key,value in [('maximum_calls',True),('parallel',True),('seconds',150.0),('maximum_cost','NaN')]:
            with self.subTest(key=key):
                old=self.f.cap[key];self.f.cap[key]=value;self.f.persist_grant()
                with self.assertRaises(ValueError):self.f.admit()
                self.f.cap[key]=old
        self.f.grant['economic_execution']=True;self.f.persist_grant()
        with self.assertRaisesRegex(ValueError,'engineering_scope'):self.f.admit()

    def test_terminal_timeout_zero_fails_and_drifted_capture_path_cannot_recover(self):
        claim=self.f.admit();self.f.interrupt=True;unknown=self.f.engine.start(claim['work'])
        ref={'path':unknown['expected_capture_path'],'sha256':A.sha((self.f.root/unknown['expected_capture_path']).read_bytes())}
        receipt=A.read(self.f.root,ref);receipt['execution']['reason']='timeout'
        ref=self.f.ref(ref['path'],receipt)
        with self.assertRaisesRegex(ValueError,'capture_path_binding'):
            self.f.engine.recover(claim['work'],dict(ref,path='04_reports/wrong.json'))
        self.assertEqual(self.f.engine.recover(claim['work'],ref)['phase'],'CAPTURE_FAILED')
        self.assertEqual(self.f.calls,1)

    def test_signed_p2_link_is_consumed_via_original_kernel_without_review_uuid_equality(self):
        B=module('reused_result_binding',os.environ.get('QF_RESULT_BINDING_PATH','/workspace/engineering-protocol-r1/canonical_result_binding.py'),
                 '4eb8c328d0d03ca61c640a55579f7854e62adf64c2e5cfe5230d73651c083a70')
        claim=self.f.admit();record=self.f.engine.start(claim['work'])
        self.assertEqual(self.f.engine.consume_result(claim['work'],B),record)
        link={'schema':'quant-fabric/engineering-review-result-link/1','task_id':self.f.request['task_id'],
              'source_id':self.f.request['source_id'],'claim_id':record['claim_id'],'native_run_id':record['native_review_id'],
              'target_manifest':self.f.request['target_manifest'],'capture_receipt':record['capture_receipt']}
        p2ref=self.f.ref('15_hub_acceptance/review_snapshots/synthetic-p2.json',{'engineering_review_result_link':link})
        sig={'SYNTHETIC_NOT_SIGNATURE':True,'review_id':'canonical-uuid-distinct','manifest_path':str(self.f.root/self.f.request['target_manifest']['path']),
             'manifest_sha256':self.f.request['target_manifest']['sha256'],'active_root_sha256':self.f.rootsha,
             'reviewed_at':datetime.now(timezone.utc).isoformat(),'p2_snapshot_path':str(self.f.root/p2ref['path']),'p2_snapshot_sha256':p2ref['sha256']}
        sr=self.f.ref('15_hub_acceptance/synthetic-result.json',sig)
        row={'canonical_accepted':True,'source':'signed_hub_acceptance_v3','manifest_path':sig['manifest_path'],
             'manifest_sha256':sig['manifest_sha256'],'active_root_sha256':self.f.rootsha,
             'acceptance_evidence_path':str(self.f.root/sr['path']),'acceptance_evidence_sha256':sr['sha256']}
        original_refresh=self.f.refresh;self.f.refresh=lambda:{'canonical_accepted':original_refresh()['canonical_accepted']+[row]}
        done=self.f.engine.consume_result(claim['work'],B)
        self.assertEqual(done['phase'],'ACCEPTED');self.assertEqual(done['provider_calls'],1)
        self.assertEqual(self.f.engine.consume_result(claim['work'],B),done);self.assertEqual(self.f.calls,1)

    def test_registry_original_projection_is_read_only_and_refusal_is_durable_without_claim(self):
        seen=[]
        fake=types.SimpleNamespace(LEDGER='existing',read_jsonl=lambda p:seen.append(('read',p)) or [],
             project=lambda rows,n:seen.append(('project',n)) or {'canonical_accepted':[]},
             root_sha256=self.f.root_sha256,acceptance_contract_errors=self.f.acceptance_contract_errors,
             refresh=lambda: (_ for _ in ()).throw(AssertionError('NO REGISTRY WRITE')))
        e=A.Adapter(self.f.root,fake,K,C,None)
        with self.assertRaisesRegex(ValueError,'real_registry_grant'):
            e.admit(self.f.request_ref,self.f.grant_ref,self.f.accept_ref)
        self.assertEqual(seen,[('read','existing'),('project',0)])
        self.assertEqual(e.history(),[])
        refusal=(self.f.root/'14_ledgers/results.jsonl').read_text()
        self.assertIn('engineering-admission-refusal',refusal)
        self.assertIn('real_registry_grant',refusal)

    def test_concurrent_start_cas_launches_once(self):
        claim=self.f.admit();barrier=threading.Barrier(2)
        old=self.f.executor.preflight
        def preflight(r,g):
            proof=old(r,g);barrier.wait(timeout=5);return proof
        self.f.executor.preflight=preflight
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(self.f.engine.start,claim['work']) for _ in range(2)]
            results=[x.result(timeout=10) for x in futures]
        self.assertEqual(self.f.calls,1)
        self.assertEqual(A.latest(self.f.engine.history(),claim['work'])['provider_calls'],1)
        self.assertTrue(all(r['phase'] in ('DISPATCH_REQUESTED','CAPTURED_AWAITING_ACCEPTANCE') for r in results))

    def test_after_start_commit_unknown_write_return_never_relaunches(self):
        claim=self.f.admit()
        def uncertain(*args,**kwargs):
            answer=K.submit_command(*args,**kwargs)
            if args[0].startswith('engineering-start:'):raise OSError('SYNTHETIC unknown after real commit')
            return answer
        self.f.engine.kernel=types.SimpleNamespace(__file__=K.__file__,DB_NAME=K.DB_NAME,submit_command=uncertain)
        with self.assertRaises(OSError):self.f.engine.start(claim['work'])
        record=self.f.engine.start(claim['work'])
        self.assertEqual(record['phase'],'DISPATCH_REQUESTED');self.assertEqual(self.f.calls,0)

    def test_live_sdk_length_incomplete_max_iterations_exit_zero_is_not_success_and_cost_not_zero(self):
        self.f.sdk.update(completed=False,failed=False,finish_reason='length',turn_exit_reason='max_iterations_reached(1/1)')
        claim=self.f.admit();done=self.f.engine.start(claim['work'])
        self.assertEqual(done['phase'],'CAPTURE_FAILED')
        self.assertEqual(done['native_failure_reason'],'engineering_adapter:sdk_terminal_incomplete_or_unknown')
        self.assertIsNone(done['actual_cost']);self.assertEqual(done['actual_cost_status'],'UNKNOWN')
        self.assertEqual(done['reserved_cost'],'2.07');self.assertEqual(done['provider_calls'],1)
        self.assertEqual(self.f.engine.start(claim['work']),done);self.assertEqual(self.f.calls,1)

    def test_individually_length_incomplete_missing_terminal_facts_and_missing_decision_fail_closed(self):
        for change in ({'finish_reason':'length'},{'completed':False},{'turn_exit_reason':'max_iterations_reached(1/1)'},{'completed':1}):
            with tempfile.TemporaryDirectory() as d:
                f=Fixture(d);f.sdk.update(change);claim=f.admit()
                self.assertEqual(f.engine.start(claim['work'])['phase'],'CAPTURE_FAILED')
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);f.sdk.pop('completed');claim=f.admit()
            self.assertEqual(f.engine.start(claim['work'])['phase'],'CAPTURE_FAILED')
        self.f.grant.pop('governance_decision');self.f.persist_grant()
        with self.assertRaises(KeyError):self.f.admit()
        self.assertEqual(self.f.engine.history(),[])


if __name__=='__main__':unittest.main()
