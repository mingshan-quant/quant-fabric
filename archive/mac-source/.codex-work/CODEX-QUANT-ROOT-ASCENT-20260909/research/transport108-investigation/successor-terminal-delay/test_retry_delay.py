"""Actual native function bodies with local memory-only sinks; no live API calls."""
import ast
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib
import io
import json
from pathlib import Path
import time
import unittest
import uuid
from build import BASE,BASE_SHA,HOOK,compose

HERE=Path(__file__).resolve().parent
PROOFS={}


class Tests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,9,9,13,14,tzinfo=timezone.utc)
        self.target=('1.1.23.108','a'*64,'b'*64,'c'*64)
        self.task={'task_id':'080','target_node':'local-01','task_type':'worker_self_update',
            'status':'failed','completed_at':'2026-09-09T13:11:29+00:00','completed_by':'local-01',
            'claim_id':'original-claim','worker_generation':'original-generation','lease_fencing_required':True,
            'result_fence_status':'lease_fence_match','producer_attestation_status':'VERIFIED',
            'params':dict(zip(('target_worker_version','package_hash','source_hash','manifest_identity_hash'),self.target))}

    def api(self,preimage=False,states=None):
        source=(BASE if preimage else HERE/'candidate_main.py').read_text()
        names={'ensure_worker_upgrade_task','self_update_task_target','normalize_worker_version','next_task_id'}
        if not preimage:names.update(('worker_update_retry_delay','record_worker_update_retry_delay'))
        nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in names]
        self.assertEqual({n.name for n in nodes},names)
        states=deepcopy(states if states is not None else {self.task['task_id']:self.task})
        events=[]; created=[]; superseded=[]; logs=[]
        class Logger:
            def warning(self,*a):logs.append(a)
        ns={'datetime':datetime,'timedelta':timedelta,'timezone':timezone,'hashlib':hashlib,'json':json,'uuid':uuid,'time':time,
            'ensure_failure_pattern_worker_self_update_cascade':lambda:None,
            'current_worker_manifest':lambda:dict(zip(('worker_version','package_hash','source_hash'),self.target[:3])),
            'current_worker_manifest_identity_hash':lambda:self.target[3],'worker_at_target_package':lambda *a:(False,'old-worker'),
            'persisted_worker_upgrade_intervention':lambda *a:{},'latest_task_states':lambda:states,
            'self_update_admin_intervention':lambda *a:{},'append_task_generation':events.append,
            'TASK_GENERATION_LEDGER':'memory-generation','read_jsonl_tail':lambda *a,**k:events,
            'worker_supports_self_update':lambda *a:True,'TASKS_LEDGER':'memory-tasks','WORKER_PUBLIC_BASE_URL':'https://example.invalid',
            'now_iso':lambda:self.now.isoformat(),'supersede_self_update_task':lambda *a:superseded.append(a),'api_logger':Logger()}
        def append(path,row):
            self.assertEqual(path,'memory-tasks'); created.append(deepcopy(row)); states[row['task_id']]=deepcopy(row)
        ns['append_jsonl']=append
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'isolated_actual_native_API','exec'),ns)
        if not preimage:
            real=ns['worker_update_retry_delay']; ns['worker_update_retry_delay']=lambda *a:real(*a,now=self.now)
        return ns,states,events,created,superseded,logs

    def test_same_fixture_preimage_retry_candidate_delay_and_active(self):
        for preimage in (True,False):
            ns,states,events,created,_,_=self.api(preimage)
            fn=ns['ensure_worker_upgrade_task']; results=[fn('local-01','test') for _ in range(3)]
            self.assertEqual(len(created),int(preimage))
            self.assertEqual(results,[results[0]]*3)
            self.assertEqual([e['event'] for e in events],['task_generation_task_created']+['task_generation_deduped']*2 if preimage else ['task_generation_skipped'])
            active=deepcopy(self.task); active.update(task_id='082',status='claimed')
            ns,states,events,created,superseded,_=self.api(preimage,{'080':self.task,'082':active}); before=deepcopy(states)
            for _ in range(3):self.assertEqual(ns['ensure_worker_upgrade_task']('local-01','active'),'082')
            self.assertEqual(created,[]); self.assertEqual(superseded,[]); self.assertEqual(states,before)
        PROOFS['same_fixture_preimage_retry_and_active_preservation']=True

    def test_exact_deadline_and_postrelease_task_generation_dedup(self):
        ns,states,events,created,_,_=self.api(); fn=ns['ensure_worker_upgrade_task']
        for _ in range(4):self.assertEqual(fn('local-01','wait'),'')
        self.assertEqual(len(events),1)
        self.now=datetime(2026,9,9,13,21,28,999999,tzinfo=timezone.utc); self.assertEqual(fn('local-01','wait'),'')
        self.now+=timedelta(microseconds=1); name=fn('local-01','deadline')
        for _ in range(4):self.assertEqual(fn('local-01','released'),name)
        self.assertEqual(len(created),1); self.assertNotIn('claim_id',created[0])
        self.assertEqual([e['event'] for e in events],['task_generation_skipped','task_generation_task_created']+['task_generation_deduped']*4)
        PROOFS['deadline_one_task_and_sink_counts']=True

    def test_any_failure_needs_no_raw_error_or_evidence(self):
        for error in ('The read operation timed out','hash mismatch','generic failure',None,{'bad':['nested']}):
            self.task.update(result_summary=error,producer_attestation=['malformed-ignored'],has_evidence=False)
            ns,_,events,created,_,_=self.api(); self.assertEqual(ns['ensure_worker_upgrade_task']('local-01','test'),'')
            self.assertEqual(created,[]); self.assertEqual(events[0]['skip_reason'],'terminal_update_failure_retry_delay')
            self.assertEqual(events[0]['proof_status'],'authenticated_canonical_terminal')

    def test_missing_malformed_proof_delays_finitely_and_diagnoses(self):
        for field in ('claim_id','worker_generation','lease_fencing_required','result_fence_status','producer_attestation_status','completed_by'):
            for bad in (None,[],{},'wrong'):
                with self.subTest(field=field,bad=bad):
                    task=deepcopy(self.task); task[field]=bad
                    ns,states,events,created,_,_=self.api(states={'080':task}); fn=ns['ensure_worker_upgrade_task']
                    self.assertEqual(fn('local-01','bad-proof'),''); self.assertEqual(fn('local-01','repeat'),'')
                    self.assertEqual(created,[]); self.assertEqual(len(events),1)
                    if field not in ('claim_id','worker_generation') or not isinstance(bad,str):
                        self.assertEqual(events[0]['proof_status'],'unproven')
                    self.assertEqual(events[0]['retry_not_before'],'2026-09-09T13:21:29+00:00')
        self.now=datetime(2026,9,9,13,21,29,tzinfo=timezone.utc)
        self.assertTrue(fn('local-01','deadline')); self.assertEqual(len(created),1)

    def test_malformed_unrelated_records_do_not_break_new_helper(self):
        ns,_,events,created,_,_=self.api(states={'080':self.task,'other':{'target_node':'other','task_type':'probe','params':['bad']}})
        self.assertEqual(ns['ensure_worker_upgrade_task']('local-01','malformed'),''); self.assertEqual(created,[])
        for row in (None,[],{'target_node':'local-01','task_type':'worker_self_update','params':['bad']}):
            decision=ns['worker_update_retry_delay']('local-01',self.target,{'080':self.task,'bad':row})
            self.assertTrue(decision['defer'])

    def test_invalid_timestamp_diagnostic_without_invented_deadline(self):
        for stamp in (None,[],{},'bad','2099-01-01T00:00:00+00:00','2026-09-09T13:11:29'):
            self.task['completed_at']=stamp; ns,_,events,created,_,_=self.api()
            self.assertTrue(ns['ensure_worker_upgrade_task']('local-01','timestamp'))
            self.assertEqual(len(created),1); self.assertEqual(events[0]['event'],'task_generation_diagnostic')
            self.assertEqual(events[0]['retry_not_before'],'')

    def test_target_change_and_new_success_no_old_delay(self):
        for field in self.task['params']:
            task=deepcopy(self.task); task['params'][field]='other'; ns,_,_,created,_,_=self.api(states={'080':task})
            self.assertTrue(ns['ensure_worker_upgrade_task']('local-01','new-target')); self.assertEqual(len(created),1)
        good=deepcopy(self.task); good.update(task_id='081',status='completed',completed_at=self.now.isoformat())
        ns,*_=self.api(states={'080':self.task,'081':good})
        self.assertEqual(ns['worker_update_retry_delay']('local-01',self.target,{'080':self.task,'081':good}),{})

    def test_native_admin_latch_remains_ahead_of_delay(self):
        ns,_,events,created,_,_=self.api()
        ns['persisted_worker_upgrade_intervention']=lambda *a:{'status':'ADMIN_RECOVERY_REQUIRED'}
        ns['record_worker_upgrade_intervention']=lambda *a:None
        ns['worker_update_retry_delay']=lambda *a:(_ for _ in ()).throw(AssertionError('must not run'))
        self.assertEqual(ns['ensure_worker_upgrade_task']('local-01','admin'),''); self.assertEqual(created,[])

    def test_diagnostic_sink_failure_never_releases_or_breaks_delay(self):
        for sink in ('read_jsonl_tail','append_task_generation'):
            ns,_,events,created,_,logs=self.api()
            ns[sink]=lambda *a,**k:(_ for _ in ()).throw(OSError('fixture-sink-down'))
            for _ in range(4):self.assertEqual(ns['ensure_worker_upgrade_task']('local-01','sink-error'),'')
            self.assertEqual(created,[]); self.assertEqual(len(logs),1)
            self.assertIn('terminal_update_retry_diagnostic_unavailable',logs[0][0])

    def test_rollback_byte_exact_and_untouched_execution_gates(self):
        base,composed=compose(); start=composed.index('def worker_update_retry_delay('); end=composed.index('def ensure_worker_upgrade_task(',start)
        restored=(composed[:start]+composed[end:]).replace(HOOK,'',1)
        self.assertEqual(restored,base); self.assertEqual(hashlib.sha256(restored.encode()).hexdigest(),BASE_SHA)
        old={n.name:ast.dump(n) for n in ast.parse(base).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        new={n.name:ast.dump(n) for n in ast.parse(composed).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        self.assertEqual([n for n in old if old[n]!=new[n]],['ensure_worker_upgrade_task'])
        self.assertEqual(composed,(HERE/'candidate_main.py').read_text())
        PROOFS['restored_preimage_sha256']=BASE_SHA

    def test_actual_postrelease_canonical077_080_local_replay(self):
        fixture=json.loads((HERE/'ACTUAL_FIXTURE.json').read_text()); self.target=tuple(fixture['target']); cases=[]
        for tid,task in fixture['tasks'].items():
            self.now=max(datetime.fromisoformat(task[k]) for k in ('timestamp','completed_at'))+timedelta(seconds=1)
            ns,states,events,created,_,_=self.api(states={tid:task}); fn=ns['ensure_worker_upgrade_task']
            self.assertEqual(fn('local-01','actual-postrelease'),''); self.assertEqual(fn('local-01','repeat'),'')
            self.assertEqual(created,[]); self.assertEqual(len(events),1)
            self.assertEqual(events[0]['proof_status'],'authenticated_canonical_terminal')
            deadline=events[0]['retry_not_before']; self.now=datetime.fromisoformat(deadline)
            name=fn('local-01','deadline'); self.assertEqual(fn('local-01','postrelease-repeat'),name); self.assertEqual(len(created),1)
            cases.append({'task_id':tid,'latest_task_commit_seq':task['_v8_commit_seq'],'proof_status':events[0]['proof_status'],
                'retry_not_before':deadline,'task_writes_during_delay':0,'tasks_at_deadline':1,'same_id_after_release':True})
        self.assertEqual([c['latest_task_commit_seq'] for c in cases],[2673,2676,2680,2687])
        PROOFS['actual_postrelease_replay']=cases


if __name__=='__main__':
    stream=io.StringIO(); result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    output=stream.getvalue(); print(output,end=''); (HERE/'TESTS.txt').write_text(output)
    (HERE/'VERIFICATION.json').write_text(json.dumps({'tests':result.testsRun,'passed':result.wasSuccessful(),'failures':len(result.failures),
        'errors':len(result.errors),'native_execution':'local AST with memory-only write sinks','live_api_calls':False,'proofs':PROOFS},indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
