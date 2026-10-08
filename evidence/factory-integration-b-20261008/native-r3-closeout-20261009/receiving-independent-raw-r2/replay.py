"""Three exact NR1/NR2/NR3 predicates only; no native API/DB execution."""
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
from types import SimpleNamespace
import unittest

OUT=Path(__file__).resolve().parent;FT=OUT.parent.parent
SRC=FT/'factory-integration-20261008-b/formal-r3-reception';R1=OUT.parent/'native-reception-r1'
PIN='fbb66706c5e25458f858fcd3f76fb650ed10b67650f1cad740095b5270db6d83'
def sha(b):return hashlib.sha256(b).hexdigest()
def save(n,v):(OUT/n).write_text(json.dumps(v,sort_keys=True,indent=2)+'\n')
def freeze():
    (OUT/'originals').mkdir(exist_ok=False);rows=[]
    for name in ('native_reception.py','CANDIDATE.json','EVIDENCE_REFS.json','NATIVE_PREFLIGHT_FIXED.json'):
        b=(SRC/name).read_bytes();(OUT/'originals'/name).write_bytes(b);rows.append({'path':name,'sha256':sha(b),'bytes':len(b)})
    assert rows[0]['sha256']==PIN
    for name in ('RESULT.json','TEST_RESULT.json','INDEPENDENT_RAW.txt','NR1_PREIMAGE_COUNTEREXAMPLE.json','NR2_POSTCOMMIT_PREIMAGE_COUNTEREXAMPLE.json','NR3_BODY_GUARD_COUNTEREXAMPLE.json'):
        (OUT/'originals'/('R1_'+name)).write_bytes((R1/name).read_bytes())
    save('INPUT_BINDING.json',{'source_sha256':PIN,'inputs':rows,'R1_manifest_sha256':sha((R1/'EVIDENCE_MANIFEST.json').read_bytes())})

def load(name,p):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def observations(v):
    p=OUT/'OBSERVATIONS.json';rows=json.loads(p.read_bytes()) if p.exists() else [];rows.append(v);save(p.name,rows);print(json.dumps(v,sort_keys=True),flush=True)

class Replays(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m=load('frozen_native_reception_r2',OUT/'originals/native_reception.py')
        cls.base=load('prior_owned_sqlite_helpers',R1/'review.py');cls.base.OUT=OUT
        cls.tree=ast.parse((OUT/'originals/native_reception.py').read_text())
        main=next(n for n in cls.tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        cls.verify_node=next(n for n in main.body if isinstance(n,ast.FunctionDef) and n.name=='verify')
        call=next(n for n in ast.walk(main) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='register')
        expected=next(k.value for k in call.keywords if k.arg=='expected_old_hashes')
        assert ast.unparse(expected)=="preflight['old_task_row_hashes']"
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=OUT);self.addCleanup(self.temp.cleanup);self.p=Path(self.temp.name)
        self.c=sqlite3.connect(self.p/'fixture.sqlite3',isolation_level=None);self.c.row_factory=sqlite3.Row;self.addCleanup(self.c.close)
        candidate=json.loads((OUT/'originals/CANDIDATE.json').read_bytes());cols=[]
        for r in candidate['native_expected']['tasks_columns']:
            text='"'+r['name']+'" '+r['type']
            if r['pk']:text+=' PRIMARY KEY'
            if r['notnull']:text+=' NOT NULL'
            if r['dflt_value'] is not None:text+=' DEFAULT '+str(r['dflt_value'])
            cols.append(text)
        self.c.execute('CREATE TABLE tasks('+','.join(cols)+')');self.c.execute('CREATE TABLE task_events(id INTEGER PRIMARY KEY,task_id TEXT,kind TEXT)');self.c.execute('CREATE TABLE task_runs(id INTEGER PRIMARY KEY,task_id TEXT)')
        for task in self.m.OLD:self.c.execute('INSERT INTO tasks(id,title,body,status,created_at) VALUES(?,?,?,?,?)',(task,'SYNTHETIC_TITLE','SYNTHETIC_BODY','completed',1))
        self.kb=self.base.MockNative();self.before={t:self.m.digest(r) for t,r in self.m.old_rows(self.c).items()}
        self.request=json.loads(candidate['body_utf8']);self.refs=[];expected={'origins':{}};mods=[]
        for index in range(2):
            p=self.p/('api'+str(index)+'.py');p.write_bytes(('SYNTHETIC_API_'+str(index)).encode());name='fixture_api_'+str(index)
            mods.append(SimpleNamespace(__name__=name,__file__=str(p)));expected['origins'][name]={'path':str(p),'sha256':sha(p.read_bytes())}
        root=self.p/'root.txt';pointer=self.p/'root-pointer.json';root.write_bytes(b'SYNTHETIC_ROOT');pointer.write_bytes(b'SYNTHETIC_ROOT_POINTER')
        self.request['scope']['Root']={'path':str(root),'sha256':sha(root.read_bytes()),'pointer':str(pointer),'pointer_sha256':sha(pointer.read_bytes())}
        pre={}
        for name in ('active_root','base_migration','original_owner_scope','pointer'):
            p=pointer if name=='active_root' else self.p/(name+'.json')
            if name!='active_root':p.write_bytes(b'SYNTHETIC_PREIMAGE')
            pre[name]={'path':str(p),'bytes':len(p.read_bytes()),'sha256':sha(p.read_bytes())}
        self.request['scope']['four_preimages']=pre
        self.env={'HERE':OUT/'originals','CANDIDATE_SHA256':self.m.CANDIDATE_SHA256,'REFS_SHA256':self.m.REFS_SHA256,
            'hashlib':hashlib,'Path':Path,'request':self.request,'refs':self.refs,'kb':mods[0],'kbc':mods[1],'expected':expected,'denied':[]}
        exec(compile(ast.Module(body=[self.verify_node],type_ignores=[]),'<exact-r2-verify>','exec'),self.env)
        self.verify=self.env['verify'];self.verify()
    def register(self):return self.m.register(self.c,self.kb,self.m.raw(self.request).decode(),'fixture-key','SYNTHETIC_BLOCKED',False,self.verify,expected_old_hashes=self.before)
    def test_NR1_all_four_current_preimage_drift_aborts_before_create(self):
        roles=[]
        for role,r in self.request['scope']['four_preimages'].items():
            p=Path(r['path']);original=p.read_bytes();p.write_bytes(b'X'*len(original))
            with self.assertRaises(AssertionError):self.register()
            self.assertEqual(self.kb.calls,[]);self.assertEqual(self.m.rows_for(self.c,'fixture-key'),[]);p.write_bytes(original);roles.append(role)
        observations({'predicate':'NR1','closed':True,'four_roles':roles,'no_create_on_drift':True})
    def test_NR2_preflight_old_hash_checked_inside_BEGIN_before_create(self):
        self.c.execute('UPDATE tasks SET body=? WHERE id=?',('SYNTHETIC_POST_PREFLIGHT_DRIFT',self.m.OLD[0]));drifted=self.m.old_rows(self.c)
        with self.assertRaisesRegex(AssertionError,'old_preflight_drift_before_create'):self.register()
        self.assertEqual(self.kb.calls,[]);self.assertEqual(self.m.rows_for(self.c,'fixture-key'),[]);self.assertEqual(self.m.old_rows(self.c),drifted)
        self.assertFalse(self.c.in_transaction)
        observations({'predicate':'NR2','closed':True,'actual_main_supplies_preflight_old_hashes':True,'create_calls':0,'external_old_drift_not_reverted':True})
    def test_NR3_caps_candidate_refs_and_source_pins_checked_each_verify(self):
        self.request['caps']['model']=1
        with self.assertRaisesRegex(AssertionError,'nonzero_execution_caps'):self.register()
        self.request['caps']['model']=0;self.request['grant']=True
        with self.assertRaisesRegex(AssertionError,'not_receiving_only'):self.register()
        self.request['grant']=False
        for name in ('CANDIDATE.json','EVIDENCE_REFS.json'):
            p=OUT/'originals'/name;original=p.read_bytes();p.write_bytes(original+b' ')
            try:
                with self.assertRaises(AssertionError):self.register()
            finally:p.write_bytes(original)
        for module in (self.env['kb'],self.env['kbc']):
            p=Path(module.__file__);original=p.read_bytes();p.write_bytes(original+b'X')
            with self.assertRaisesRegex(AssertionError,'native_source_drift'):self.register()
            p.write_bytes(original)
        self.assertEqual(self.kb.calls,[]);self.assertEqual(self.m.rows_for(self.c,'fixture-key'),[])
        fn=next(n for n in self.tree.body if isinstance(n,ast.FunctionDef) and n.name=='register')
        verify_calls=[n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='verify']
        create=next(n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='create_task')
        self.assertEqual(len(verify_calls),2);self.assertLess(min(n.lineno for n in verify_calls),create.lineno);self.assertGreater(max(n.lineno for n in verify_calls),create.lineno)
        observations({'predicate':'NR3','closed':True,'caps_and_grant_refused':True,'candidate_refs_both_api_source_drifts_refused':True,'verify_at_entry_and_precommit':True})

def test():
    def audit(event,args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system'):raise RuntimeError('NO_EXTERNAL_EFFECT')
        if event=='sqlite3.connect':assert Path(str(args[0])).resolve().is_relative_to(OUT),'NO_NATIVE_DB'
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0]));mode,flags=args[1],args[2];writes=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(1|2|64|512|1024))
            if writes:assert p.resolve().is_relative_to(OUT),'OWN_OUTPUT_ONLY'
            assert not str(p).startswith('/opt/quant-fabric'),'NO_PRODUCTION_READ'
    sys.addaudithook(audit);r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Replays))
    save('TEST_RESULT.json',{'fixed_predicate_cases':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'successful':r.wasSuccessful(),'native_run':False});return 0 if r.wasSuccessful() else 1
def run():
    cmd=[sys.executable,'-B',str(OUT/'replay.py'),'test'];save('COMMAND.json',{'argv':cmd,'cwd':str(OUT),'scope':'ONLY_NR1_NR2_NR3'})
    with (OUT/'RAW.txt').open('x') as f:
        f.write(repr(cmd)+'\n');f.flush();r=subprocess.run(cmd,cwd=OUT,stdout=f,stderr=subprocess.STDOUT,timeout=60)
    save('EXIT.json',{'returncode':r.returncode,'raw_sha256':sha((OUT/'RAW.txt').read_bytes())});print((OUT/'RAW.txt').read_text());return r.returncode
def seal():
    b=json.loads((OUT/'INPUT_BINDING.json').read_bytes())
    for row in b['inputs']:assert sha((OUT/'originals'/row['path']).read_bytes())==row['sha256']
    assert sha((SRC/'native_reception.py').read_bytes())==PIN
    assert sha((R1/'EVIDENCE_MANIFEST.json').read_bytes())==b['R1_manifest_sha256']
    save('POSTCHECK.json',{'fixed_R2_source_and_inputs_unchanged':True,'R1_reds_and_manifest_preserved':True,'no_author_edits_or_native_runs':True})
    files=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and p.name!='EVIDENCE_MANIFEST.json' and '__pycache__' not in p.parts:
            raw=p.read_bytes();files.append({'path':str(p.relative_to(OUT)),'bytes':len(raw),'sha256':sha(raw)})
    save('EVIDENCE_MANIFEST.json',{'files':files,'no_grant_or_formal_acceptance':True});print(json.dumps({'manifest_sha256':sha((OUT/'EVIDENCE_MANIFEST.json').read_bytes()),'files':len(files)}))
if __name__=='__main__':
    a=sys.argv[1]
    if a=='freeze':freeze()
    elif a=='run':sys.exit(run())
    elif a=='test':sys.exit(test())
    elif a=='seal':seal()
