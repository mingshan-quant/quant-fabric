"""One opt-in completion-policy successor; no task writer or paid request."""
import argparse
import hashlib
import json
from context import B,REMOTE,run,save,stage_files

p=argparse.ArgumentParser();p.add_argument('--action',choices=('qualify','install'),required=True)
args=p.parse_args();P=B/'receiver-r5'
if not (P/'MANIFEST.json').exists():
    files=[f for f in P.rglob('*') if f.is_file() and '__pycache__' not in f.parts]
    manifest={'schema':'completion_receiver_r5_manifest_v1','parent_r4_manifest_sha256':'a84cc0844d4fe6ae8910e74918e61210aac408c40a84465f933d557aef84cfd8',
        'preimage_sha256':'5424b3e278f864f94d321755174c05b8a4b022319cba2b318fd5afe3e403d8da',
        'candidate_sha256':'b9bed58bd9f0e81a0ac0d2def1ec7aa5958e0841b5a87b49745370aac78d04bb',
        'files':[{'path':str(f.relative_to(P)),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'bytes':f.stat().st_size} for f in sorted(files)],
        'independent_acceptance':False}
    save('receiver-r5/MANIFEST.json',manifest)
manifest=json.loads((P/'MANIFEST.json').read_bytes());expected=hashlib.sha256((P/'MANIFEST.json').read_bytes()).hexdigest()
files=[P/'MANIFEST.json']
for row in manifest['files']:
    f=P/row['path'];assert hashlib.sha256(f.read_bytes()).hexdigest()==row['sha256'];files.append(f)
if not (B/'supply-r5-stage.json').exists():save('supply-r5-stage.json',stage_files(files))
result=run('BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nEXPECTED='+repr(expected)+'\n'+r'''
import datetime,importlib.util,json,subprocess,sys,uuid
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'receiver-r5';R4=B/'supply-completion-r4'
spec=importlib.util.spec_from_file_location('io',B.parent/'program_activation.py');io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
assert io.sha((P/'MANIFEST.json').read_bytes())==EXPECTED
m=json.loads((P/'MANIFEST.json').read_bytes())
assert io.sha((R4/'MANIFEST.json').read_bytes())==m['parent_r4_manifest_sha256']
for folder,rows in ((P,m['files']),(R4,json.loads((R4/'MANIFEST.json').read_bytes())['files'])):
 for row in rows:assert io.sha((folder/row['path']).read_bytes())==row['sha256'],row['path']
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
if ACTION=='qualify':
 results=[]
 for variant in ('candidate','preimage'):
  old=set((P/'qualification').glob('*/result.json'))
  proc=subprocess.run([sys.executable,'-B',str(P/'qualify.py'),'--variant',variant],capture_output=True,text=True,timeout=120)
  new=set((P/'qualification').glob('*/result.json'))-old;assert len(new)==1,proc.stderr[-1500:]
  path=new.pop();report=json.loads(path.read_bytes())
  results.append({'exit_code':proc.returncode,'path':str(path),'sha256':io.sha(path.read_bytes()),'report':report})
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':EXPECTED,
  'status':'NATIVE_QUALIFIED' if all(x['exit_code']==0 and not x['report']['errors'] and not x['report']['failures'] and x['report']['source_unchanged'] for x in results) else 'NATIVE_FAILURE','results':results,'model_calls':0,'production_writes':0}
 io.frozen(B/'supply-r5-qualify.json',io.encoded(out))
else:
 q=json.loads((B/'supply-r5-qualify.json').read_bytes());assert q['status']=='NATIVE_QUALIFIED' and q['manifest_sha256']==EXPECTED
 D=P/'deployment';target=R/'10_scripts/research_development_supply.py'
 with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
  before=target.read_bytes();after=(P/'candidate'/target.name).read_bytes()
  assert io.sha(before)==m['preimage_sha256'] and io.sha(after)==m['candidate_sha256']
  registry=R/'09_configs/research_programs_v1.json';reg=registry.read_bytes()
  policy=R/json.loads(reg)['development_supply']['path'];raw=policy.read_bytes()
  preserved={str(p):io.sha(p.read_bytes()) for p in (policy.parent/'requests').rglob('*') if p.is_file()}
  io.frozen(D/'research_development_supply.py.preimage',before)
  io.frozen(D/'intent.json',io.encoded({'registry_sha256':io.sha(reg),'policy_sha256':io.sha(raw),'preserved':preserved,'manifest_sha256':EXPECTED}))
  compile(after,str(target),'exec');io.replace_checked(target,before,after)
  try:
   code="import sys,json,hashlib;sys.path.insert(0,'/opt/quant-fabric/10_scripts');import research_development_supply as s;print(json.dumps({'source_sha256':hashlib.sha256(open(s.__file__,'rb').read()).hexdigest(),'legacy_policy':s.policy_from_registry(s.ROOT,s.datetime.now(s.timezone.utc))[0]['policy_id']}))"
   proc=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,timeout=20)
   assert proc.returncode==0,proc.stderr[-1500:];cold=json.loads(proc.stdout)
   assert cold['source_sha256']==m['candidate_sha256']
   assert registry.read_bytes()==reg and policy.read_bytes()==raw
   assert all(io.sha(Path(p).read_bytes())==h for p,h in preserved.items())
  except BaseException:
   io.replace_checked(target,after,before)
   io.frozen(D/('failed-restored-'+uuid.uuid4().hex+'.json'),io.encoded({'restored_sha256':io.sha(target.read_bytes())}))
   raise
  out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'SCOPED_COMPLETION_RECEIVER_R5_INSTALLED',
   'manifest_sha256':EXPECTED,'target':str(target),'candidate_sha256':m['candidate_sha256'],'preimage_sha256':m['preimage_sha256'],
   'cold_runtime':cold,'policy_unchanged':True,'registry_unchanged':True,'request_decisions_unchanged':preserved,'model_calls':0,'economic_dispatches':0,'independent_acceptance':False}
  io.frozen(D/'receipt.json',io.encoded(out));io.frozen(B/'supply-r5-install.json',io.encoded(out))
print(json.dumps(out))
''',300 if args.action=='qualify' else 90)
save('supply-r5-'+args.action+'.json',result)
print(json.dumps({k:v for k,v in result.items() if k!='results'},indent=2))
if result['status']=='NATIVE_FAILURE':raise SystemExit(1)
