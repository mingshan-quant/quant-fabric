"""Independent narrow recovery flow with fake transport and isolated ledger only."""
import contextlib
import copy
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
H = Path(__file__).resolve().parent
RUN = H.parent.parent
SOURCE = RUN/'worker161-repo-delivery/dryrun008-recovery-r2'
N = RUN/'worker161-candidate'
REPO = RUN.parent/'r72-research-continuation-20261002/main-docs'
sha = lambda x: hashlib.sha256(x).hexdigest()
(H/'inputs').mkdir(exist_ok=True)
for name in ['recovery008_r2.py','collect008_recovery_r2.py','FIXED_INPUTS.json','test_recovery008_r2.py']:
    (H/'inputs'/name).write_bytes((SOURCE/name).read_bytes())
sys.path.insert(0,str(H/'inputs'))
import recovery008_r2 as r
r.ORIGINAL = N
c, original = r.dependencies()
import collect008_recovery_r2 as col
col.c = c
AUDIT = []
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','ctypes.dlopen'):
        AUDIT.append(event); raise RuntimeError('offline_only')
    if event == 'sqlite3.connect' and args[0] != ':memory:':
        name = str(args[0]).removeprefix('file:').split('?')[0]
        if not Path(name).absolute().is_relative_to(H): raise RuntimeError('fixture_db_only')
    paths = []
    if event == 'open':
        p,mode,flags = args
        if isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND): paths=[p]
        if isinstance(p,(str,bytes,os.PathLike)) and str(p).startswith('/opt/quant-fabric'):
            raise RuntimeError('no_production_read')
    elif event in ('os.mkdir','os.remove','os.rmdir','os.chmod','os.utime','os.truncate'): paths=[args[0]]
    elif event in ('os.rename','os.link'): paths=list(args[:2])
    for p in paths:
        if not isinstance(p,int) and not Path(os.path.abspath(os.fsdecode(p))).is_relative_to(H):
            AUDIT.append('outside_write'); raise RuntimeError('review_scope_only')
sys.addaudithook(audit)
shutil._use_fd_functions = False

class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=H)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root/'worker161-candidate'; self.base.mkdir()
        self.here = self.root/'worker161-repo-delivery/dryrun008-recovery-r2'; self.here.mkdir(parents=True)
        for module,key,value in [(c,'ROOT',self.root),(c,'BASE',self.base),(r,'ORIGINAL',self.base),(r,'HERE',self.here),(col,'HERE',self.here),(r,'__file__',str(self.here/'recovery008_r2.py')),(col,'__file__',str(self.here/'collect008_recovery_r2.py'))]:
            self.patch(module,key,value)
        self.patch(r,'dependencies',return_value=(c,original))
        for name in ['recovery008_r2.py','collect008_recovery_r2.py']:
            (self.here/name).write_bytes((H/'inputs'/name).read_bytes())
        for d in ['14_ledgers','10_scripts','11_packages','09_configs','03_evidence/inbox']:
            (self.root/d).mkdir(parents=True,exist_ok=True)
        (self.base/'review').mkdir()
        (self.base/c.INPUT).write_bytes((N/c.INPUT).read_bytes())
        for name in ['results.json','maintenance-ingestion-161.json']:
            (self.base/'review'/name).write_bytes((H.parent/name).read_bytes())
        review_path=self.base/'review/maintenance-ingestion-161.json'
        fixture_review=json.loads(review_path.read_bytes());fixture_review['root']=str(self.root)
        review_path.write_bytes(c.encode(fixture_review))
        fixed = json.loads((H/'inputs/FIXED_INPUTS.json').read_bytes())
        raws = {n:(H/'predecessor'/n).read_bytes() for n in fixed['first_attempt']}
        m = json.loads(raws['dryrun-008.stdout']);m['manifest']['payload']=str(self.base/c.INPUT)
        raws['dryrun-008.stdout']=c.encode(m)
        intent=json.loads(raws['dryrun-008.intent.json'])
        intent['bindings']['review_sha256']=sha(review_path.read_bytes())
        raws['dryrun-008.intent.json']=c.encode(intent)
        result=json.loads(raws['dryrun-008.result.json']);result['stdout_sha256']=sha(raws['dryrun-008.stdout'])
        result['intent_sha256']=sha(raws['dryrun-008.intent.json']);result['bindings']=copy.deepcopy(intent['bindings'])
        raws['dryrun-008.result.json']=c.encode(result)
        for name,raw in raws.items(): (self.base/name).write_bytes(raw)
        fixed['first_attempt']={n:sha(b) for n,b in raws.items()}
        (self.here/'FIXED_INPUTS.json').write_bytes(c.encode(fixed))
        post=(H/'predecessor/POOL_OBSERVATION_POST_DRYRUN.json').read_bytes()
        (self.base/'POOL_OBSERVATION_POST_DRYRUN.json').write_bytes(post)
        self.review={'verdict':'QUALIFIED_EXACT008_POOL_CONVERGENCE_R2','reviewer_thread_id':'SYNTHETIC_NOT_A_REAL_QUALIFICATION','blocking_findings':[],'research_authorized':False,'paid_authorized':False,'qualified_modes':['dryrun','ingest'],'max_dryrun_attempts':1,'max_ingest_attempts':1,'runner_sha256':sha((self.here/'recovery008_r2.py').read_bytes()),'collector_sha256':sha((self.here/'collect008_recovery_r2.py').read_bytes()),'fixed_inputs_sha256':sha(c.encode(fixed))}
        self.write_review()
        self.generation=json.loads(raws['dryrun-008.intent.json'])['worker']['generation']
        self.worker={'timestamp':c.utc(),'worker_version':'1.1.23.161','package_hash':c.PACKAGE_SHA,'runtime_source_hash':c.SOURCE_SHA,'runtime_instance_id':self.generation,'startup_owner':'task_scheduler_worker_host','canonical_authoritative':True,'current_task':'','current_claim_id':''}
        self.pool={'workers':{'local-01':{'blockers':[]}},'status':'LEASE_CONTINUITY_PROOF_PENDING'}
        self.write_pool()
        (self.root/'14_ledgers/worker_upgrade_intervention_state.json').write_bytes(c.encode({'nodes':{}}))
        (self.root/'09_configs/quant_fabric_topology_v1.json').write_bytes(c.encode({}))
        (self.root/'11_packages/local-worker-client_windows_v1_manifest.json').write_bytes(c.encode({'worker_version':'V1.1.23.161','source_hash':c.SOURCE_SHA,'package_hash':c.PACKAGE_SHA}))
        gate=(REPO/'runtime/hub/worker_dispatch_gate.py').read_bytes()
        self.assertEqual(sha(gate),r.GATE_SHA)
        (self.root/'10_scripts/worker_dispatch_gate.py').write_bytes(gate)
        self.dbpath=self.root/'14_ledgers/v8_canonical_core.sqlite3'
        db=sqlite3.connect(self.dbpath)
        db.executescript('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,command_id TEXT,commit_sha256 TEXT,created_at TEXT); CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY,commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT,projected_at TEXT); CREATE INDEX bycommit ON outbox(commit_seq,ordinal);')
        db.execute('INSERT INTO commits VALUES(6662,?,?,?)',('original','a'*64,c.utc()));db.commit();db.close()
        realpin=c.pinned
        self.pin_calls=[]
        environment={c.SCOPE:c.PINS['scope'],c.OWNER:c.PINS['owner'],c.BOOT:c.PINS['bootstrap'],c.CLI:c.PINS['CLI'],self.root/'11_packages/local-worker-client_windows_v1.zip':c.PACKAGE_SHA,self.root/'11_packages/local-worker-client_windows_v1_manifest.json':c.MANIFEST_SHA}
        def pin(p,d):
            self.pin_calls.append((p,d))
            if p in environment:
                c.need(d==environment[p],'wrong_live_pin');return b'FIXTURE_ENVIRONMENT_ONLY'
            return realpin(p,d)
        self.patch(c,'pinned',side_effect=pin)
        self.preimage={p.name:p.read_bytes() for p in self.base.glob('dryrun-008.*')}
    def patch(self,obj,key,*a,**kw):
        p=patch.object(obj,key,*a,**kw);v=p.start();self.addCleanup(p.stop);return v
    def write_review(self):
        raw=c.encode(self.review);(self.here/'recovery-review.json').write_bytes(raw);self.review_sha=sha(raw)
    def write_pool(self):
        (self.root/'14_ledgers/latest_node_state.json').write_bytes(c.encode({'workers':{'local-01':self.worker}}))
        (self.root/'14_ledgers/durable_worker_autonomy_state.json').write_bytes(c.encode(self.pool))
    def fake(self,args,**kw):
        dry='--dry-run' in args
        self.assertEqual(args,original.command('dryrun' if dry else 'ingest'))
        m={'event':'safe_task_ingestion','dry_run':dry,'payload':str(self.base/c.INPUT),'source':'codex-factory-maintenance-20261009','errors':[],'post_write_confirmation_errors':[],'skipped':[],'ingested':[{'task_id':c.TASK}],'post_write_confirmations':[{'task_id':c.TASK,'ok':True,'canonical_found':True}],'canonical_transaction':None if dry else {'command_type':'task_ingestion','command_id':'task_ingestion:test-r2','commit_seq':6663,'commit_sha256':'b'*64,'projection':{'errors':[]}}}
        kw['stdout'].write(c.encode({'manifest':m}));return subprocess.CompletedProcess(args,0)
    def invoke(self,mode,side_effect=None):
        with patch.object(r.subprocess,'run',side_effect=side_effect or self.fake) as call,contextlib.redirect_stdout(io.StringIO()):
            result=r.run(mode,self.review_sha)
        return result,call.call_count
    def insert(self,seq,payload):
        db=sqlite3.connect(self.dbpath)
        db.execute('INSERT OR IGNORE INTO commits VALUES(?,?,?,?)',(seq,'task_ingestion:test-r2','b'*64,c.utc()))
        db.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?,?)',(str(seq),seq,0,str(self.root/'14_ledgers/tasks.jsonl'),'c'*64,json.dumps(payload),c.utc()))
        db.commit();db.close()
    def test_complete_flow_actual_gate_and_collector(self):
        self.assertFalse((self.here/'CANONICAL_BASELINE_ABSENCE.json').exists())
        self.assertEqual(self.invoke('dryrun'),(0,1))
        self.assertEqual(self.invoke('ingest'),(0,1))
        for p,d in [(c.SCOPE,c.PINS['scope']),(c.OWNER,c.PINS['owner']),(c.BOOT,c.PINS['bootstrap']),(c.CLI,c.PINS['CLI'])]: self.assertIn((p,d),self.pin_calls)
        self.insert(6663,dict(json.loads((self.base/c.INPUT).read_bytes()),status='pending'))
        intent=(self.here/'ingest-008-r2.intent.json').read_bytes()
        before=self.dbpath.read_bytes()
        with patch.object(r.subprocess,'run') as send,contextlib.redirect_stdout(io.StringIO()):
            col.collect(sha(intent));send.assert_not_called()
        out=json.loads((self.here/'NATIVE008-R2-6663-6663.json').read_bytes())
        self.assertEqual(out['actual_ingest_commit']['commit_seq'],6663)
        self.assertEqual(self.dbpath.read_bytes(),before)
        self.assertEqual(self.preimage,{p.name:p.read_bytes() for p in self.base.glob('dryrun-008.*')})
    def test_unknown_interrupt_no_retry(self):
        with self.assertRaises(KeyboardInterrupt):self.invoke('dryrun',KeyboardInterrupt('fixture'))
        self.assertTrue((self.here/'dryrun-008-r2.intent.json').exists())
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'already_attempted'):
            r.run('dryrun',self.review_sha)
        send.assert_not_called()
    def test_current_gate_refusal_prevents_intent(self):
        self.pool['workers']['local-01']['blockers']=['desired_runtime_identity_mismatch'];self.write_pool()
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'current_pool_gate_refuses'):r.run('dryrun',self.review_sha)
        send.assert_not_called();self.assertFalse((self.here/'dryrun-008-r2.intent.json').exists())
    def test_canonical_registration_claim_result_prevent_call(self):
        self.insert(6663,{'task_id':c.TASK,'status':'claimed'})
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'reference_found'):r.run('dryrun',self.review_sha)
        send.assert_not_called()
    def test_generation_drift_after_dryrun(self):
        self.assertEqual(self.invoke('dryrun'),(0,1))
        self.worker['runtime_instance_id']='different';self.write_pool()
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'generation_drift'):r.run('ingest',self.review_sha)
        send.assert_not_called()
    def test_lock_blocks_no_side_effect(self):
        with (self.base/'invocation008.lock').open('a') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with patch.object(r.subprocess,'run') as send,self.assertRaises(BlockingIOError):r.run('dryrun',self.review_sha)
            send.assert_not_called()
    def test_original_ingest_blocks(self):
        (self.base/'ingest-008.intent.json').write_text('{}')
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'original_ingest_exists'):r.run('dryrun',self.review_sha)
        send.assert_not_called()
    def test_old_input_hash_rejected(self):
        p=self.base/c.INPUT;p.write_bytes(p.read_bytes().replace(b'preflight-008',b'preflight-007'))
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'identity_mismatch'):r.run('dryrun',self.review_sha)
        send.assert_not_called()
    def test_dryrun_commit_is_unknown_no_ingest(self):
        def response(args,**kw):
            buf=io.BytesIO(); self.fake(args,**dict(kw,stdout=buf))
            v=json.loads(buf.getvalue());v['manifest']['canonical_transaction']={'commit_seq':6663}
            kw['stdout'].write(c.encode(v));return subprocess.CompletedProcess(args,0)
        self.assertEqual(self.invoke('dryrun',response),(2,1))
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'successful_bound'):r.run('ingest',self.review_sha)
        send.assert_not_called()
    def test_dryrun_repeat_and_binding_tamper_rejected(self):
        self.assertEqual(self.invoke('dryrun'),(0,1))
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'already_attempted'):r.run('dryrun',self.review_sha)
        send.assert_not_called()
        p=self.here/'dryrun-008-r2.intent.json';p.write_bytes(p.read_bytes()+b' ')
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'successful_bound'):r.run('ingest',self.review_sha)
        send.assert_not_called()
    def test_ingest_skip_is_unknown_and_never_repeated(self):
        self.assertEqual(self.invoke('dryrun'),(0,1))
        def skipped(args,**kw):
            buf=io.BytesIO();self.fake(args,**dict(kw,stdout=buf))
            out=json.loads(buf.getvalue());out['manifest'].update(ingested=[],skipped=[{'task_id':c.TASK,'reason':'task_id_seen'}],canonical_transaction=None)
            kw['stdout'].write(c.encode(out));return subprocess.CompletedProcess(args,0)
        self.assertEqual(self.invoke('ingest',skipped),(2,1))
        record=json.loads((self.here/'ingest-008-r2.result.json').read_bytes())
        self.assertFalse(record['qualified']);self.assertIn('skip',record['error'])
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'already_attempted'):r.run('ingest',self.review_sha)
        send.assert_not_called()
    def test_ingest_timeout_keeps_intent_reconcile_only(self):
        self.assertEqual(self.invoke('dryrun'),(0,1))
        self.assertEqual(self.invoke('ingest',subprocess.TimeoutExpired('fixture',120)),(2,1))
        record=json.loads((self.here/'ingest-008-r2.result.json').read_bytes())
        self.assertFalse(record['qualified']);self.assertEqual(record['error_type'],'TimeoutExpired')
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'already_attempted'):r.run('ingest',self.review_sha)
        send.assert_not_called()
    def test_dryrun_stdout_tamper_stops_ingest(self):
        self.assertEqual(self.invoke('dryrun'),(0,1))
        p=self.here/'dryrun-008-r2.stdout';p.write_bytes(p.read_bytes()+b' ')
        with patch.object(r.subprocess,'run') as send,self.assertRaisesRegex(ValueError,'identity_mismatch'):r.run('ingest',self.review_sha)
        send.assert_not_called()

stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Flow))
(H/'INDEPENDENT_FLOW_LOG.txt').write_text(stream.getvalue())
out={'success':result.wasSuccessful(),'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'audit_denials':AUDIT,'runner_sha256':sha((H/'inputs/recovery008_r2.py').read_bytes()),'collector_sha256':sha((H/'inputs/collect008_recovery_r2.py').read_bytes()),'no_baseline_receipt_used':True,'real_task_calls':0,'network_calls':0,'production_writes':0}
(H/'INDEPENDENT_FLOW_RESULTS.json').write_text(json.dumps(out,indent=2)+'\n')
print(stream.getvalue());print(json.dumps(out))
raise SystemExit(0 if result.wasSuccessful() and not AUDIT else 1)
