"""Main-owned qualification/CAS integration; no observer invocation or dispatch."""
import argparse
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--action', choices=('qualify', 'install'), required=True)
args = parser.parse_args()
bundle = B/'supply-repair-r3'
manifest_raw = (bundle/'MANIFEST.json').read_bytes()
manifest = json.loads(manifest_raw)
digest = hashlib.sha256(manifest_raw).hexdigest()
allowed = {'10_scripts/research_development_supply.py',
           '10_scripts/research_development_supply_contract.py',
           '10_scripts/research_development_publication.py'}
assert {r['target'] for r in manifest['changed_files']} == allowed
files = [bundle/'MANIFEST.json']
for row in manifest['files']:
    p = (bundle/row['path']).resolve(strict=True)
    assert p.is_relative_to(bundle.resolve()) and not p.is_symlink()
    assert hashlib.sha256(p.read_bytes()).hexdigest() == row['sha256']
    files.append(p)
if not (B/'supply-r3-stage.json').exists():
    save('supply-r3-stage.json', stage_files(files))
value = run('BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nEXPECTED='+repr(digest)+'\n'+r'''
import datetime,hashlib,importlib.util,json,subprocess,sys,uuid
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'supply-repair-r3'
spec=importlib.util.spec_from_file_location('io',B.parent/'program_activation.py');io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
assert io.sha((P/'MANIFEST.json').read_bytes())==EXPECTED
manifest=json.loads((P/'MANIFEST.json').read_bytes())
for row in manifest['files']:
    path=(P/row['path']).resolve(strict=True);assert path.is_relative_to(P.resolve())
    assert io.sha(path.read_bytes())==row['sha256']
def cold(which):
    p=subprocess.run([sys.executable,'-B',str(P/'postdeploy_readonly.py'),'--root',str(R),'--expected',which],capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr[-2000:]
    return json.loads(p.stdout)
if ACTION=='qualify':
    results=[]
    for variant in ('candidate','preimage'):
        before=set((P/'native-runs').glob('*/result.json'))
        p=subprocess.run([sys.executable,'-B',str(P/'qualify.py'),'--variant',variant,'--output',str(P/'native-runs')],capture_output=True,text=True,timeout=180)
        new=set((P/'native-runs').glob('*/result.json'))-before
        assert len(new)==1,{'exit_code':p.returncode,'stderr':p.stderr[-2000:]}
        path=new.pop();report=json.loads(path.read_bytes())
        results.append({'variant':variant,'exit_code':p.returncode,'report_path':str(path),'report_sha256':io.sha(path.read_bytes()),'report':report})
    out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':EXPECTED,
      'status':'NATIVE_QUALIFIED' if all(r['exit_code']==0 and r['report']['failures']==0 and r['report']['errors']==0 and r['report']['source_unchanged'] for r in results) else 'NATIVE_FAILURE',
      'results':results,'production_writes':0,'model_calls':0,'economic_dispatches':0}
    io.frozen(B/'supply-r3-qualify.json',io.encoded(out))
else:
    tests=json.loads((B/'supply-r3-qualify.json').read_bytes())
    assert tests['status']=='NATIVE_QUALIFIED' and tests['manifest_sha256']==EXPECTED
    D=P/'deployment';D.mkdir(exist_ok=True)
    with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
        initial=cold('preimage');reg=R/'09_configs/research_programs_v1.json';registry=reg.read_bytes()
        policy_ref=json.loads(registry)['development_supply'];policy=R/policy_ref['path'];policy_raw=policy.read_bytes()
        requests=policy.parent/'requests'
        preserved={str(p):io.sha(p.read_bytes()) for p in requests.rglob('*') if p.is_file()}
        planned=[]
        order={'research_development_supply_contract.py':0,'research_development_publication.py':1,'research_development_supply.py':2}
        for row in sorted(manifest['changed_files'],key=lambda r:order[Path(r['target']).name]):
            target=R/row['target'];before=target.read_bytes();after=(P/row['candidate']).read_bytes()
            assert io.sha(before)==row['preimage_sha256'] and io.sha(after)==row['candidate_sha256']
            compile(after,str(target),'exec');io.frozen(D/(target.name+'.preimage'),before)
            planned.append((target,before,after))
        io.frozen(D/'intent.json',io.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':EXPECTED,'changes':manifest['changed_files'],'registry_sha256':io.sha(registry),'policy_sha256':io.sha(policy_raw),'preserved':preserved,'before':initial}))
        applied=[]
        try:
            for target,before,after in planned:
                io.replace_checked(target,before,after);applied.append((target,before,after))
            after_check=cold('candidate')
            assert reg.read_bytes()==registry and policy.read_bytes()==policy_raw
            assert all(io.sha(Path(p).read_bytes())==h for p,h in preserved.items())
        except BaseException:
            for target,before,after in reversed(applied):io.replace_checked(target,after,before)
            restored=cold('preimage')
            io.frozen(D/('failed-restored-'+uuid.uuid4().hex+'.json'),io.encoded(restored))
            raise
        out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'SCOPED_SUPPLY_R3_INSTALLED',
          'manifest_sha256':EXPECTED,'changes':manifest['changed_files'],'postdeploy':after_check,
          'policy_unchanged':True,'requests_decisions_unchanged':preserved,
          'registry_unchanged':True,'model_calls':0,'economic_dispatches':0,
          'rollback':'Guarded code preimages; native restored-preimage behavior tests retained; no whole-registry rollback',
          'independent_acceptance':False}
        io.frozen(D/'receipt.json',io.encoded(out))
print(json.dumps(out))
''',430 if args.action=='qualify' else 90)
save('supply-r3-'+args.action+'.json', value)
print(json.dumps({k:v for k,v in value.items() if k!='results'},ensure_ascii=False,indent=2))
if value['status']=='NATIVE_FAILURE':
    raise SystemExit(1)
