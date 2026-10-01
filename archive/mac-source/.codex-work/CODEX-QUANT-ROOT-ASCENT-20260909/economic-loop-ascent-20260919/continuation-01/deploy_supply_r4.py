"""Main-owned single-file R4 qualification and guarded deployment."""
import argparse
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

p = argparse.ArgumentParser()
p.add_argument('--action', choices=('qualify', 'install'), required=True)
a = p.parse_args()
folder = B/'supply-completion-r4'
expected = 'a84cc0844d4fe6ae8910e74918e61210aac408c40a84465f933d557aef84cfd8'
assert hashlib.sha256((folder/'MANIFEST.json').read_bytes()).hexdigest() == expected
manifest = json.loads((folder/'MANIFEST.json').read_bytes())
files = [folder/'MANIFEST.json', folder/'DELIVERY.json']
for row in manifest['files']:
    path = (folder/row['path']).resolve(strict=True)
    assert path.is_relative_to(folder.resolve()) and not path.is_symlink()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256']
    files.append(path)
if not (B/'supply-r4-stage.json').exists():
    save('supply-r4-stage.json', stage_files(files))
result = run('BASE='+repr(REMOTE)+'\nACTION='+repr(a.action)+'\nEXPECTED='+repr(expected)+'\n'+r'''
import datetime,hashlib,importlib.util,json,subprocess,sys,uuid
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'supply-completion-r4'
spec=importlib.util.spec_from_file_location('io',B.parent/'program_activation.py');io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
assert io.sha((P/'MANIFEST.json').read_bytes())==EXPECTED
m=json.loads((P/'MANIFEST.json').read_bytes())
for row in m['files']:
 path=(P/row['path']).resolve(strict=True);assert path.is_relative_to(P.resolve())
 assert io.sha(path.read_bytes())==row['sha256']
target=R/'10_scripts/research_development_supply.py'
before=(P/'preimage'/target.name).read_bytes();after=(P/'candidate'/target.name).read_bytes()
assert io.sha(before)=='896d095740a7f7dbcf7fab0ffb00f19a4855b2a24fa83511b1c9a61e0da374a2'
assert io.sha(after)=='5424b3e278f864f94d321755174c05b8a4b022319cba2b318fd5afe3e403d8da'
if ACTION=='qualify':
 results=[]
 for variant in ('candidate','preimage'):
  old=set((P/'native-runs').glob('*/result.json'))
  proc=subprocess.run([sys.executable,'-B',str(P/'qualify.py'),'--variant',variant,'--output',str(P/'native-runs')],capture_output=True,text=True,timeout=180)
  new=set((P/'native-runs').glob('*/result.json'))-old
  assert len(new)==1,{'exit':proc.returncode,'stderr':proc.stderr[-1500:]}
  path=new.pop();report=json.loads(path.read_bytes())
  results.append({'variant':variant,'exit_code':proc.returncode,'path':str(path),'sha256':io.sha(path.read_bytes()),'report':report})
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':EXPECTED,
  'status':'NATIVE_QUALIFIED' if all(x['exit_code']==0 and not x['report']['errors'] and not x['report']['failures'] and x['report']['source_unchanged'] for x in results) else 'NATIVE_FAILURE',
  'results':results,'production_writes':0,'model_calls':0}
 io.frozen(B/'supply-r4-qualify.json',io.encoded(out))
else:
 q=json.loads((B/'supply-r4-qualify.json').read_bytes())
 assert q['status']=='NATIVE_QUALIFIED' and q['manifest_sha256']==EXPECTED
 D=P/'deployment'
 with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
  assert target.read_bytes()==before
  reg=R/'09_configs/research_programs_v1.json';registry=reg.read_bytes()
  policy=R/json.loads(registry)['development_supply']['path']
  preserved={str(policy):io.sha(policy.read_bytes())}
  preserved.update({str(p):io.sha(p.read_bytes()) for p in (policy.parent/'requests').rglob('*') if p.is_file()})
  compile(after,str(target),'exec')
  io.frozen(D/'research_development_supply.py.preimage',before)
  io.frozen(D/'intent.json',io.encoded({'manifest_sha256':EXPECTED,'registry_sha256':io.sha(registry),'preserved':preserved}))
  io.replace_checked(target,before,after)
  try:
   probe="import sys,hashlib,json;sys.path.insert(0,'/opt/quant-fabric/10_scripts');import research_development_supply as s;print(json.dumps({'path':s.__file__,'sha256':hashlib.sha256(open(s.__file__,'rb').read()).hexdigest(),'legacy_policy_load':s.policy_from_registry(s.ROOT,s.datetime.now(s.timezone.utc))[0]['policy_id']}))"
   proc=subprocess.run([sys.executable,'-B','-c',probe],capture_output=True,text=True,timeout=20)
   assert proc.returncode==0,proc.stderr[-1500:]
   cold=json.loads(proc.stdout);assert cold['sha256']==io.sha(after)
   assert reg.read_bytes()==registry and all(io.sha(Path(p).read_bytes())==h for p,h in preserved.items())
  except BaseException:
   io.replace_checked(target,after,before)
   io.frozen(D/('failed-restored-'+uuid.uuid4().hex+'.json'),io.encoded({'restored_sha256':io.sha(target.read_bytes())}))
   raise
  out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'SCOPED_COMPLETION_RECEIVER_R4_INSTALLED',
   'target':str(target),'candidate_sha256':io.sha(after),'preimage_sha256':io.sha(before),'manifest_sha256':EXPECTED,
   'cold_runtime':cold,'registry_unchanged':True,'preserved':preserved,'model_calls':0,'economic_dispatches':0,'independent_acceptance':False}
  io.frozen(D/'receipt.json',io.encoded(out));io.frozen(B/'supply-r4-install.json',io.encoded(out))
print(json.dumps(out))
''', 430 if a.action == 'qualify' else 90)
save('supply-r4-'+a.action+'.json', result)
print(json.dumps({k:v for k,v in result.items() if k!='results'}, indent=2))
if result['status']=='NATIVE_FAILURE':
    raise SystemExit(1)
