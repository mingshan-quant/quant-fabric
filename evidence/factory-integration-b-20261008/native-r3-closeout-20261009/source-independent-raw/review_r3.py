"""Exact inspect-only successor review, offline fixtures and immutable Git inputs."""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path,PurePosixPath
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

OUT=Path(__file__).resolve().parent;BASE=OUT.parent;R2=BASE/'r2';FT=BASE.parent
REPO=FT/'github-intake-contract-worktree';D=OUT/'delivery'
META='fe52f1264d4b8005ea01457b4471393281d621d3';PAYLOAD='bc9a3082d3035cc34027ab89472f67afbeaa0928'
NS='evidence/source-namespace-runtime-r3-20261009';PIN='deff66b87edb907773428eb971d6ecad75061cd1bfa397a84399066fa89c50be'
def sha(b):return hashlib.sha256(b).hexdigest()
def save(name,v):(OUT/name).write_text(json.dumps(v,sort_keys=True,indent=2)+'\n')
def put(p,b):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
def git(c,p):return subprocess.run(['git','show',c+':'+p],cwd=REPO,capture_output=True,check=True).stdout
def loadmod(name,p):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def freeze():
    if (OUT/'INPUT_BINDING.json').exists():raise RuntimeError('ALREADY_FROZEN')
    raw=git(META,NS+'/delivery-manifest.json');assert sha(raw)==PIN;m=json.loads(raw);total=0
    assert m['commit']==PAYLOAD and m['total_files']==12
    for r in m['files']:
        b=git(PAYLOAD,r['path']);assert sha(b)==r['sha256'] and len(b)==r['size_bytes']
        put(D/PurePosixPath(r['path']).relative_to(NS),b);total+=len(b)
    assert total==132394;put(D/'delivery-manifest.json',raw);put(D/'PAYLOAD_READBACK.json',git(META,NS+'/PAYLOAD_READBACK.json'))
    oldidx={r['materialize_relative']:r for r in json.loads((R2/'delivery/SOURCE_INDEX.json').read_bytes())['runtime_files']}
    newidx=json.loads((D/'SOURCE_INDEX.json').read_bytes())['runtime_files'];assert len(newidx)==49
    assert set(oldidx)=={r['materialize_relative'] for r in newidx}
    closed=[]
    for r in newidx:
        name=r['materialize_relative'];old=oldidx[name]
        if name=='namespace_installer.py':body=(D/'namespace_installer.py').read_bytes();unchanged=False
        else:
            assert r==old,(name,'REFERENCE_IDENTITY_DRIFT')
            body=(BASE/'members'/name).read_bytes();unchanged=True
        assert sha(body)==r['sha256']
        closed.append({'member':name,'bytes':len(body),'sha256':sha(body),'R2_reference_identical':unchanged,
                       'reference':r,'frozen_body_path':str(D/'namespace_installer.py' if not unchanged else BASE/'members'/name)})
    assert sum(r['R2_reference_identical'] for r in closed)==48
    a=ast.parse((R2/'delivery/namespace_installer.py').read_bytes());b=ast.parse((D/'namespace_installer.py').read_bytes());diff=[]
    for n in a.body:
        if isinstance(n,ast.FunctionDef):
            nn=next(v for v in b.body if isinstance(v,ast.FunctionDef) and v.name==n.name)
            if ast.dump(n,include_attributes=False)!=ast.dump(nn,include_attributes=False):diff.append(n.name)
    assert diff==['inspect']
    olddef=json.loads((R2/'delivery/INSTALLATION_DEFINITION.json').read_bytes());newdef=json.loads((D/'INSTALLATION_DEFINITION.json').read_bytes())
    stable={k:olddef[k]==newdef[k] for k in ('consumer_migration_scope','readonly_entry_contract','accepted_manifest_required_fields')};assert all(stable.values())
    prior=(R2/'EVIDENCE_MANIFEST.json').read_bytes();assert sha(prior)=='73ef24906dfe175837e93f52b9c7491136638ea17a9b41feabd7d29fcaa0f34e'
    for name in ('EVIDENCE_MANIFEST.json','CRT_R2_F1_COUNTEREXAMPLE.json','INDEPENDENT_RAW.txt','RESULT.json','REPORT.md','CLOSEOUT.md'):
        put(OUT/'preserved-r2'/name,(R2/name).read_bytes())
    save('VERIFIED_49_MEMBER_CLOSURE.json',closed)
    save('DIFF_SCOPE.json',{'changed_functions':diff,'unchanged_stage_retire':True,'unchanged_authority_definitions':stable,'unchanged_reference_rows_and_bodies':48})
    save('INPUT_BINDING.json',{'metadata':META,'payload':PAYLOAD,'manifest_sha256':PIN,'files':12,'bytes':total,
        'installer_sha256':sha((D/'namespace_installer.py').read_bytes()),'R2_manifest_sha256':sha(prior),
        'R1_manifest_sha256':sha((BASE/'EVIDENCE_MANIFEST.json').read_bytes()),
        'namespace_R3_manifest_sha256':sha((FT/'cloud-namespace-independent-b1/r3/EVIDENCE_MANIFEST.json').read_bytes()),
        'no_checkout_source_edit_native_or_signature':True})
    print(json.dumps({'delivery_files':12,'bytes':total,'members':49,'unchanged_references_and_bodies':48,'changed_function':'inspect'}))

def fixture_rename(s,t):
    if os.path.lexists(t):raise FileExistsError(str(t))
    os.rename(s,t)
def note(test,**v):
    p=OUT/'OBSERVATIONS.json';rows=json.loads(p.read_bytes()) if p.exists() else [];rows.append({'test':test,**v});save(p.name,rows)
    print('OBSERVATION '+json.dumps({'test':test,**v},sort_keys=True),flush=True)

def independent(n):
    class Tests(unittest.TestCase):
        def setUp(self):
            tmp=tempfile.TemporaryDirectory(dir=OUT/'tmp');self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
            self.parent=self.root/n.PARENT;self.parent.mkdir(parents=True,mode=0o700);(self.root/'09_configs').mkdir()
            (self.root/'09_configs/research_programs_v1.json').write_bytes(b'{"development_supply":{}}')
            self.members={'source/synthetic.py':b'# SYNTHETIC_RETIRE_ONLY\n'};self.pins={k:sha(v) for k,v in self.members.items()}
            r=n.stage(self.root,self.members,self.pins,n.parent_identity(self.parent));self.j=self.parent/r['journal']
        def snapshot(self):
            return {str(p.relative_to(self.j)):(p.read_bytes(),n.file_state(p.stat())) for p in self.j.rglob('*') if p.is_file()}
        def assert_inspect_only(self):
            before=self.snapshot()
            with patch.object(n,'no_replace',side_effect=AssertionError('inspect must not move')),patch.object(n,'durable',side_effect=AssertionError('inspect must not write')):
                r=n.inspect(self.root,self.j.name)
            self.assertEqual(before,self.snapshot());return r
        def test_01_exact_R2_F1_primary_uncertainty_before_retired_success(self):
            original=n.durable;primary=OSError('EXACT_PRIOR_R2_F1')
            def fail(p,b):
                original(p,b)
                if p.name=='RETIRED.json':raise primary
            with patch.object(n,'durable',fail):
                with self.assertRaises(OSError) as caught:n.retire(self.root,self.j.name)
            self.assertIs(caught.exception,primary);self.assertTrue((self.j/'RETIRED.json').exists());self.assertTrue((self.j/'RETIRE_UNKNOWN.json').exists())
            r=self.assert_inspect_only();self.assertEqual(r['state'],'UNKNOWN');self.assertFalse(r['activation']);self.assertFalse(r['automatic_retry'])
            self.assertFalse((self.parent/n.TARGET).exists());self.assertEqual((self.j/'retired/source/synthetic.py').read_bytes(),self.members['source/synthetic.py'])
            save('CRT_R2_F1_CLOSURE.json',{'finding':'CRT-R2-F1','closed':True,'both_records_preserved':True,'primary_exception_identity_preserved':True,'inspect_state':'UNKNOWN','quarantine_retained':True,'fixture_only':True})
            note(self._testMethodName,CRT_R2_F1='CLOSED',inspect='UNKNOWN',primary_exception_and_both_records_preserved=True,no_retry_or_restore=True)
        def test_02_normal_RETIRED_unchanged_and_readonly(self):
            r=n.retire(self.root,self.j.name);self.assertEqual(r['state'],'RETIRED_CUSTODY_ONLY');self.assertFalse((self.j/'RETIRE_UNKNOWN.json').exists())
            self.assertEqual(self.assert_inspect_only(),r)
            note(self._testMethodName,normal='RETIRED_CUSTODY_ONLY',inspect_mutates_nothing=True)
        def test_03_invalid_unknown_never_falls_through_to_retired(self):
            n.retire(self.root,self.j.name)
            cases=[b'{"state":',b'[]',b'{"state":"RETIRED_CUSTODY_ONLY"}',b'{"state":"UNKNOWN","state":"UNKNOWN"}',b'{"state":"UNKNOWN","x":NaN}']
            for raw in cases:
                (self.j/'RETIRE_UNKNOWN.json').write_bytes(raw);before=self.snapshot()
                with self.assertRaises(ValueError):n.inspect(self.root,self.j.name)
                self.assertEqual(before,self.snapshot());self.assertTrue((self.j/'RETIRED.json').exists())
            note(self._testMethodName,invalid_JSON_shape_state_duplicate_nonfinite_cases=5,API_raises_not_structured_HELD=True,caller_must_fail_held=True)
        def test_04_unreadable_and_dangling_unknown_refuse_success(self):
            n.retire(self.root,self.j.name);unknown=self.j/'RETIRE_UNKNOWN.json';unknown.write_bytes(b'{"state":"UNKNOWN"}')
            original=n.plain
            def denied(p,limit=n.MAX_FILE):
                if p==unknown:raise PermissionError('SYNTHETIC_UNREADABLE')
                return original(p,limit)
            with patch.object(n,'plain',denied):
                with self.assertRaises(PermissionError):n.inspect(self.root,self.j.name)
            unknown.unlink();unknown.symlink_to(self.root/'MISSING_SYNTHETIC')
            with self.assertRaises((ValueError,FileNotFoundError)):n.inspect(self.root,self.j.name)
            self.assertTrue(unknown.is_symlink());self.assertTrue((self.j/'RETIRED.json').exists())
            note(self._testMethodName,unreadable_and_dangling_fail_closed=True,lexists_does_not_hide_uncertainty=True,quarantine_preserved=True)
    return unittest.defaultTestLoader.loadTestsFromTestCase(Tests)

def tests(kind):
    def audit(event,args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system','sqlite3.connect'):raise RuntimeError('FORBIDDEN_EXTERNAL_EFFECT')
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0]));mode,flags=args[1],args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(1|2|64|512|1024))
            if writing and not p.resolve().is_relative_to(OUT):raise RuntimeError('OUTSIDE_REVIEW_WRITE')
            if str(p).startswith('/opt/quant-fabric'):raise RuntimeError('REAL_ROOT_FORBIDDEN')
    sys.addaudithook(audit);(OUT/'tmp').mkdir(exist_ok=True);tempfile.tempdir=str(OUT/'tmp')
    n=loadmod('fixed_inspect_r3',D/'namespace_installer.py')
    if kind=='author':a=loadmod('fixed_author6',D/'test_retirement_unknown.py');a.N=n;a.FIXTURE_ROOT=None;suite=unittest.defaultTestLoader.loadTestsFromTestCase(a.Cases)
    else:suite=independent(n)
    with patch.object(n,'no_replace',fixture_rename):r=unittest.TextTestRunner(verbosity=2).run(suite)
    save(kind.upper()+'_TEST_RESULT.json',{'cases':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'successful':r.wasSuccessful(),'Mac_fixture_adapter_not_Linux_qualification':True,'genuine_Root_runtime_signature_proof':False})
    return 0 if r.wasSuccessful() else 1
def run(kind):
    cmd=[sys.executable,'-B',str(OUT/'review_r3.py'),kind];save(kind.upper()+'_COMMAND.json',{'argv':cmd,'cwd':str(OUT),'fixture_only':True})
    with (OUT/(kind.upper()+'_RAW.txt')).open('x') as stream:
        stream.write(repr(cmd)+'\n');stream.flush();r=subprocess.run(cmd,cwd=OUT,stdout=stream,stderr=subprocess.STDOUT,timeout=120)
    save(kind.upper()+'_EXIT.json',{'returncode':r.returncode,'raw_sha256':sha((OUT/(kind.upper()+'_RAW.txt')).read_bytes())});print((OUT/(kind.upper()+'_RAW.txt')).read_text());return r.returncode
def seal():
    assert sha(git(META,NS+'/delivery-manifest.json'))==PIN;b=json.loads((OUT/'INPUT_BINDING.json').read_bytes())
    for path,key in ((R2/'EVIDENCE_MANIFEST.json','R2_manifest_sha256'),(BASE/'EVIDENCE_MANIFEST.json','R1_manifest_sha256'),(FT/'cloud-namespace-independent-b1/r3/EVIDENCE_MANIFEST.json','namespace_R3_manifest_sha256')):assert sha(path.read_bytes())==b[key]
    for name in ('EVIDENCE_MANIFEST.json','CRT_R2_F1_COUNTEREXAMPLE.json','INDEPENDENT_RAW.txt','RESULT.json','REPORT.md','CLOSEOUT.md'):assert (OUT/'preserved-r2'/name).read_bytes()==(R2/name).read_bytes()
    for row in json.loads((OUT/'VERIFIED_49_MEMBER_CLOSURE.json').read_bytes()):assert sha(Path(row['frozen_body_path']).read_bytes())==row['sha256']
    for r in json.loads((D/'delivery-manifest.json').read_bytes())['files']:assert sha((D/PurePosixPath(r['path']).relative_to(NS)).read_bytes())==r['sha256']
    for kind,count in (('AUTHOR',6),('INDEPENDENT',4)):
        r=json.loads((OUT/(kind+'_TEST_RESULT.json')).read_bytes());assert r['successful'] and r['cases']==count
    save('POSTCHECK.json',{'old_failures_R1_R2_R3_and_frozen_49_identities_unchanged':True,'source_edits':0,'native_runs':0})
    files=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and p.name!='EVIDENCE_MANIFEST.json' and 'tmp' not in p.relative_to(OUT).parts and '__pycache__' not in p.parts:
            raw=p.read_bytes();files.append({'path':str(p.relative_to(OUT)),'sha256':sha(raw),'bytes':len(raw)})
    save('EVIDENCE_MANIFEST.json',{'files':files,'runtime_member_closure':'VERIFIED_49_MEMBER_CLOSURE.json','no_activation_or_production_acceptance':True})
    print(json.dumps({'files':len(files),'manifest_sha256':sha((OUT/'EVIDENCE_MANIFEST.json').read_bytes())}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=('freeze','author','independent','run-author','run-independent','seal'));a=p.parse_args().action
    if a=='freeze':freeze()
    elif a=='seal':seal()
    elif a.startswith('run-'):sys.exit(run(a[4:]))
    else:sys.exit(tests(a))
