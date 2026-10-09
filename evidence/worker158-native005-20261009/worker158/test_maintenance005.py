"""Offline invocation/collection tests. All bootstrap execution is a test double."""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
sys.dont_write_bytecode=True
import maintenance005_common as c
import run_maintenance005 as runner
import collect_maintenance005_r2 as collector

OUT=Path(__file__).resolve().parent
EVIDENCE=OUT/'invocation-tests'
EVIDENCE.mkdir(exist_ok=True)
(EVIDENCE/'scratch').mkdir(exist_ok=True)
tempfile.tempdir=str(EVIDENCE/'scratch')
shutil._use_fd_functions=False
AUDIT=[]
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','ctypes.dlopen'):
        AUDIT.append(event); raise RuntimeError('offline_only')
    paths=[]
    if event=='open':
        path,mode,flags=args
        if isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND): paths=[path]
    elif event in ('os.mkdir','os.remove','os.rmdir','os.chmod','os.utime','os.truncate'): paths=[args[0]]
    elif event in ('os.rename','os.link'): paths=list(args[:2])
    elif event=='os.symlink': paths=[args[1]]
    for p in paths:
        if isinstance(p,int): continue
        if not Path(os.path.abspath(os.fsdecode(p))).is_relative_to(EVIDENCE):
            AUDIT.append('outside_test_write');raise RuntimeError('test_write_scope')
sys.addaudithook(audit)

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.base=self.root/'worker158';self.base.mkdir()
        (self.base/'review').mkdir()
        (self.root/'14_ledgers').mkdir()
        (self.root/'03_evidence/inbox').mkdir(parents=True)
        self.patch(c,'ROOT',self.root);self.patch(c,'BASE',self.base)
        for m,name in ((runner,'run_maintenance005.py'),(collector,'collect_maintenance005_r2.py')):
            (self.base/name).write_bytes((OUT/name).read_bytes());self.patch(m,'__file__',str(self.base/name))
        self.worker={'timestamp':c.utc(),'worker_version':'1.1.23.158','package_hash':c.PACKAGE_SHA,
                     'runtime_source_hash':c.SOURCE_SHA,'runtime_instance_id':'g158',
                     'startup_owner':'task_scheduler_worker_host','current_task':'','current_claim_id':''}
        (self.root/'14_ledgers/latest_node_state.json').write_bytes(c.encode({'workers':{'local-01':self.worker}}))
        payload=(OUT/c.INPUT).read_bytes();(self.base/c.INPUT).write_bytes(payload)
        self.pr={'verdict':'QUALIFIED_FIXED_WORKER_MAINTENANCE_CANDIDATE','package_sha256':c.PACKAGE_SHA,
            'manifest_sha256':c.MANIFEST_SHA,'source_hash':c.SOURCE_SHA,'publisher_sha256':c.PUBLISHER_SHA,
            'native_qualification_only':True,'formal_research_activation_authorized':False,
            'source_scope_qualified':True,'blocking_findings':[]}
        prraw=c.encode(self.pr);(self.base/'review/results.json').write_bytes(prraw);self.prsha=c.sha(prraw)
        self.review={'verdict':c.VERDICT,'reviewer_thread_id':'SYNTHETIC_REVIEWER_NOT_REAL_SIGNATURE',
            'pins':c.PINS,'entry':str(c.CLI),'root':str(c.ROOT),'approved_input_sha256':{c.INPUT:c.INPUT_SHA},
            'worker_package_sha256':c.PACKAGE_SHA,'worker_manifest_sha256':c.MANIFEST_SHA,
            'worker_source_sha256':c.SOURCE_SHA,'package_review_sha256':self.prsha,
            'blocking_findings':[],'Hermes_signature':False,'Registry_signature':False,
            'resource_grant':False,'research_or_trading_authorized':False}
        raw=c.encode(self.review);(self.base/'review/maintenance-ingestion-158.json').write_bytes(raw);self.reviewsha=c.sha(raw)
        self.dbpath=self.root/'14_ledgers/v8_canonical_core.sqlite3'
        db=sqlite3.connect(self.dbpath)
        db.executescript('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,command_id TEXT,commit_sha256 TEXT,created_at TEXT); CREATE TABLE outbox(outbox_id TEXT,commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT,projected_at TEXT);')
        db.execute('INSERT INTO commits VALUES(100,?,?,?)',('before','a'*64,c.utc()));db.commit();db.close()
        realpin=c.pinned
        pinned_environment={c.SCOPE:c.PINS['scope'],c.OWNER:c.PINS['owner'],c.BOOT:c.PINS['bootstrap'],c.CLI:c.PINS['CLI'],
            self.root/'11_packages/local-worker-client_windows_v1.zip':c.PACKAGE_SHA,
            self.root/'11_packages/local-worker-client_windows_v1_manifest.json':c.MANIFEST_SHA}
        def pin(path,expected):
            if path in pinned_environment:
                c.need(expected==pinned_environment[path],'wrong_environment_pin')
                return b'SYNTHETIC_FIXED_ENVIRONMENT'
            return realpin(path,expected)
        self.patch(c,'pinned',side_effect=pin)
    def patch(self,obj,key,*args,**kwargs):
        p=mock.patch.object(obj,key,*args,**kwargs);v=p.start();self.addCleanup(p.stop);return v
    def response(self,mode):
        return {'manifest':{'event':'safe_task_ingestion','dry_run':mode=='dryrun',
             'payload':str(c.BASE/c.INPUT),'source':'codex-factory-maintenance-20261009',
             'errors':[],'post_write_confirmation_errors':[],'skipped':[],'ingested':[{'task_id':c.TASK}],
             'post_write_confirmations':[{'task_id':c.TASK,'ok':True,'canonical_found':True}],
             'canonical_transaction':{'command_type':'task_ingestion','command_id':'task_ingestion:fixed005',
                                     'commit_seq':101,'commit_sha256':'b'*64,'projection':{'errors':[]}}}}
    def fake(self,args,**kwargs):
        mode='dryrun' if '--dry-run' in args else 'ingest'
        kwargs['stdout'].write(c.encode(self.response(mode)))
        return subprocess.CompletedProcess(args,0)
    def invoke(self,mode):
        with contextlib.redirect_stdout(io.StringIO()): return runner.run(mode,self.reviewsha)
    def prepare(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake) as call:
            self.assertEqual(self.invoke('dryrun'),0);self.assertEqual(self.invoke('ingest'),0)
        self.assertEqual(call.call_count,2)
        return c.sha((self.base/'ingest-005.intent.json').read_bytes())
    def insert(self,seq,payload,ledger='tasks.jsonl',digest='c'*64):
        db=sqlite3.connect(self.dbpath)
        db.execute('INSERT OR IGNORE INTO commits VALUES(?,?,?,?)',(seq,'task_ingestion:fixed005' if seq==101 else 'result', 'b'*64,c.utc()))
        raw=json.dumps(payload,ensure_ascii=False)
        db.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?,?)',(str(seq)+ledger,seq,0,str(self.root/'14_ledgers'/ledger),digest,raw,c.utc()))
        db.commit();db.close()
    def pending(self):
        return dict(json.loads((self.base/c.INPUT).read_bytes()),status='pending')
    def test_missing_review_no_call(self):
        (self.base/'review/maintenance-ingestion-158.json').unlink()
        with mock.patch.object(runner.subprocess,'run') as call, self.assertRaises(FileNotFoundError):self.invoke('dryrun')
        call.assert_not_called()
    def test_review_mutations(self):
        mutations=[('verdict','old003'),('reviewer_thread_id',c.BUILDER),('pins',dict(c.PINS,owner='0'*64)),
            ('approved_input_sha256',{'old003.json':c.INPUT_SHA}),('worker_source_sha256','0'*64),
            ('package_review_sha256','0'*64),('blocking_findings',['block']),('resource_grant',True)]
        for key,value in mutations:
            with self.subTest(key=key),self.assertRaises(ValueError):
                c.validate_review(dict(self.review,**{key:value}),self.pr,self.prsha)
    def test_hash_short_or_wrong(self):
        with self.assertRaises(ValueError):c.digest('a'*8)
        with self.assertRaises(ValueError):c.pinned(self.base/c.INPUT,'0'*64)
    def test_fresh_rejections(self):
        for delta in ({'worker_version':'1.1.23.157'},{'package_hash':'0'*64},{'runtime_source_hash':'0'*64},
                      {'current_task':'busy'},{'current_claim_id':'claimed'},{'startup_owner':'other'},
                      {'runtime_instance_id':''},{'worker_generation':'conflict'},
                      {'timestamp':(datetime.now(timezone.utc)-timedelta(seconds=121)).isoformat()},
                      {'timestamp':(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat()}):
            with self.subTest(delta=delta),self.assertRaises(ValueError):c.fresh(dict(self.worker,**delta))
    def test_missing_dryrun_no_call(self):
        with mock.patch.object(runner.subprocess,'run') as call,self.assertRaises(FileNotFoundError):self.invoke('ingest')
        call.assert_not_called()
    def test_success_and_duplicate_refusal(self):
        self.prepare()
        with mock.patch.object(runner.subprocess,'run') as call,self.assertRaisesRegex(ValueError,'prior_attempt'):self.invoke('ingest')
        call.assert_not_called()
    def test_unknown_preserved_no_retry(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake):self.invoke('dryrun')
        with mock.patch.object(runner.subprocess,'run',side_effect=subprocess.TimeoutExpired('fake',120)) as call:
            self.assertEqual(self.invoke('ingest'),2)
            with self.assertRaisesRegex(ValueError,'prior_attempt'):self.invoke('ingest')
            self.assertEqual(call.call_count,1)
        data=json.loads((self.base/'ingest-005.result.json').read_bytes())
        self.assertIn('UNKNOWN',data['state']);self.assertFalse(data['complete'])
    def test_generation_drift_no_call(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake):self.invoke('dryrun')
        self.worker['runtime_instance_id']='changed'
        (self.root/'14_ledgers/latest_node_state.json').write_bytes(c.encode({'workers':{'local-01':self.worker}}))
        with mock.patch.object(runner.subprocess,'run') as call,self.assertRaisesRegex(ValueError,'generation_changed'):self.invoke('ingest')
        call.assert_not_called()
    def test_wrong_response_skip_phase_task(self):
        for kind in ('skip','phase','task','errors'):
            d=self.response('ingest')
            if kind=='skip':d['manifest'].update(ingested=[],skipped=[{'task_id':c.TASK}])
            if kind=='phase':d['manifest']['dry_run']=True
            if kind=='task':d['manifest']['ingested'][0]['task_id']='old003'
            if kind=='errors':d['manifest']['post_write_confirmation_errors']=['bad']
            with self.subTest(kind=kind),self.assertRaises(ValueError):runner.accepted(c.encode(d),'ingest')
    def test_exact_bootstrap_command(self):
        args=runner.command('ingest')
        self.assertEqual(args[2],str(c.BOOT));self.assertIn(str(c.CLI),args)
        self.assertIn(str(c.BASE/c.INPUT),args);self.assertNotIn('--dry-run',args)
        self.assertEqual(runner.command('dryrun')[-1],'--dry-run')
        self.assertNotIn('003',str(c.BASE/c.INPUT));self.assertNotIn('v7.py',' '.join(args))
    def test_collector_long_raw_and_wrong_row_exclusion(self):
        intent=self.prepare();self.insert(101,self.pending())
        self.insert(102,{'task_id':'old003','note':c.TASK})
        native={'task_id':c.TASK,'status_ok':False,'system_executable_custody':{'verify':{'long':-2146762496,'hex':'0x800B0100'},'close':{'long':0},'ABI':{'size':88}}}
        raw=c.encode(native);(self.root/'03_evidence/inbox/005.json').write_bytes(raw)
        self.insert(103,{'task_id':c.TASK,'stored_as':'005.json','content_sha256':c.sha(raw),'size_bytes':len(raw)},'evidence_index.jsonl')
        before=c.sha(self.dbpath.read_bytes())
        with contextlib.redirect_stdout(io.StringIO()):collector.collect(intent)
        capture=json.loads((self.base/'NATIVE005-101-103.json').read_bytes())
        self.assertEqual(len(capture['rows']),2);self.assertEqual(capture['small_evidence_reports'][0]['raw_utf8'].encode(),raw)
        self.assertEqual(capture['rows'][0]['declared_payload_sha256'],'c'*64)
        self.assertNotEqual(capture['rows'][0]['projection_sha256'],'c'*64)
        self.assertEqual(c.sha(self.dbpath.read_bytes()),before)
    def test_unknown_readonly_reconcile(self):
        self.prepare();p=self.base/'ingest-005.result.json'
        result=json.loads(p.read_bytes());result.update(qualified=False,complete=False,canonical_commit=None);p.write_bytes(c.encode(result))
        self.insert(101,self.pending());intent=c.sha((self.base/'ingest-005.intent.json').read_bytes())
        with self.assertRaisesRegex(ValueError,'reconcile_flag'):collector.collect(intent)
        with contextlib.redirect_stdout(io.StringIO()):collector.collect(intent,True)
        self.assertEqual(json.loads((self.base/'NATIVE005-101-101.json').read_bytes())['actual_ingest_commit']['commit_seq'],101)
    def test_evidence_path_escape_rejected(self):
        row={'ledger_path':str(self.root/'14_ledgers/evidence_index.jsonl'),'commit_seq':101,
             'payload':{'stored_as':'../secret.json','content_sha256':'a'*64}}
        with self.assertRaisesRegex(ValueError,'unsafe_evidence'):collector.evidence([row])
    def test_readonly_db_write_denied(self):
        db=c.database()
        try:
            with self.assertRaises(sqlite3.OperationalError):db.execute('DELETE FROM commits')
        finally:db.close()
    def test_bad_range_rejected(self):
        db=c.database()
        try:
            with self.assertRaises(ValueError):collector.selected_rows(db,1,20002)
        finally:db.close()

if __name__=='__main__':
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    (EVIDENCE/'output.txt').write_text(stream.getvalue().replace(str(OUT),'$WORKER158'))
    summary={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
             'passed':result.wasSuccessful(),'audit_denials':AUDIT,'actual_bootstrap_calls':0,
             'ssh_calls':0,'network_calls':0,'production_writes':0,'independent_qualification_issued':False,
             'tested_at_utc':c.utc()}
    (EVIDENCE/'summary.json').write_bytes(c.encode(summary))
    print(json.dumps(summary))
    raise SystemExit(0 if result.wasSuccessful() and not AUDIT else 1)


