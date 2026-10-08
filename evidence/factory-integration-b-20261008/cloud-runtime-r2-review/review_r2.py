"""Narrow CRT-C1 successor review. Fixed Git inputs; local fixtures only."""
import argparse
import ast
import difflib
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

OUT=Path(__file__).resolve().parent;PRIOR=OUT.parent;FT=PRIOR.parent
REPO=FT/'github-intake-contract-worktree'
META='8ec32da5a317b4e9dcfc9a778de73119ede3a93e';PAYLOAD='a161d88160b85fc01f58418392231862c8bc1216'
NS='evidence/source-namespace-runtime-r2-20261009';PIN='7c257e79411121b6c1f2f88d3d5094e63fd45124e64c27ccc8d15487c0f3a6ad'
DELIVERY=OUT/'delivery'
def sha(b):return hashlib.sha256(b).hexdigest()
def save(name,v):(OUT/name).write_text(json.dumps(v,sort_keys=True,indent=2)+'\n')
def put(p,b):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
def git(c,p):return subprocess.run(['git','show',c+':'+p],cwd=REPO,capture_output=True,check=True).stdout
def freeze():
    if (OUT/'INPUT_BINDING.json').exists():raise RuntimeError('ALREADY_FROZEN')
    raw=git(META,NS+'/delivery-manifest.json');assert sha(raw)==PIN;m=json.loads(raw)
    assert m['commit']==PAYLOAD and m['total_files']==13;total=0
    for row in m['files']:
        b=git(PAYLOAD,row['path']);assert sha(b)==row['sha256'] and len(b)==row['size_bytes']
        put(DELIVERY/PurePosixPath(row['path']).relative_to(NS),b);total+=len(b)
    assert total==139768;put(DELIVERY/'delivery-manifest.json',raw)
    put(DELIVERY/'PAYLOAD_READBACK.json',git(META,NS+'/PAYLOAD_READBACK.json'))
    old={r['path']:r for r in json.loads((PRIOR/'VERIFIED_49_MEMBERS.json').read_bytes())}
    idx=json.loads((DELIVERY/'SOURCE_INDEX.json').read_bytes())
    assert len(idx['runtime_files'])==49;assert {r['materialize_relative'] for r in idx['runtime_files']}==set(old)
    verified=[];changed=[]
    for row in idx['runtime_files']:
        name=row['materialize_relative']
        b=(DELIVERY/'namespace_installer.py').read_bytes() if name=='namespace_installer.py' else (PRIOR/'members'/name).read_bytes()
        assert sha(b)==row['sha256'];assert row['physical_target']=='/opt/quant-fabric/04_reports/freqtrade-upgrade-capacity-20261007/cost-source-namespace-r3/'+name
        if sha(b)!=old[name]['sha256']:changed.append(name)
        verified.append({'path':name,'sha256':sha(b),'bytes':len(b),'unchanged':sha(b)==old[name]['sha256']})
    assert changed==['namespace_installer.py']
    before=(PRIOR/'delivery/namespace_installer.py').read_text();after=(DELIVERY/'namespace_installer.py').read_text()
    put(OUT/'INDEPENDENT_DIFF.patch',''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile='R1',tofile='R2')).encode())
    a=ast.parse(before);b=ast.parse(after);different=[]
    for n in a.body:
        if isinstance(n,ast.FunctionDef):
            nn=next(v for v in b.body if isinstance(v,ast.FunctionDef) and v.name==n.name)
            if ast.dump(n,include_attributes=False)!=ast.dump(nn,include_attributes=False):different.append(n.name)
    assert set(different)=={'stage','inspect','retire'}
    prior_manifest=(PRIOR/'EVIDENCE_MANIFEST.json').read_bytes();assert sha(prior_manifest)=='50f9a808b8b90ab1b2c92fb79c56d2310a7aa250f573a7475ac8b255e74e24ba'
    save('VERIFIED_49_MEMBERS.json',verified)
    save('INPUT_BINDING.json',{'metadata':META,'payload':PAYLOAD,'manifest_sha256':PIN,'delivery_files':13,'delivery_bytes':total,
         'runtime_members':49,'unchanged':48,'changed_runtime_members':changed,'changed_functions':different,
         'R1_manifest_sha256':sha(prior_manifest),'R3_manifest_sha256':sha((FT/'cloud-namespace-independent-b1/r3/EVIDENCE_MANIFEST.json').read_bytes()),
         'native_Hub_or_Root_run':False})
    print(json.dumps({'delivery':13,'runtime':49,'unchanged':48,'changed_functions':different}))

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def fixture_rename(s,t):
    if os.path.lexists(t):raise FileExistsError(str(t))
    os.rename(s,t)
def note(test,**v):
    p=OUT/'OBSERVATIONS.json';rows=json.loads(p.read_bytes()) if p.exists() else [];rows.append({'test':test,**v});save(p.name,rows)
    print('OBSERVATION '+json.dumps({'test':test,**v},sort_keys=True),flush=True)

def independent(n):
    class Tests(unittest.TestCase):
        def setUp(self):
            self.tmp=tempfile.TemporaryDirectory(dir=OUT/'tmp');self.addCleanup(self.tmp.cleanup)
            self.root=Path(self.tmp.name);self.parent=self.root/n.PARENT;self.parent.mkdir(parents=True,mode=0o700)
            (self.root/'09_configs').mkdir();(self.root/'09_configs/research_programs_v1.json').write_bytes(b'{"development_supply":{}}')
            self.members={'source/synthetic.py':b'# SYNTHETIC_ONLY\n'};self.pins={k:sha(v) for k,v in self.members.items()};self.expected=n.parent_identity(self.parent)
        def stage(self):return n.stage(self.root,self.members,self.pins,self.expected)
        def journal(self):return next(self.parent.glob('.cost-ns-journal-*'))
        def test_01_exact_original_CRT_C1_primary_unknown(self):
            original=n.no_replace;cancel=KeyboardInterrupt('EXACT_CRT_C1_REPLAY')
            def fail(s,t):original(s,t);raise cancel
            with patch.object(n,'no_replace',fail):
                with self.assertRaises(KeyboardInterrupt) as caught:self.stage()
            self.assertIs(caught.exception,cancel);j=self.journal();raw=n.decode((j/'HELD.json').read_bytes())
            self.assertEqual(raw['state'],'UNKNOWN');self.assertTrue(raw['publication_attempted']);self.assertFalse(raw['automatic_retry'])
            self.assertEqual(n.inspect(self.root,j.name)['state'],'UNKNOWN');self.assertTrue((self.parent/n.TARGET/'source/synthetic.py').exists())
            with self.assertRaisesRegex(ValueError,'terminal_uncertainty_no_retirement'):n.retire(self.root,j.name)
            note(self._testMethodName,CRT_C1='CLOSED_EXACT_FUNCTION_FIXTURE',primary_exception_preserved=True,raw_terminal='UNKNOWN',inspect='UNKNOWN',retire='REFUSED')
        def test_02_adjacent_pre_attempt_and_ambiguous_attempt_states(self):
            error=ValueError('PRE_ATTEMPT_SYNTHETIC')
            with patch.object(n,'inventory',side_effect=error),patch.object(n,'no_replace') as rename:
                with self.assertRaises(ValueError):self.stage()
                rename.assert_not_called()
            j=self.journal();self.assertEqual(n.decode((j/'HELD.json').read_bytes())['state'],'HELD')
            self.assertEqual(n.inspect(self.root,j.name)['state'],'HELD')
            # A second fresh root tests an attempted rename whose outcome is not visible.
            parent=self.root/'fresh'/n.PARENT;parent.mkdir(parents=True,mode=0o700)
            with patch.object(n,'no_replace',side_effect=OSError('AMBIGUOUS_SYNTHETIC')):
                with self.assertRaises(OSError):n.stage(self.root/'fresh',self.members,self.pins,n.parent_identity(parent))
            jj=next(parent.glob('.cost-ns-journal-*'));self.assertEqual(n.decode((jj/'HELD.json').read_bytes())['state'],'UNKNOWN')
            self.assertEqual(n.inspect(self.root/'fresh',jj.name)['state'],'UNKNOWN')
            note(self._testMethodName,pre_attempt='HELD',attempt_outcome_unknown_target_absent='UNKNOWN')
        def test_03_committed_plus_terminal_never_success_or_retire(self):
            original=n.durable
            def fail(p,b):
                original(p,b)
                if p.name=='COMMITTED.json':raise SystemExit(73)
            with patch.object(n,'durable',fail):
                with self.assertRaises(SystemExit):self.stage()
            j=self.journal();self.assertTrue((j/'COMMITTED.json').exists());self.assertEqual(n.inspect(self.root,j.name)['state'],'UNKNOWN')
            with self.assertRaisesRegex(ValueError,'terminal_uncertainty_no_retirement'):n.retire(self.root,j.name)
            self.assertFalse((j/'RETIRE_INTENT.json').exists())
            note(self._testMethodName,commit_terminal_contradiction='UNKNOWN',retirement_before_pointer_read='REFUSED')
        def test_04_retire_before_receipt_failure_unknown_and_quarantine_kept(self):
            r=self.stage();original=n.durable
            def fail(p,b):
                if p.name=='RETIRED.json':raise OSError('PRE_RETIRE_RECEIPT_SYNTHETIC')
                original(p,b)
            with patch.object(n,'durable',fail):
                with self.assertRaises(OSError):n.retire(self.root,r['journal'])
            j=self.journal();self.assertEqual(n.inspect(self.root,j.name)['state'],'UNKNOWN');self.assertTrue((j/'retired/source/synthetic.py').exists())
            note(self._testMethodName,retire_postmove_pre_receipt='UNKNOWN',quarantine_kept=True)
        def test_05_retired_receipt_plus_unknown_is_misclassified(self):
            r=self.stage();original=n.durable;cancel=OSError('POST_RETIRE_RECEIPT_SYNTHETIC')
            def fail(p,b):
                original(p,b)
                if p.name=='RETIRED.json':raise cancel
            with patch.object(n,'durable',fail):
                with self.assertRaises(OSError) as caught:n.retire(self.root,r['journal'])
            self.assertIs(caught.exception,cancel);j=self.journal()
            self.assertTrue((j/'RETIRED.json').exists());self.assertEqual(n.decode((j/'RETIRE_UNKNOWN.json').read_bytes())['state'],'UNKNOWN')
            observed=n.inspect(self.root,j.name);self.assertEqual(observed['state'],'RETIRED_CUSTODY_ONLY')
            self.assertFalse((self.parent/n.TARGET).exists());self.assertTrue((j/'retired/source/synthetic.py').exists())
            finding={'id':'CRT-R2-F1','severity':'P2','scope':'ADJACENT_RETIRE_POST_RECEIPT_FAILURE_RECOVERY',
                'primary_error_preserved':True,'RETIRED_record_exists':True,'RETIRE_UNKNOWN_state':'UNKNOWN',
                'inspect_state':observed['state'],'expected_inspect_state':'UNKNOWN',
                'data_loss_or_restore_claim':False,'introduced_by_R2':False,
                'impact':'uncertain retirement can be presented as confirmed retirement; stage CRT-C1 remains closed',
                'synthetic_local_only':True}
            save('CRT_R2_F1_COUNTEREXAMPLE.json',finding);note(self._testMethodName,**finding)
        def test_06_existing_target_and_normal_commit_preimage_unchanged(self):
            r=self.stage();before=(self.parent/n.TARGET).stat().st_ino
            with self.assertRaisesRegex(ValueError,'target_not_absent'):self.stage()
            self.assertEqual((self.parent/n.TARGET).stat().st_ino,before);self.assertEqual(n.inspect(self.root,r['journal']),r)
            note(self._testMethodName,normal='STAGED_NOT_ACCEPTED',activation=False,retry_with_existing_target='REFUSED')
    return unittest.defaultTestLoader.loadTestsFromTestCase(Tests)

def tests(kind):
    def audit(event,args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system','sqlite3.connect'):raise RuntimeError('FORBIDDEN_EXTERNAL_EFFECT')
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0]));mode,flags=args[1],args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(1|2|64|512|1024))
            if writing and not p.resolve().is_relative_to(OUT):raise RuntimeError('WRITE_OUTSIDE_REVIEW')
            if str(p).startswith('/opt/quant-fabric'):raise RuntimeError('LIVE_ROOT_FORBIDDEN')
    sys.addaudithook(audit);(OUT/'tmp').mkdir(exist_ok=True);tempfile.tempdir=str(OUT/'tmp')
    n=module('fixed_r2_installer',DELIVERY/'namespace_installer.py')
    if kind=='author':a=module('fixed_affected_author_tests',DELIVERY/'test_crt_c1.py');a.SPEC=n;suite=unittest.defaultTestLoader.loadTestsFromTestCase(a.Cases)
    else:suite=independent(n)
    with patch.object(n,'no_replace',fixture_rename):r=unittest.TextTestRunner(verbosity=2).run(suite)
    save(kind.upper()+'_TEST_RESULT.json',{'cases':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'successful':r.wasSuccessful(),'native_Linux_atomic_qualification':False,'fixture_rename_adapter':True})
    return 0 if r.wasSuccessful() else 1
def run(kind):
    cmd=[sys.executable,'-B',str(OUT/'review_r2.py'),kind];save(kind.upper()+'_COMMAND.json',{'argv':cmd,'cwd':str(OUT),'offline_only':True})
    with (OUT/(kind.upper()+'_RAW.txt')).open('x') as stream:
        stream.write(repr(cmd)+'\n');stream.flush();r=subprocess.run(cmd,cwd=OUT,stdout=stream,stderr=subprocess.STDOUT,timeout=120)
    save(kind.upper()+'_EXIT.json',{'returncode':r.returncode,'raw_sha256':sha((OUT/(kind.upper()+'_RAW.txt')).read_bytes())})
    print((OUT/(kind.upper()+'_RAW.txt')).read_text());return r.returncode
def seal():
    assert sha(git(META,NS+'/delivery-manifest.json'))==PIN
    b=json.loads((OUT/'INPUT_BINDING.json').read_bytes())
    assert sha((PRIOR/'EVIDENCE_MANIFEST.json').read_bytes())==b['R1_manifest_sha256']
    assert sha((FT/'cloud-namespace-independent-b1/r3/EVIDENCE_MANIFEST.json').read_bytes())==b['R3_manifest_sha256']
    for row in json.loads((DELIVERY/'delivery-manifest.json').read_bytes())['files']:
        p=DELIVERY/PurePosixPath(row['path']).relative_to(NS);assert sha(p.read_bytes())==row['sha256']
    old=json.loads((PRIOR/'delivery/generated/INTEGRATION_DEFINITION.json').read_bytes())
    new=json.loads((DELIVERY/'INSTALLATION_DEFINITION.json').read_bytes())
    same={k:old[k]==new[k] for k in ('consumer_migration_scope','readonly_entry_contract','accepted_manifest_required_fields')}
    assert all(same.values())
    changed=sorted(k for k in set(old)|set(new) if old.get(k)!=new.get(k))
    assert set(changed)=={'cas_preconditions','changed_runtime_files','installer_adapter_status','stage','successor_of_payload'}
    assert 'c30f233c12893021cfb063329441638f102cb355db2c5c30651b6115e51d5d2b' in json.dumps(new['cas_preconditions'])
    save('DEFINITION_DIFF_CHECK.json',{'unchanged_authority_definition_fields':same,'changed_top_fields':changed,'actual_new_installer_pin_in_cas_preconditions':True})
    for kind,count in (('AUTHOR',9),('INDEPENDENT',6)):
        r=json.loads((OUT/(kind+'_TEST_RESULT.json')).read_bytes());assert r['successful'] and r['cases']==count
    save('POSTCHECK.json',{'R1_R3_and_fixed_candidate_unchanged':True,'native_or_Root_runs':0})
    files=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and p.name!='EVIDENCE_MANIFEST.json' and 'tmp' not in p.relative_to(OUT).parts and '__pycache__' not in p.parts:
            raw=p.read_bytes();files.append({'path':str(p.relative_to(OUT)),'sha256':sha(raw),'bytes':len(raw)})
    save('EVIDENCE_MANIFEST.json',{'files':files,'production_activation_or_signature_acceptance':False})
    print(json.dumps({'manifest_sha256':sha((OUT/'EVIDENCE_MANIFEST.json').read_bytes()),'files':len(files)}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=('freeze','author','independent','run-author','run-independent','seal'));a=p.parse_args().action
    if a=='freeze':freeze()
    elif a=='seal':seal()
    elif a.startswith('run-'):sys.exit(run(a[4:]))
    else:sys.exit(tests(a))
