"""New synthetic WAL/typed/private feedback tests; no live services or network."""
import copy
from datetime import datetime,timezone
import hashlib
import importlib.util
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

HERE=Path(__file__).parent
V2=HERE.parent/'runtime-visibility-r2-20261006/candidate'
sys.path[:0]=[str(HERE/'candidate'),str(V2)]
import runtime_visibility as v
import readonly_sources as readers
import state_consumer as consumer
import reader_process
import state_feedback
import state_gateway

ORIGINAL=HERE.parent/'github-delivery-queue-r2-20261006/candidate/hub_github_delivery.py'
assert hashlib.sha256(ORIGINAL.read_bytes()).hexdigest()=='bcfecafc6cf8d87d4cd5ee8979f4c383b18b86fb84263be5bc64e8317d676f7f'
spec=importlib.util.spec_from_file_location('fixed_original_feedback_backend',ORIGINAL)
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
PIN='a'*64
EVENT='2026-10-06T00:00:00Z'

def query():
    return {'schema':consumer.QUERY_SCHEMA,'target':consumer.TARGET,'audience':consumer.AUDIENCE,
        'request':{'schema':v.REQUEST_SCHEMA,'mission':v.MISSION,'operation':v.OPERATION,
                   'request_id':'synthetic-state-1','issued_at':EVENT,'task_ids':['claimed-task']}}

class Fixture:
    def __init__(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-state-r3-offline-');self.root=Path(self.tmp.name).resolve()
        self.ledgers=self.root/'14_ledgers';self.ledgers.mkdir()
        self.db=self.ledgers/'v8_canonical_core.sqlite3'
        self.writer=sqlite3.connect(self.db);self.writer.execute('PRAGMA journal_mode=WAL');self.writer.execute('PRAGMA wal_autocheckpoint=0')
        self.writer.executescript('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,commit_sha256 TEXT,created_at TEXT);'
            'CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT);')
        self.add_task(1,'claimed')
        now=datetime.now(timezone.utc).isoformat()
        self.write('latest_node_state.json',{'workers':{'local-01':{'last_seen':now,'current_task':'claimed-task','current_claim_id':'claim-1',
            'current_mode':'light','auth_token':'SYNTHETIC_SECRET_NOT_A_CREDENTIAL'}}})
        self.write('research_program_state.json',{'generated_at':'2026-10-01T00:00:00Z','status':'WAITING','programs':[]})
        self.write('research_development_supply_state.json',{'generated_at':'2026-10-01T00:00:00Z','status':'HELD','next_consumer':'Hermes'})
        self.source=self.root/'readonly-reader';self.source.mkdir()
        for name in reader_process.ROLES:
            src=V2/name if name=='runtime_visibility.py' else HERE/'candidate'/name
            shutil.copyfile(src,self.source/name)
        self.binding={'schema':'quant-fabric/runtime-state-reader-binding/1','root':str(self.root),'source_dir':str(self.source),
            'python':sys.executable,'python_sha256':hashlib.sha256(Path(sys.executable).resolve().read_bytes()).hexdigest(),
            'modules':{name:hashlib.sha256((self.source/name).read_bytes()).hexdigest() for name in reader_process.ROLES}}
        for p in self.ledgers.iterdir():p.chmod(0o444)
        self.ledgers.chmod(0o555)
    def write(self,name,doc):(self.ledgers/name).write_text(json.dumps(doc))
    def add_task(self,seq,status):
        self.writer.execute('INSERT INTO commits VALUES(?,?,?)',(seq,PIN,EVENT))
        raw=json.dumps({'task_id':'claimed-task','status':status,'claim_id':'claim-1','timestamp':EVENT})
        self.writer.execute('INSERT INTO outbox VALUES(?,?,?,?,?)',(seq,0,str(self.ledgers/'tasks.jsonl'),hashlib.sha256(raw.encode()).hexdigest(),raw));self.writer.commit()
    def pre(self):
        now=readers.utc_now();data=dict.fromkeys(v.SERVICES,'active')
        return {'services':v.observation(data,source_version='synthetic_service_probe',source_hash=v.digest(data),
            source_hash_kind='OBSERVATION',observed_at=now,collected_at=now,event_at=now)}
    def response(self):return reader_process.run(self.binding,query(),bounded_runner=M.bounded_process,preobservations=self.pre())
    def hashes(self):return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.ledgers.iterdir()}
    def close(self):
        self.ledgers.chmod(0o755)
        for p in self.ledgers.iterdir():p.chmod(0o644)
        self.writer.close();self.tmp.cleanup()

class ReaderTests(unittest.TestCase):
    def setUp(self):self.f=Fixture();self.addCleanup(self.f.close)
    def test_existing_readable_readonly_wal_visible_no_three_file_change(self):
        before=self.f.hashes();result=self.f.response();after=self.f.hashes()
        self.assertEqual(before,after)
        self.assertEqual(result['snapshot']['canonical']['active_header_count'],1)
        self.assertEqual(result['snapshot']['canonical']['tasks'][0]['engine_status'],'UNKNOWN')
        self.assertEqual(result['snapshot']['canonical']['tasks'][0]['lifecycle_status'],'claimed')
        self.assertEqual(result['snapshot']['research']['programs']['freshness']['status'],'STALE')
        self.assertEqual(result['snapshot']['worker']['trading_mode'],'UNKNOWN')
        self.assertEqual(result['snapshot']['services'][0]['health'],'active')
        self.assertNotIn('SYNTHETIC_SECRET',json.dumps(result))
        self.assertIsNone(result['snapshot']['realized_net'])
        self.assertEqual(set(result['reader_sources']),reader_process.ROLES)
        self.assertEqual({p.name for p in self.f.source.iterdir()},reader_process.ROLES)
    def test_live_wal_transaction_consistent_across_writer_commit(self):
        script="""import sys,json
sys.path.insert(0,sys.argv[1])
from readonly_sources import readonly_connection
c,db,meta,wal=readonly_connection(sys.argv[2])
c.execute('BEGIN')
print(c.execute('SELECT commit_seq FROM commits ORDER BY commit_seq DESC LIMIT 1').fetchone()[0],flush=True)
sys.stdin.readline()
print(c.execute('SELECT commit_seq FROM commits ORDER BY commit_seq DESC LIMIT 1').fetchone()[0],flush=True)
c.rollback();c.close()
"""
        child=subprocess.Popen([sys.executable,'-B','-I','-S','-c',script,str(self.f.source),str(self.f.root)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(),'1')
            self.f.add_task(2,'running')
            child.stdin.write('continue\n');child.stdin.flush()
            stdout,stderr=child.communicate(timeout=5)
            self.assertEqual(stdout.strip(),'1');self.assertEqual(child.returncode,0);self.assertEqual(stderr,'')
        finally:
            if child.poll() is None:child.kill();child.communicate()
        fresh=self.f.response();self.assertEqual(fresh['snapshot']['canonical']['watermark']['commit_seq'],2)
        self.assertEqual(fresh['snapshot']['canonical']['tasks'][0]['lifecycle_status'],'running')
    def test_missing_sidecar_unknown_no_create_or_immutable_fallback(self):
        self.f.ledgers.chmod(0o755);Path(str(self.f.db)+'-shm').unlink();self.f.ledgers.chmod(0o555)
        before=self.f.hashes()
        with patch.object(readers.sqlite3,'connect',side_effect=AssertionError('NO_SQL_WITH_MISSING_SIDECAR')):
            got=readers.read_canonical_source(self.f.root)
        self.assertEqual(got['source']['status'],'UNKNOWN');self.assertEqual(before,self.f.hashes())
        self.assertFalse(Path(str(self.f.db)+'-shm').exists())
    def test_writable_profile_rejected_before_sql(self):
        self.f.ledgers.chmod(0o755)
        with patch.object(readers.sqlite3,'connect',side_effect=AssertionError('NO_SQL_IN_WRITABLE_PROFILE')):
            got=readers.read_canonical_source(self.f.root)
        self.assertEqual(got['source']['status'],'UNKNOWN')
        self.assertEqual(got['data']['diagnostic']['validation_reason'],'STRICT_READONLY_PROFILE_NOT_PRESENT')
    def test_zero_length_checkpointed_wal_is_supported_not_new_gate(self):
        self.f.writer.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        self.assertEqual(Path(str(self.f.db)+'-wal').stat().st_size,0)
        before=self.f.hashes();result=self.f.response()
        self.assertEqual(result['snapshot']['canonical']['watermark']['commit_seq'],1)
        self.assertEqual(result['snapshot']['canonical']['active_header_count'],1)
        self.assertEqual(before,self.f.hashes())
    def test_missing_schema_reports_native_code_not_zero(self):
        self.f.writer.execute('DROP TABLE outbox');self.f.writer.commit()
        result=self.f.response();self.assertIsNone(result['snapshot']['canonical']['active_header_count'])
        self.assertEqual(result['read_diagnostics'][0]['sqlite_error_code'],sqlite3.SQLITE_ERROR)
        self.assertEqual(result['read_diagnostics'][0]['sqlite_error_name'],'SQLITE_ERROR')
        self.assertNotIn('no such table',json.dumps(result))
    def test_actual_mapped_source_and_binary_pins_before_child(self):
        for field in ['module','python','extra','source_mapping']:
            binding=copy.deepcopy(self.f.binding)
            if field=='module':binding['modules']['readonly_sources.py']='b'*64
            elif field=='python':binding['python_sha256']='b'*64
            elif field=='source_mapping':binding['source_dir']=str(self.f.root)
            else:(self.f.source/'sqlite3.py').write_text('raise RuntimeError("SYNTHETIC_SHADOW")')
            with self.assertRaises(ValueError):reader_process.run(binding,query(),bounded_runner=lambda *a,**k:self.fail('CHILD_MUST_NOT_START'))
            if field=='extra':(self.f.source/'sqlite3.py').unlink()
    def test_wrong_target_operation_paths_schema_no_reader(self):
        for mutation in ['target','audience','path','sql','schema','operation']:
            doc=query()
            if mutation=='operation':doc['request']['operation']='execute_git_payload'
            elif mutation in ('target','audience','schema'):doc[mutation]='wrong'
            else:doc[mutation]='SYNTHETIC_NOT_EXECUTED'
            with patch.object(readers,'collect',side_effect=AssertionError('NO_READER_ON_BAD_QUERY')):
                with self.assertRaises(ValueError):consumer.consume(doc,root=self.f.root)
    def test_response_wrong_request_hash_time_authority_rejected(self):
        original=self.f.response()
        for key,value in [('request_id','other'),('business_identity','b'*64),('independent_acceptance',True),
                          ('collected_at','2026-10-07T00:00:00Z')]:
            bad=copy.deepcopy(original);bad[key]=value
            with self.assertRaises(ValueError):consumer.validate_response(query(),bad,readers.utc_now())
        bad=copy.deepcopy(original);bad['snapshot']['canonical']['active_header_count']=0
        with self.assertRaises(ValueError):consumer.validate_response(query(),bad,readers.utc_now())
        bad=copy.deepcopy(original);bad['status']='BOUNDED_STATE_OBSERVED'
        with self.assertRaisesRegex(ValueError,'STATE_RESPONSE_COVERAGE_LABEL'):consumer.validate_response(query(),bad,readers.utc_now())
        bad=copy.deepcopy(original);bad['snapshot']['realized_net']=0
        body=dict(bad['snapshot']);body.pop('snapshot_identity');bad['snapshot']['snapshot_identity']=v.digest(body)
        with self.assertRaisesRegex(ValueError,'STATE_RESPONSE_FINANCIAL_OR_WRITE_ASSERTION'):consumer.validate_response(query(),bad,readers.utc_now())


class LocalGit:
    """Original Git ABI, isolated bare LOCAL fixture only. Never SSH/network."""
    def __init__(self,root,queue):
        self.root=root;self.remote=root/'synthetic-feedback.git';self.cache=root/'synthetic-cache.git';self.pushes=0
        self.timeout_after_push=False
        for p in [self.remote,self.cache]:subprocess.run(['git','init','--bare','-q',str(p)],check=True)
        env={'GIT_AUTHOR_NAME':'synthetic','GIT_AUTHOR_EMAIL':'synthetic@invalid','GIT_COMMITTER_NAME':'synthetic','GIT_COMMITTER_EMAIL':'synthetic@invalid'}
        self.control=self.commit({'control/runtime-state.json':v.encoded(queue)},env)
        self.old_receipt='receipts/'+'a'*64+'.json';self.old_raw=b'{"synthetic_custody_only":true}\n'
        seed=self.commit({self.old_receipt:self.old_raw},env)
        self.run('push',M.REMOTE,seed+':refs/heads/'+M.FEEDBACK,limit=1024);self.pushes=0
    def run(self,*args,data=None,limit=65536,extra_env=None):
        actual=[str(self.remote) if x==M.REMOTE else x for x in args]
        env={**os.environ,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull,**(extra_env or {})}
        result=subprocess.run(['git','--git-dir='+str(self.cache),*actual],input=data,capture_output=True,env=env,timeout=5)
        if result.returncode:raise RuntimeError('SYNTHETIC_GIT_FAILURE')
        assert len(result.stdout)<=limit
        if args[0]=='push':
            self.pushes+=1
            if self.timeout_after_push:self.timeout_after_push=False;raise TimeoutError('SYNTHETIC_APPLIED_PUSH_UNKNOWN')
        return result.returncode,result.stdout
    def blob(self,commit,name):return self.run('show',commit+':'+name)[1]
    def ancestor(self,first,last):
        result=subprocess.run(['git','--git-dir='+str(self.cache),'merge-base','--is-ancestor',first,last],capture_output=True,timeout=5)
        return result.returncode==0
    def commit(self,files,env):
        self.run('read-tree','--empty')
        for name,raw in files.items():
            blob=self.run('hash-object','-w','--stdin',data=raw,limit=100)[1].decode().strip()
            self.run('update-index','--add','--cacheinfo','100644,'+blob+','+name)
        tree=self.run('write-tree',limit=100)[1].decode().strip()
        return self.run('commit-tree',tree,data=b'SYNTHETIC_ORIGINAL\n',extra_env=env,limit=100)[1].decode().strip()


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.f=Fixture();self.addCleanup(self.f.close)
        self.queue={'schema':'quant-fabric/github-delivery-queue/1','requests':[],'state_request':query()}
        self.git=LocalGit(self.f.root,self.queue)
        self.cfg={'enabled':True,'production_execution':False,'request_branch':'codex/synthetic-control',
            'request_path':'control/runtime-state.json','state_dir':str(self.f.root/'original-receiver-state')}
        self.calls=0
    def read(self,doc):self.calls+=1;return self.f.response()
    def poll(self,reader=None):
        with M.locked(Path(self.cfg['state_dir'])):
            return state_feedback.on_control_snapshot(M,self.git,self.cfg,self.queue,self.git.control,
                readonly_runner=self.read if reader is None else reader)
    def test_original_feedback_branch_business_source_scope_and_old_receipt(self):
        first=self.poll();self.assertEqual(first['status'],'STATE_RETURNED');self.assertEqual(self.calls,1)
        self.assertEqual(self.git.pushes,1)
        raw=self.git.blob(first['feedback_commit'],state_feedback.name_for(first['business_identity']))
        out=json.loads(raw);self.assertEqual(out['control_source']['commit'],self.git.control)
        self.assertEqual(out['response']['snapshot']['canonical']['query_scope']['requested_task_ids'],['claimed-task'])
        self.assertEqual(self.git.blob(first['feedback_commit'],self.git.old_receipt),self.git.old_raw)
        again=self.poll(reader=lambda doc:self.fail('NO_DUPLICATE_OBSERVATION'))
        self.assertEqual(again['status'],'ALREADY_RETURNED');self.assertEqual(again['feedback_commit'],first['feedback_commit'])
        self.assertEqual(self.git.pushes,1)
    def test_applied_push_unknown_recovers_without_new_read_or_push(self):
        self.git.timeout_after_push=True
        with self.assertRaises(TimeoutError):self.poll()
        self.assertEqual(self.calls,1);self.assertEqual(self.git.pushes,1)
        recovered=self.poll(reader=lambda doc:self.fail('NO_READ_AFTER_UNKNOWN_PUSH'))
        self.assertEqual(recovered['status'],'ALREADY_RETURNED');self.assertEqual(self.git.pushes,1)
    def test_ack_loss_after_confirmed_push_recovers_remote_witness(self):
        atomic=M.atomic
        def fail(path,raw):
            if path.parent.name=='published':raise OSError('SYNTHETIC_MARKER_ACK_FAILURE')
            return atomic(path,raw)
        with patch.object(M,'atomic',side_effect=fail):
            with self.assertRaises(OSError):self.poll()
        recovered=self.poll(reader=lambda doc:self.fail('NO_READ_AFTER_REMOTE_CONFIRMATION'))
        self.assertEqual(recovered['status'],'ALREADY_RETURNED');self.assertEqual(self.calls,1);self.assertEqual(self.git.pushes,1)
    def test_same_request_id_changed_business_bytes_conflict_no_read(self):
        self.poll();queue=copy.deepcopy(self.queue);queue['state_request']['request']['task_ids']=['other-task']
        self.git.control=self.git.commit({'control/runtime-state.json':v.encoded(queue)},
            {'GIT_AUTHOR_NAME':'synthetic','GIT_AUTHOR_EMAIL':'synthetic@invalid','GIT_COMMITTER_NAME':'synthetic','GIT_COMMITTER_EMAIL':'synthetic@invalid'})
        self.queue=queue
        with self.assertRaisesRegex(ValueError,'STATE_REQUEST_IDENTITY_CONFLICT'):self.poll(reader=lambda d:self.fail('NO_READ_ON_CONFLICT'))
    def test_missing_runner_and_no_state_request_are_explicit(self):
        got=state_feedback.on_control_snapshot(M,self.git,self.cfg,self.queue,self.git.control,readonly_runner=None)
        self.assertEqual(got['status'],'HELD');self.assertEqual(self.git.pushes,0)
        queue={'schema':'quant-fabric/github-delivery-queue/1','requests':[]}
        self.assertEqual(state_gateway.handle(M,self.git,self.cfg,queue,self.git.control),{'status':'NOT_REQUESTED'})
    def test_control_snapshot_mismatch_no_read_publish(self):
        bad=copy.deepcopy(self.queue);bad['state_request']['request']['task_ids']=[]
        with self.assertRaisesRegex(ValueError,'STATE_CONTROL_SNAPSHOT_MISMATCH'):
            state_feedback.on_control_snapshot(M,self.git,self.cfg,bad,self.git.control,readonly_runner=lambda d:self.fail('NO_READ'))
        self.assertEqual(self.git.pushes,0)
    def test_actual_gateway_lazy_service_probes_and_duplicate_return(self):
        cfg={**self.cfg,'readonly_state':self.f.binding};calls=[];actual=M.bounded_process
        def run(command,*args,**kwargs):
            if command[:2]==['/usr/bin/systemctl','is-active']:
                calls.append(command[-1]);return 0,b'active\n'
            return actual(command,*args,**kwargs)
        with patch.object(M,'bounded_process',side_effect=run):
            with M.locked(Path(cfg['state_dir'])):
                first=state_gateway.handle(M,self.git,cfg,self.queue,self.git.control)
            self.assertEqual(first['status'],'STATE_RETURNED');self.assertEqual(calls,list(v.SERVICES))
            with M.locked(Path(cfg['state_dir'])):
                duplicate=state_gateway.handle(M,self.git,cfg,self.queue,self.git.control)
            self.assertEqual(duplicate['status'],'ALREADY_RETURNED');self.assertEqual(calls,list(v.SERVICES))

if __name__=='__main__':unittest.main(verbosity=2)
