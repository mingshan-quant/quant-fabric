"""Frozen blocked-reception adapter review. Local SQLite/mock API only."""
import ast
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

OUT=Path(__file__).resolve().parent;FT=OUT.parent.parent
SRC=FT/'factory-integration-20261008-b/formal-r3-reception'
OLD=FT/'formal-intake-20261008-r1/register_native_template.py'
def sha(b):return hashlib.sha256(b).hexdigest()
def save(n,v):(OUT/n).write_text(json.dumps(v,sort_keys=True,indent=2)+'\n')
def freeze():
    rows=[];(OUT/'originals').mkdir(exist_ok=False)
    for p in [SRC/n for n in ('native_reception.py','CANDIDATE.json','EVIDENCE_REFS.json','NATIVE_BOUND_REVIEW.json')]+[OLD]:
        b=p.read_bytes();(OUT/'originals'/p.name).write_bytes(b)
        rows.append({'source':str(p),'copy':'originals/'+p.name,'sha256':sha(b),'bytes':len(b)})
    save('INPUT_BINDING.json',{'inputs':rows,'fixed_source_sha256':rows[0]['sha256'],'production_native_execution':False})
    print(json.dumps({'fixed_source_sha256':rows[0]['sha256'],'inputs':len(rows)}))
def note(test,**data):
    p=OUT/'OBSERVATIONS.json';rows=json.loads(p.read_bytes()) if p.exists() else [];rows.append({'test':test,**data});save(p.name,rows)
    print('OBSERVATION '+json.dumps({'test':test,**data},sort_keys=True),flush=True)
def candidate():return json.loads((OUT/'originals/CANDIDATE.json').read_bytes())
def load_adapter():
    p=OUT/'originals/native_reception.py';s=importlib.util.spec_from_file_location('frozen_receiving_adapter',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

class MockNative:
    def __init__(self):self.calls=[];self.mutate_old=False;self.mutate_schema=False
    @contextmanager
    def write_txn(self,c):
        c.execute('BEGIN IMMEDIATE')
        try:yield
        except BaseException:c.rollback();raise
        else:c.commit()
    def create_task(self,c,**kw):
        self.calls.append(kw);c.execute('SAVEPOINT native_create_fixture')
        try:
            task='new_fixture';c.execute('INSERT INTO tasks(id,title,body,status,created_at,idempotency_key,assignee,max_runtime_seconds,max_retries) VALUES(?,?,?,?,?,?,?,?,?)',
                (task,kw['title'],kw['body'],kw.get('initial_status','running'),100,kw['idempotency_key'],kw.get('assignee'),kw['max_runtime_seconds'],kw['max_retries']))
            c.execute('INSERT INTO task_events(task_id,kind) VALUES(?,?)',(task,'created'))
            c.execute('INSERT INTO task_events(task_id,kind) VALUES(?,?)',(task,'blocked'))
            if self.mutate_old:c.execute('UPDATE tasks SET body=? WHERE id=?',('SYNTHETIC_OLD_MUTATION','t_9174d027'))
            if self.mutate_schema:c.execute('CREATE TABLE unexpected_fixture(x)')
            c.execute('RELEASE native_create_fixture');return task
        except BaseException:c.execute('ROLLBACK TO native_create_fixture');c.execute('RELEASE native_create_fixture');raise

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.m=load_adapter();cls.candidate=candidate();cls.tree=ast.parse((OUT/'originals/native_reception.py').read_text())
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=OUT);self.addCleanup(tmp.cleanup);self.base=Path(tmp.name)
        self.c=sqlite3.connect(self.base/'fixture.sqlite3',isolation_level=None);self.c.row_factory=sqlite3.Row;self.addCleanup(self.c.close)
        cols=[]
        for r in self.candidate['native_expected']['tasks_columns']:
            text='"'+r['name']+'" '+r['type']
            if r['pk']:text+=' PRIMARY KEY'
            if r['notnull']:text+=' NOT NULL'
            if r['dflt_value'] is not None:text+=' DEFAULT '+str(r['dflt_value'])
            cols.append(text)
        self.c.execute('CREATE TABLE tasks('+','.join(cols)+')')
        self.c.execute('CREATE TABLE task_events(id INTEGER PRIMARY KEY,task_id TEXT,kind TEXT)')
        self.c.execute('CREATE TABLE task_runs(id INTEGER PRIMARY KEY,task_id TEXT)')
        for task in self.m.OLD:self.c.execute('INSERT INTO tasks(id,title,body,status,created_at) VALUES(?,?,?,?,?)',(task,'SYNTHETIC_OLD_TITLE','SYNTHETIC_OLD_BODY','completed',1))
        self.body=json.loads(self.candidate['body_utf8']);self.body['metadata_not_execution_grant']={'native_max_runtime_seconds':300,'native_max_retries':1,'execution_caps':0}
        self.body=self.m.raw(self.body).decode();self.key='fixture-key';self.title='SYNTHETIC_RECEIVING';self.kb=MockNative()
    def reg(self,had=False,verify=lambda:None):return self.m.register(self.c,self.kb,self.body,self.key,self.title,had,verify)
    def seed(self,status='blocked',task='existing'):
        self.c.execute('INSERT INTO tasks(id,title,body,status,created_at,idempotency_key) VALUES(?,?,?,?,?,?)',(task,self.title,self.body,status,2,self.key))
    def verify_fixture(self):
        request=json.loads(self.body);request['scope']['Root']={'pointer':str(self.base/'root-pointer.json'),'path':str(self.base/'root.txt')}
        for p in ('root-pointer.json','root.txt'):(self.base/p).write_bytes(b'SYNTHETIC_ROOT_ONLY')
        root=request['scope']['Root'];root.update(pointer_sha256=sha((self.base/'root-pointer.json').read_bytes()),sha256=sha((self.base/'root.txt').read_bytes()))
        preimages={}
        for name in ('base_migration','original_owner_scope','pointer'):
            p=self.base/(name+'.json');p.write_bytes(b'SYNTHETIC_PREIMAGE_ONLY')
            preimages[name]={'path':str(p),'bytes':p.stat().st_size,'sha256':sha(p.read_bytes())}
        request['scope']['four_preimages']=preimages
        evidence=self.base/'evidence.json';evidence.write_bytes(b'SYNTHETIC_EVIDENCE')
        refs=[{'path':str(evidence),'bytes':evidence.stat().st_size,'sha256':sha(evidence.read_bytes())}]
        main=next(n for n in self.tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        fn=next(n for n in main.body if isinstance(n,ast.FunctionDef) and n.name=='verify')
        env={'request':request,'refs':refs,'Path':Path,'hashlib':hashlib,'denied':[]}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'<exact-frozen-verify>','exec'),env)
        return env['verify'],request,refs
    def test_01_all_state_duplicate_and_nonblocked_refused(self):
        for status in ('running','completed','failed','cancelled','queued','blocked'):
            self.c.execute('DELETE FROM tasks WHERE idempotency_key=?',(self.key,));self.seed(status)
            if status=='blocked':self.seed('completed','second')
            with self.assertRaises(AssertionError):self.reg()
            self.assertEqual(self.kb.calls,[])
        note(self._testMethodName,nonblocked_states_and_all_state_duplicate_refused=True)
    def test_02_prior_intent_without_row_and_exactblocked_reuse(self):
        with self.assertRaisesRegex(AssertionError,'intent_without_record'):self.reg(had=True)
        self.seed();r=self.reg(had=True);self.assertEqual(r[:2],('existing',False));self.assertEqual(self.kb.calls,[])
        self.assertEqual(len(self.m.rows_for(self.c,self.key)),1)
        note(self._testMethodName,prior_intent_no_row='STOP',exactblocked='NO_DUPLICATE')
    def test_03_actual_caller_300_1_metadata_caps0_and_blocked(self):
        self.reg();kw=self.kb.calls[0];self.assertEqual(kw['initial_status'],'blocked');self.assertIsNone(kw['assignee'])
        self.assertEqual((kw['max_runtime_seconds'],kw['max_retries']),(300,1));self.assertTrue(all(v==0 for v in json.loads(kw['body'])['caps'].values()))
        note(self._testMethodName,actual_adapter_kwargs=[300,1],stored_body_execution_caps=0,explicit_initial_status='blocked',default_running_not_used=True)
    def test_04_old_rows_schema_and_verify_failure_roll_back(self):
        baseline=self.m.old_rows(self.c)
        for mode in ('old','schema','verify'):
            self.kb=MockNative();self.kb.mutate_old=mode=='old';self.kb.mutate_schema=mode=='schema'
            def fail():raise AssertionError('SYNTHETIC_EVIDENCE_DRIFT')
            with self.assertRaises(AssertionError):self.reg(verify=fail if mode=='verify' else lambda:None)
            self.assertEqual(self.m.old_rows(self.c),baseline);self.assertEqual(self.m.rows_for(self.c,self.key),[])
        note(self._testMethodName,in_transaction_old_schema_verify_faults_roll_back=True,t0_t917_unchanged=True)
    def test_05_four_preimage_drift_is_not_verified(self):
        verify,request,refs=self.verify_fixture();verify();omitted=[]
        for role,ref in request['scope']['four_preimages'].items():
            Path(ref['path']).write_bytes(b'SYNTHETIC_DRIFT_CURRENT_PREIMAGE');verify();omitted.append(role)
        save('NR1_PREIMAGE_COUNTEREXAMPLE.json',{'id':'NR1','severity':'P2','drifted_actual_fixture_paths':omitted,'verify_returned_success':True,'real_Root_read':False})
        note(self._testMethodName,id='NR1',current_preimages_drifted_but_verify_passes=omitted)
    def test_06_preflight_old_hash_drift_fails_after_commit(self):
        preflight={task:self.m.digest(row) for task,row in self.m.old_rows(self.c).items()}
        self.c.execute('UPDATE tasks SET body=? WHERE id=?',('SYNTHETIC_BETWEEN_PREFLIGHT_AND_BEGIN',self.m.OLD[0]))
        task,created,oldhash=self.reg()
        with self.assertRaises(AssertionError):assert oldhash==preflight
        self.assertTrue(created);self.assertEqual(len(self.m.rows_for(self.c,self.key)),1);self.assertFalse(self.c.in_transaction)
        save('NR2_POSTCOMMIT_PREIMAGE_COUNTEREXAMPLE.json',{'id':'NR2','severity':'P2','preflight_old_row_hash_changed_before_BEGIN':True,'post_register_assertion_failed':True,'new_blocked_row_already_committed':True,'native_production_mutation':False})
        note(self._testMethodName,id='NR2',preflight_mismatch_fails_after_new_blocked_commit=True,not_rollback=True)
    def test_07_root_and_evidence_drift_are_rejected(self):
        verify,request,refs=self.verify_fixture();root=Path(request['scope']['Root']['path']);old=root.read_bytes();root.write_bytes(b'SYNTHETIC_DRIFT')
        with self.assertRaises(AssertionError):verify()
        root.write_bytes(old);Path(refs[0]['path']).write_bytes(b'CHANGED_EVIDENCE')
        with self.assertRaises(AssertionError):verify()
        note(self._testMethodName,declared_Root_and_evidence_checks_reject_drift=True)
    def test_08_commit_receipt_failure_no_new_row_on_reconciliation(self):
        intent=self.base/'submission-intent.json';self.m.fixed(intent,{'key':self.key,'outcome':'MAY_COMMIT_NO_BLIND_RETRY'})
        self.reg();receipt=self.base/'native-receipt.json';self.m.fixed(receipt,{'fixed':'SYNTHETIC_CONFLICT'})
        with self.assertRaises(AssertionError):self.m.fixed(receipt,{'other':'SYNTHETIC_AFTER_COMMIT'})
        self.assertTrue(intent.exists());self.assertEqual(len(self.m.rows_for(self.c,self.key)),1)
        calls=len(self.kb.calls);self.assertFalse(self.reg(had=True)[1]);self.assertEqual(len(self.kb.calls),calls)
        note(self._testMethodName,commit_receipt_ambiguity_preserves_intent=True,exact_row_reconciliation_does_not_recreate=True,immutable_receipt_conflict_still_requires_readback=True)
    def test_09_caps_or_native_source_drift_not_inside_verify(self):
        verify,request,refs=self.verify_fixture();request['caps']['model']=1;request['grant']=True;verify()
        self.body=self.m.raw(request).decode();self.reg(verify=verify)
        self.assertEqual(json.loads(self.m.rows_for(self.c,self.key)[0]['body'])['caps']['model'],1)
        fn=next(n for n in ast.walk(self.tree) if isinstance(n,ast.FunctionDef) and n.name=='verify')
        text=ast.unparse(fn);self.assertNotIn('origins',text);self.assertNotIn('body_sha256',text)
        save('NR3_BODY_GUARD_COUNTEREXAMPLE.json',{'id':'NR3','severity':'P2','synthetic_body_caps_model_1_grant_true_not_rejected':True,'row_still_blocked':True,'source_API_pins_rechecked_inside_verify':False,'actual_model_or_grant_call':False})
        note(self._testMethodName,id='NR3',synthetic_caps1_grant_true_body_accepted_as_blocked=True,native_source_pins_only_checked_once_outside_verify=True)

def test():
    def audit(event,args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system'):raise RuntimeError('EXTERNAL_EFFECT_FORBIDDEN')
        if event=='sqlite3.connect':assert str(args[0])==':memory:' or Path(str(args[0])).resolve().is_relative_to(OUT),'NON_FIXTURE_SQLITE'
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0]));mode,flags=args[1],args[2]
            writes=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(1|2|64|512|1024))
            if writes:assert p.resolve().is_relative_to(OUT),'WRITE_OUTSIDE_REVIEW'
            assert not str(p).startswith('/opt/quant-fabric'),'PRODUCTION_PATH_FORBIDDEN'
    sys.addaudithook(audit);r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    save('TEST_RESULT.json',{'cases':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'successful':r.wasSuccessful(),'all_SQLite_connections_owned_fixtures':True,'native_original_API_reexecuted':False})
    return 0 if r.wasSuccessful() else 1
def run():
    cmd=[sys.executable,'-B',str(OUT/'review.py'),'test'];save('INDEPENDENT_COMMAND.json',{'argv':cmd,'cwd':str(OUT),'isolated_SQLite_mock_only':True})
    with (OUT/'INDEPENDENT_RAW.txt').open('x') as f:
        f.write(repr(cmd)+'\n');f.flush();r=subprocess.run(cmd,cwd=OUT,stdout=f,stderr=subprocess.STDOUT,timeout=90)
    save('INDEPENDENT_EXIT.json',{'returncode':r.returncode,'raw_sha256':sha((OUT/'INDEPENDENT_RAW.txt').read_bytes())});print((OUT/'INDEPENDENT_RAW.txt').read_text());return r.returncode
def seal():
    b=json.loads((OUT/'INPUT_BINDING.json').read_bytes());post=[]
    for row in b['inputs']:post.append({'source':row['source'],'unchanged':sha(Path(row['source']).read_bytes())==row['sha256'],'frozen_copy_exact':sha((OUT/row['copy']).read_bytes())==row['sha256']})
    save('POSTCHECK.json',post);files=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and p.name!='EVIDENCE_MANIFEST.json' and '__pycache__' not in p.parts:
            raw=p.read_bytes();files.append({'path':str(p.relative_to(OUT)),'sha256':sha(raw),'bytes':len(raw)})
    save('EVIDENCE_MANIFEST.json',{'files':files,'native_production_registration_acceptance':False});print(json.dumps({'manifest_sha256':sha((OUT/'EVIDENCE_MANIFEST.json').read_bytes()),'files':len(files)}))
if __name__=='__main__':
    a=sys.argv[1]
    if a=='freeze':freeze()
    elif a=='run':sys.exit(run())
    elif a=='test':sys.exit(test())
    elif a=='seal':seal()
