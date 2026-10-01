"""Deterministic local tests with a real isolated canonical SQLite fixture."""
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid
import backoff_candidate as candidate

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent/'worker-v106/runtime-investigation/route/base/hub_main.py'
PROOFS={}


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='.test-backoff-',dir=HERE)
        self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
        self.inbox=self.root/'03_evidence/inbox'; self.inbox.mkdir(parents=True)
        (self.root/'14_ledgers').mkdir()
        self.db=self.root/'14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY, command_id TEXT, commit_sha256 TEXT)')
            c.execute('CREATE TABLE outbox(ledger_path TEXT, payload_json TEXT, payload_sha256 TEXT,commit_seq INTEGER,ordinal INTEGER)')
        self.now=datetime(2026,9,9,13,12,tzinfo=timezone.utc)
        self.target=('1.1.23.108','a'*64,'b'*64,'c'*64)
        self.task={'task_id':'080','task_type':'worker_self_update','target_node':'local-01','status':'failed',
                   'claimed_at':'2026-09-09T13:10:00.900000+00:00','completed_at':'2026-09-09T13:11:29+00:00',
                   'claim_id':'claim080','worker_generation':'generation106','lease_fencing_required':True,
                   'result_fence_status':'lease_fence_match','result_summary':'generic outer failure',
                   'params':dict(zip(('target_worker_version','package_hash','source_hash','manifest_identity_hash'),self.target))}
        self.doc={'schema_version':'worker_self_update_evidence_v2','task_type':'worker_self_update','task_id':'080',
                  'node_id':'local-01','current_runtime_instance_id':'generation106','current_runtime_source_hash':'d'*64,
                  'current_version':'1.1.23.106','started_at':'2026-09-09T13:10:00+00:00',
                  'finished_at':'2026-09-09T13:11:00+00:00','status_ok':False,'update_state':'STAGE_FAILED',
                  'activation_pending':False,'restart_after_result':False,'error':'The read operation timed out'}
        self.index={'event':'evidence_upload','task_id':'080','node_id':'local-01','evidence_type':'worker_self_update',
                    'evidence_id':'evidence080','stored_as':'evidence080.json','timestamp':'2026-09-09T13:11:10+00:00',
                    'producer_attestation':{'attestation_status':'VERIFIED','authenticated_scope':'node_bound',
                      'runtime_identity_match':True,'conflicts':[],'lineage':{'task_id':'080','claim_id':'claim080'},
                      'runtime_identity':{'runtime_instance_id':'generation106','runtime_source_hash':'d'*64,'worker_version':'1.1.23.106'},
                      'artifact_binding':{'hub_computed':True,'bound':True}}}
        self.seal()

    def seal(self,raw=None):
        raw=json.dumps(self.doc).encode() if raw is None else raw
        path=self.inbox/'evidence080.json'
        if path.is_symlink():path.unlink()
        path.write_bytes(raw); digest=hashlib.sha256(raw).hexdigest()
        self.index.update(size_bytes=len(raw),content_sha256=digest)
        self.index['producer_attestation']['artifact_binding']['artifact_sha256']=digest
        with sqlite3.connect(self.db) as c:
            c.execute('DELETE FROM commits'); c.execute('DELETE FROM outbox')
            for name,row,seq in (('tasks.jsonl',self.task,2685),('evidence_index.jsonl',self.index,2683)):
                row.update(_v8_commit_seq=seq,_v8_projection_ordinal=0,_v8_payload_sha256='e'*64,
                           _v8_command_id='fixture-'+str(seq),_v8_commit_sha256='f'*64)
                c.execute('INSERT INTO commits VALUES(?,?,?)',(seq,row['_v8_command_id'],row['_v8_commit_sha256']))
                c.execute('INSERT INTO outbox VALUES(?,?,?,?,?)',(str(self.root/'14_ledgers'/name),json.dumps(row),row['_v8_payload_sha256'],seq,0))

    def call(self,states=None,now=None):
        return candidate.self_update_transport_backoff('local-01',self.target,states or {'080':self.task},
                                                       lambda *_:self.index,self.inbox,now or self.now)

    def test_floorseconds_and_restart_stable_deadline(self):
        first=self.call(); self.assertEqual(first['retry_not_before'],'2026-09-09T13:21:29+00:00')
        self.assertEqual(first,self.call(now=self.now+timedelta(seconds=100)))
        self.assertEqual((first['source_task_commit_seq'],first['evidence_commit_seq'],first['source_claim_id']),(2685,2683,'claim080'))
    def test_precision_boundary_two_seconds_not_broader(self):
        self.doc['started_at']='2026-09-09T13:09:58.900000+00:00'; self.seal(); self.assertTrue(self.call())
        self.doc['started_at']='2026-09-09T13:09:58.899999+00:00'; self.seal(); self.assertEqual(self.call(),{})
    def test_finish_clock_boundary_two_seconds(self):
        self.doc['finished_at']='2026-09-09T13:11:12+00:00'; self.seal(); self.assertTrue(self.call())
        self.doc['finished_at']='2026-09-09T13:11:12.000001+00:00'; self.seal(); self.assertEqual(self.call(),{})
    def test_exact_deadline_reopens(self):
        self.assertEqual(self.call(now=datetime(2026,9,9,13,21,29,tzinfo=timezone.utc)),{})
    def test_identity_drift(self):
        for key in self.task['params']:
            with self.subTest(key=key):
                old=self.task['params'][key]; self.task['params'][key]='foreign'; self.assertEqual(self.call(),{}); self.task['params'][key]=old
    def test_generic_outer_is_not_error_evidence(self):
        self.assertTrue(self.call()); self.task['result_summary']='The read operation timed out'
        self.doc['error']='generic failed'; self.seal(); self.assertEqual(self.call(),{})
    def test_no_manifest_phase_invention(self):
        self.doc['target_version']='V1.1.23.108'; self.seal(); self.assertEqual(self.call()['reason'],'update_read_timeout')
    def test_positive_claim_active_is_not_touched(self):
        self.task['status']='running'; before=deepcopy(self.task); self.assertEqual(self.call(),{}); self.assertEqual(self.task,before)
    def test_newer_success_resets_throttle(self):
        good=deepcopy(self.task); good.update(status='completed',completed_at=self.now.isoformat())
        self.assertEqual(self.call(states={'080':self.task,'081':good}),{})
    def test_claim_generation_attestation_negatives(self):
        for key,value in (('claim_id','wrong'),('worker_generation','wrong'),('result_fence_status','legacy_claim_without_fence')):
            with self.subTest(key=key):
                old=self.task[key]; self.task[key]=value; self.seal(); self.assertEqual(self.call(),{}); self.task[key]=old; self.seal()
        self.index['producer_attestation']['authenticated_scope']='bootstrap'; self.seal(); self.assertEqual(self.call(),{})
    def test_physical_projection_forgery_is_not_accepted(self):
        self.task['_v8_commit_seq']=999; self.assertEqual(self.call(),{})
        self.seal(); self.index['_v8_payload_sha256']='0'*64; self.assertEqual(self.call(),{})
        self.seal()
        with sqlite3.connect(self.db) as c:c.execute("UPDATE commits SET commit_sha256='different'")
        self.assertEqual(self.call(),{})
    def test_evidence_bytes_path_and_symlink(self):
        p=self.inbox/'evidence080.json'; p.write_bytes(b'foreign'); self.assertEqual(self.call(),{})
        self.seal(); p.unlink(); p.symlink_to(self.inbox/'missing'); self.assertEqual(self.call(),{})
        self.index['stored_as']='../escape'; self.assertEqual(self.call(),{})
    def test_duplicate_nonfinite_oversize_json(self):
        for raw in (b'{"k":1,"k":2}',b'{"k":NaN}',b'[]',b'x'*1048577):
            self.seal(raw); self.assertEqual(self.call(),{})
    def test_bad_future_or_missing_timestamp_no_infinite_wait(self):
        for value in ('invalid','2099-01-01T00:00:00+00:00','2026-09-09T13:11:29'):
            self.task['completed_at']=value; self.seal(); self.assertEqual(self.call(),{})

    def api(self,preimage=False):
        tree=ast.parse((BASE if preimage else HERE/'candidate_main.py').read_text())
        names={'ensure_worker_upgrade_task','self_update_task_target','normalize_worker_version','next_task_id'}
        if not preimage:names.add('_transport_latest_index')
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        self.assertEqual({n.name for n in nodes},names)
        states={'080':self.task}; events=[]; created=[]; superseded=[]
        generic={'080':self.index}; indexes=[self.index]
        ns={'hashlib':hashlib,'json':json,'uuid':uuid,'ensure_failure_pattern_worker_self_update_cascade':lambda:None,
            'current_worker_manifest':lambda:dict(zip(('worker_version','package_hash','source_hash'),self.target[:3])),
            'current_worker_manifest_identity_hash':lambda:self.target[3],'worker_at_target_package':lambda *a:(False,'old106'),
            'persisted_worker_upgrade_intervention':lambda *a:{},'latest_task_states':lambda:states,
            'self_update_admin_intervention':lambda *a:{},'append_task_generation':events.append,
            'TASK_GENERATION_LEDGER':'generation','EVIDENCE_INDEX':'index','read_jsonl_tail':lambda path,**k:events if path=='generation' else indexes,
            'latest_evidence_by_task':lambda:generic,'EVIDENCE_INBOX':self.inbox,'_transport_time':candidate._transport_time,
            'self_update_transport_backoff':lambda *a:candidate.self_update_transport_backoff(*a,now=self.now),
            'worker_supports_self_update':lambda *a:True,'TASKS_LEDGER':'tasks','WORKER_PUBLIC_BASE_URL':'https://example.invalid',
            'now_iso':lambda:self.now.isoformat(),'supersede_self_update_task':lambda *a:superseded.append(a)}
        def append(path,row):
            self.assertEqual(path,'tasks'); created.append(deepcopy(row)); states[row['task_id']]=deepcopy(row)
        ns['append_jsonl']=append
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'native_api_selected','exec'),ns)
        self.api_namespace=ns
        self.api_indexes=indexes
        return ns['ensure_worker_upgrade_task'],states,events,created,superseded,generic

    def test_preimage_and_candidate_same_fixture_active_and_failed(self):
        before=deepcopy(self.task)
        for preimage in (True,False):
            label='preimage' if preimage else 'candidate'
            with self.subTest(version=label,case='active'):
                api,states,events,created,superseded,_=self.api(preimage)
                active=deepcopy(self.task); active.update(task_id='081',status='running',claim_id='claim081')
                states['081']=active; snapshot=deepcopy(states)
                self.assertEqual([api('local-01','active') for _ in range(3)],['081']*3)
                self.assertEqual(states,snapshot); self.assertEqual(created,[]); self.assertEqual(superseded,[])
                self.assertEqual([e['event'] for e in events],['task_generation_deduped']*3)
                PROOFS[label+'_active']={'return':'081','memory_tasks':0,'supersedes':0,'native_dedup_events':3}
            with self.subTest(version=label,case='failed'):
                api,states,events,created,superseded,_=self.api(preimage)
                results=[api('local-01','failed') for _ in range(3)]
                self.assertEqual(superseded,[]); self.assertEqual(self.task,before)
                if preimage:
                    self.assertTrue(results[0]); self.assertEqual(results,[results[0]]*3)
                    self.assertEqual(len(created),1)
                    self.assertEqual([e['event'] for e in events],['task_generation_task_created']+['task_generation_deduped']*2)
                else:
                    self.assertEqual(results,['']*3); self.assertEqual(created,[])
                    self.assertEqual([e['event'] for e in events],['task_generation_skipped'])
                PROOFS[label+'_failed']={'returns':results,'memory_tasks':len(created),'generation_events':[e['event'] for e in events]}

    def test_task_generation_sinks_before_and_after_deadline(self):
        api,states,events,created,superseded,_=self.api()
        for _ in range(5):self.assertEqual(api('local-01','wait'),'')
        self.assertEqual(len(events),1); fingerprint=events[0]['generation_id']
        self.now=datetime(2026,9,9,13,21,28,999999,tzinfo=timezone.utc)
        self.assertEqual(api('local-01','last-microsecond'),''); self.assertEqual(len(events),1)
        self.now+=timedelta(microseconds=1)
        task_id=api('local-01','deadline')
        for _ in range(5):self.assertEqual(api('local-01','post-release'),task_id)
        self.assertEqual(len(created),1); self.assertEqual(superseded,[])
        self.assertEqual(sum(e['generation_id']==fingerprint for e in events),1)
        self.assertEqual([e['event'] for e in events],['task_generation_skipped','task_generation_task_created']+['task_generation_deduped']*5)
        self.assertTrue(all(e['created_task_id']==task_id for e in events[1:]))
        self.assertNotIn('claim_id',created[0]); self.assertNotIn('worker_generation',created[0])
        PROOFS['deadline_release']={'memory_tasks':1,'cooldown_events':1,'native_create_events':1,'native_postrelease_dedup_events':5,'claim_minted':False}

    def test_preimage_restoration_and_only_expected_native_body_change(self):
        from build_backoff import BASE_SHA,HOOK
        self.assertEqual(hashlib.sha256(BASE.read_bytes()).hexdigest(),BASE_SHA)
        source=(HERE/'candidate_main.py').read_text(); base=BASE.read_text()
        start=source.index('def _transport_time('); end=source.index('def ensure_worker_upgrade_task(',start)
        restored=(source[:start]+source[end:]).replace('import os\nimport stat\nimport sqlite3\n','import os\n',1).replace(HOOK,'',1)
        self.assertEqual(restored,base)
        PROOFS['restored_preimage_sha256']=hashlib.sha256(restored.encode()).hexdigest()

    def test_typed_history_filters_wrong_claim_node_generation_and_postterminal(self):
        api,_,events,created,_,generic=self.api()
        bad=[]
        for field,value in (('node_id','other'),('timestamp','2026-09-09T13:11:30+00:00'),('_v8_commit_seq',2686)):
            row=deepcopy(self.index); row[field]=value; bad.append(row)
        row=deepcopy(self.index); row['producer_attestation']['lineage']['claim_id']='other'; bad.append(row)
        row=deepcopy(self.index); row['producer_attestation']['runtime_identity']['runtime_instance_id']='other'; bad.append(row)
        self.api_indexes.extend(bad)
        for row in bad:
            generic['080']=row
            self.assertEqual(api('local-01','later-foreign-evidence'),'')
        self.assertEqual(created,[]); self.assertEqual(len(events),1)
        self.api_indexes.pop(0)
        self.assertEqual(self.api_namespace['_transport_latest_index']('080',self.task),{})

    def test_native_api_repeat_wait_then_heartbeat_reopen_once(self):
        api,states,events,created,superseded,_=self.api(); before=deepcopy(self.task)
        self.assertEqual(api('local-01','heartbeat'),''); self.assertEqual(api('local-01','restart-heartbeat'),'')
        self.assertEqual(len(events),1); self.assertEqual(created,[]); self.assertEqual(superseded,[])
        self.now=datetime(2026,9,9,13,21,29,tzinfo=timezone.utc)
        name=api('local-01','reopen'); self.assertEqual(len(created),1)
        self.assertEqual(api('local-01','next-heartbeat'),name); self.assertEqual(len(created),1)
        self.assertNotIn('claim_id',created[0]); self.assertEqual(self.task,before)
    def test_native_api_active_claim081_unchanged(self):
        api,states,_,created,superseded,_=self.api(); active=deepcopy(self.task)
        active.update(task_id='081',status='running',claim_id='claim081',lease_expires_at='2026-09-09T13:29:45+00:00')
        states['081']=active; before=deepcopy(states)
        self.assertEqual(api('local-01','heartbeat'),'081'); self.assertEqual(states,before)
        self.assertEqual(created,[]); self.assertEqual(superseded,[])
    def test_native_api_finds_update_under_later_diagnostic(self):
        api,_,events,created,_,generic=self.api(); generic['080']={'evidence_type':'stale_current_task_recovery'}
        self.assertEqual(api('local-01','heartbeat'),''); self.assertEqual(len(events),1); self.assertEqual(created,[])
    def test_native_api_nonqualifying_failure_uses_existing_owner(self):
        self.doc['error']='package hash mismatch'; self.seal(); api,_,_,created,_,_=self.api()
        self.assertTrue(api('local-01','heartbeat')); self.assertEqual(len(created),1)


if __name__=='__main__':
    stream=io.StringIO(); suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    output=stream.getvalue(); print(output,end=''); (HERE/'BACKOFF_TESTS.txt').write_text(output)
    (HERE/'BACKOFF_VERIFICATION.json').write_text(json.dumps({'tests':result.testsRun,'failures':len(result.failures),
        'errors':len(result.errors),'passed':result.wasSuccessful(),'scope':'isolated SQLite, raw evidence, native API AST',
        'live_activation':False,'behavioral_proofs':PROOFS},indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
