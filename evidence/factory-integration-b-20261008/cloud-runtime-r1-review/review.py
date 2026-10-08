"""Pinned Cloud candidate custody/source review; no real Root/network/activation."""
import argparse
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

OUT=Path(__file__).resolve().parent;FT=OUT.parent
REPO=FT/'github-intake-contract-worktree'
NS='evidence/source-namespace-runtime-r1-20261009'
META='069f968a02727c6df50f190ce0c3b76c67cffb4e'
PAYLOAD='c67cec42a14c2767112089477d6a5945a7ea29e0'
MANIFEST='244c7232c1ba0c6794867e2e73137eda65ea46d6cc84e3137b26a40fc332da5d'
DELIVERY=OUT/'delivery';MEMBERS=OUT/'members';W=OUT/'workspace-fixture'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def save(name,data):(OUT/name).write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
def put(path,raw):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
def git(commit,path):
    return subprocess.run(['git','show',commit+':'+path],cwd=REPO,capture_output=True,check=True).stdout
def get(commit,path,expected=None):
    raw=git(commit,path)
    if expected:assert sha(raw)==expected,(commit,path,'PIN_MISMATCH')
    return raw

def freeze():
    if (OUT/'INPUT_BINDING.json').exists():raise RuntimeError('ALREADY_FROZEN')
    manifest=get(META,NS+'/delivery-manifest.json',MANIFEST);m=json.loads(manifest)
    assert m['commit']==PAYLOAD and m['total_files']==16
    total=0;rows=[]
    for item in m['files']:
        rel=PurePosixPath(item['path']).relative_to(NS);raw=get(PAYLOAD,item['path'],item['sha256'])
        assert len(raw)==item['size_bytes'];put(DELIVERY/rel,raw);total+=len(raw);rows.append(item)
    assert total==m['total_bytes']==176289
    put(DELIVERY/'delivery-manifest.json',manifest)
    readback=get(META,NS+'/PAYLOAD_READBACK.json');put(DELIVERY/'PAYLOAD_READBACK.json',readback)
    index=json.loads((DELIVERY/'SOURCE_INDEX.json').read_bytes());assert len(index['runtime_files'])==49
    verified=[]
    for row in index['runtime_files']:
        name=row['materialize_relative'];p=PurePosixPath(name);assert not p.is_absolute() and '..' not in p.parts and str(p)==name
        if 'original_source' in row:
            source=row['original_source'];raw=get(source['commit'],source['path'],row['sha256'])
        else:raw=(DELIVERY/PurePosixPath(row['delivery_path']).relative_to(NS)).read_bytes()
        assert sha(raw)==row['sha256'];assert len(raw)<=524288
        if 'size_bytes' in row:assert len(raw)==row['size_bytes']
        if name.endswith('.py'):compile(raw,name,'exec')
        put(MEMBERS/name,raw);verified.append({'path':name,'sha256':sha(raw),'bytes':len(raw),'role':row['role']})
        if 'original_source' in row:
            simple=Path(name).name
            folder=('source-namespace-compat-r3-20261008/delivery/runtime/hub' if simple in ('research_supply_migration.py','research_supply_versions.py') else
                'source-namespace-compat-r2-20261008/inputs' if row['role']=='EAGER_EXECUTION_SUPPORT' else
                'freqtrade-cashflow-v2-r1-20261007/delivery/runtime/worker' if row['role']=='SHARED_MATH' else
                'source-namespace-compat-r2-20261008/actual-sources')
            put(W/folder/simple,raw)
    assert sum(r['path'].startswith('source/') for r in verified)==42
    assert len({r['path'] for r in verified})==49
    old=FT/'cloud-namespace-independent-b1/r3'
    prior=(old/'EVIDENCE_MANIFEST.json').read_bytes()
    assert sha(prior)=='7121afb6b3653ad2ac485a171749623ee8b6574c94a44ef1eb2bedfef3711d39'
    put(OUT/'REUSED_R3_MANIFEST.json',prior)
    # The author named test needs only these fixed earlier descriptor inputs.
    live=get(m['actual_live_input']['commit'],m['actual_live_input']['path'],m['actual_live_input']['sha256'])
    put(OUT/'inputs/LIVE_OBSERVATION.json',live);value=json.loads(live)
    base=json.loads(value['base_migration']['utf8'])['scope']
    put(W/'source-namespace-compat-r1-20261008/inputs/LIVE-SCOPE24.json',json.dumps(base).encode())
    extra=get('e2010b84d46d359af30b2a2d3fbb8637530aa90b','evidence/source-namespace-integration-r1-20261009/INPUT_BINDINGS.json')
    put(W/'source-namespace-integration-r1-20261009/delivery/INPUT_BINDINGS.json',extra)
    descriptor_rows=json.loads(extra)['original_descriptors']
    for row in descriptor_rows:
        raw=get(row['git_commit'],row['git_path'],row['sha256'])
        put(W/'source24-pr4-offline'/row['git_path'],raw)
    save('VERIFIED_49_MEMBERS.json',verified)
    save('INPUT_BINDING.json',{'metadata':META,'payload':PAYLOAD,'manifest_sha256':MANIFEST,
         'delivery_files':len(rows),'delivery_bytes':total,'runtime_members':49,
         'historical_members':42,'new_members':7,'prior_r3_manifest_sha256':sha(prior),
         'no_real_Root_state_or_acceptance':True})
    print(json.dumps({'delivery_files':16,'delivery_bytes':total,'verified_runtime_members':49,'historical_source_count':42}))

def load_candidate():
    sys.path.insert(0,str(DELIVERY));import namespace_installer as n
    spec=importlib.util.spec_from_file_location('pinned_author_tests',DELIVERY/'test_runtime_candidate.py')
    a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a);a.W=W
    return n,a

def fixture_noreplace(source,target):
    # Fixture control flow only. NOT Linux atomic RENAME_NOREPLACE evidence.
    if os.path.lexists(target):raise FileExistsError(str(target))
    os.rename(source,target)

def note(case,**values):
    p=OUT/'OBSERVATIONS.json';rows=json.loads(p.read_bytes()) if p.exists() else []
    rows.append({'case':case,**values});save(p.name,rows)
    print('OBSERVATION '+json.dumps({'case':case,**values},sort_keys=True),flush=True)

def independent(n,a):
    class Cases(unittest.TestCase):
        def setUp(self):
            self.f=a.TransactionTests('test_existing_target_and_no_retry');self.f.setUp();self.addCleanup(self.f.tearDown)
        def test_01_exact_49_body_graph_without_signature_or_activation(self):
            f=self.f
            members={row['path']:(MEMBERS/row['path']).read_bytes() for row in json.loads((OUT/'VERIFIED_49_MEMBERS.json').read_bytes())}
            f.members=members;f.pins={k:n.sha(v) for k,v in members.items()}
            before=(f.root/'09_configs/research_programs_v1.json').read_bytes();receipt=f.stage()
            self.assertEqual(len(receipt['inventory']),49);self.assertEqual(receipt['state'],'STAGED_NOT_ACCEPTED')
            self.assertFalse(receipt['activation']);self.assertEqual((f.root/'09_configs/research_programs_v1.json').read_bytes(),before)
            note(self._testMethodName,members=49,state=receipt['state'],signatures_or_activation_created=False)
        def test_02_postrename_pre_flag_interrupt_mislabels_held_but_inspect_unknown(self):
            f=self.f;original=n.no_replace
            def interrupted(source,target):
                original(source,target);raise KeyboardInterrupt('SYNTHETIC_POST_RENAME_PRE_FLAG')
            with patch.object(n,'no_replace',interrupted):
                with self.assertRaises(KeyboardInterrupt):f.stage()
            journal=next(f.parent.glob('.cost-ns-journal-*'))
            held=n.decode((journal/'HELD.json').read_bytes());recovered=n.inspect(f.root,journal.name)
            self.assertEqual(held['state'],'HELD');self.assertEqual(recovered['state'],'UNKNOWN')
            self.assertTrue((f.parent/n.TARGET/'source/a.py').exists());self.assertFalse((journal/'COMMITTED.json').exists())
            finding={'id':'CRT-C1','scope':'POST_RENAME_PRE_PUBLISHED_FLAG_EXCEPTION_WINDOW',
                'raw_HELD_record':'HELD','actual_target_exists':True,'inspect_state':'UNKNOWN',
                'impact':'stage journal misclassifies publication uncertainty; inspection itself remains conservative',
                'synthetic_fault_only':True,'candidate_unmodified':True}
            save('CRT_C1_COUNTEREXAMPLE.json',finding);note(self._testMethodName,**finding)
        def test_03_failed_retirement_keeps_quarantine_unknown(self):
            f=self.f;r=f.stage();original=n.durable
            def fail(path,raw):
                if path.name=='RETIRED.json':raise OSError('SYNTHETIC_RETIRE_RECEIPT_FAILURE')
                return original(path,raw)
            with patch.object(n,'durable',fail):
                with self.assertRaises(OSError):n.retire(f.root,r['journal'])
            journal=f.parent/r['journal'];self.assertTrue((journal/'retired/source/a.py').exists())
            self.assertFalse((f.parent/n.TARGET).exists());self.assertEqual(n.inspect(f.root,r['journal'])['state'],'UNKNOWN')
            note(self._testMethodName,post_move_failure_quarantine_preserved=True,inspect='UNKNOWN',no_restore_or_recursive_delete=True)
        def test_04_existing_empty_target_inode_and_preimage_preserved(self):
            f=self.f;target=f.parent/n.TARGET;target.mkdir();before=target.stat()
            with self.assertRaisesRegex(ValueError,'target_not_absent'):f.stage()
            self.assertEqual(target.stat().st_ino,before.st_ino);self.assertEqual(list(target.iterdir()),[])
            self.assertEqual(list(f.parent.glob('.cost-ns-journal-*')),[])
            note(self._testMethodName,absent_preimage_checked_before_journal=True,existing_empty_target_preserved=True)
        def test_05_profile_nonphysical_and_hardlinked_member_refuse(self):
            f=self.f;receipt=f.stage();target=f.parent/n.TARGET/'source/a.py';os.link(target,f.root/'external-alias')
            with self.assertRaisesRegex(ValueError,'plain_file'):n.inspect(f.root,receipt['journal'])
            with self.assertRaises(ValueError):n.stage(f.root,{'source//bad.py':b'x'},{'source//bad.py':n.sha(b'x')},f.expected)
            note(self._testMethodName,hardlinks_and_nonnormal_paths_refused=True)
        def test_06_rendered_entry_scope_owner_and_member_signing_stage_separation(self):
            graph=json.loads((DELIVERY/'generated/INTEGRATION_DEFINITION.json').read_bytes())
            binding=json.loads((DELIVERY/'generated/readonly_binding.json').read_bytes())
            owner=json.loads((DELIVERY/'generated/source-control/owner_scope.json').read_bytes())
            entry_raw=(DELIVERY/'generated/readonly_entry.py').read_bytes()
            rendered=(DELIVERY/'readonly_entry_template.py').read_bytes().replace(b"BINDING_SHA = 'RENDER_REQUIRED'",("BINDING_SHA = '"+sha((DELIVERY/'generated/readonly_binding.json').read_bytes())+"'").encode())
            self.assertEqual(entry_raw,rendered)
            self.assertEqual(binding['scope'],graph['consumer_migration_scope'])
            self.assertEqual(owner,graph['new_owner_scope']);self.assertEqual(owner['import_modules'],{})
            self.assertEqual(list(owner['entrypoints'].values()),[sha(entry_raw)])
            required=graph['accepted_manifest_required_fields']
            self.assertEqual(required['consumer_migration_scope'],binding['scope'])
            self.assertEqual(required['readonly_entry_contract'],graph['readonly_entry_contract'])
            self.assertEqual(graph['readonly_entry_contract']['entry']['sha256'],sha(entry_raw))
            self.assertFalse(graph['activation_performed']);self.assertFalse(graph['production_execution'])
            self.assertEqual((MEMBERS/'source/research_supply_migration.py').read_bytes(),(FT/'cloud-namespace-independent-b1/r3/actual40/research_supply_migration.py').read_bytes())
            note(self._testMethodName,render_cycle_closed=True,scope_and_entry_both_require_future_genuine_signed_manifest=True,staging_not_acceptance=True,R3_migration_byte_exact=True)
    return unittest.defaultTestLoader.loadTestsFromTestCase(Cases)

def tests(kind):
    sys.addaudithook(lambda event,args: (_ for _ in ()).throw(RuntimeError('NETWORK_OR_PROCESS_FORBIDDEN')) if event.startswith('socket.') or event in ('subprocess.Popen','os.system','sqlite3.connect') else None)
    n,a=load_candidate();tempfile.tempdir=str(OUT/'tmp');(OUT/'tmp').mkdir(exist_ok=True)
    suite=unittest.defaultTestLoader.loadTestsFromModule(a) if kind=='author' else independent(n,a)
    with patch.object(n,'no_replace',fixture_noreplace):r=unittest.TextTestRunner(verbosity=2).run(suite)
    save(kind.upper()+'_RESULT.json',{'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'successful':r.wasSuccessful(),
         'host_fixture_noreplace_adapter':True,'native_Linux_renameat2_qualified':False,'genuine_Root_or_runtime_or_signature_qualified':False})
    return 0 if r.wasSuccessful() else 1

def run(kind):
    suffix='' if not (OUT/(kind.upper()+'_RAW.txt')).exists() else '_02'
    cmd=[sys.executable,'-B',str(OUT/'review.py'),kind];save(kind.upper()+'_COMMAND'+suffix+'.json',{'argv':cmd,'cwd':str(OUT),'fixture_only':True})
    raw_name=kind.upper()+'_RAW'+suffix+'.txt'
    with (OUT/raw_name).open('x') as stream:
        stream.write(repr(cmd)+'\n');stream.flush();r=subprocess.run(cmd,cwd=OUT,stdout=stream,stderr=subprocess.STDOUT,timeout=120)
    save(kind.upper()+'_EXIT'+suffix+'.json',{'returncode':r.returncode,'raw_sha256':sha((OUT/raw_name).read_bytes())})
    print((OUT/raw_name).read_text());return r.returncode

def entry_negative():
    cmd=[sys.executable,'-I','-B',str(DELIVERY/'generated/readonly_entry.py'),'--unapproved-mode','SYNTHETIC_CLI_ONLY']
    r=subprocess.run(cmd,cwd=OUT,capture_output=True,timeout=10)
    put(OUT/'ENTRY_NEGATIVE_STDOUT.txt',r.stdout);put(OUT/'ENTRY_NEGATIVE_STDERR.txt',r.stderr)
    save('ENTRY_NEGATIVE.json',{'argv':cmd,'returncode':r.returncode,'stdout_bytes':len(r.stdout),
         'fixed_cli_rejection':'fixed_cli' in r.stderr.decode(),'real_Root_run_called':False,'signed_runtime_success_claim':False})
    assert r.returncode!=0 and not r.stdout and b'fixed_cli' in r.stderr
    print(json.dumps({'actual_entry_wrong_mode_exit':r.returncode,'stdout_bytes':len(r.stdout),'Root_operation_not_called':True}))

def seal():
    assert sha(get(META,NS+'/delivery-manifest.json'))==MANIFEST
    binding=json.loads((OUT/'INPUT_BINDING.json').read_bytes());assert sha((FT/'cloud-namespace-independent-b1/r3/EVIDENCE_MANIFEST.json').read_bytes())==binding['prior_r3_manifest_sha256']
    for row in json.loads((OUT/'VERIFIED_49_MEMBERS.json').read_bytes()):assert sha((MEMBERS/row['path']).read_bytes())==row['sha256']
    save('POSTCHECK.json',{'fixed_git_manifest_and_49_bodies_unchanged':True,'old_R3_evidence_unchanged':True,'no_checkout_or_candidate_edits':True})
    files=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and 'tmp' not in p.relative_to(OUT).parts and '__pycache__' not in p.parts and p.name!='EVIDENCE_MANIFEST.json':
            raw=p.read_bytes();files.append({'path':str(p.relative_to(OUT)),'bytes':len(raw),'sha256':sha(raw)})
    save('EVIDENCE_MANIFEST.json',{'files':files,'no_formal_acceptance':True})
    print(json.dumps({'manifest_sha256':sha((OUT/'EVIDENCE_MANIFEST.json').read_bytes()),'files':len(files)}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=('freeze','author','independent','run-author','run-independent','entry-negative','seal'));a=p.parse_args().action
    if a=='freeze':freeze()
    elif a=='seal':seal()
    elif a=='entry-negative':entry_negative()
    elif a.startswith('run-'):sys.exit(run(a[4:]))
    else:sys.exit(tests(a))
