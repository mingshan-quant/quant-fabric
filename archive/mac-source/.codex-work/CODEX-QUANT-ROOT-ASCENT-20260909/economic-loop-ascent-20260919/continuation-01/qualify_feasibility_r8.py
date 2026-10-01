"""Main native qualification; reuses the pinned R7 fixture, never live state."""
import json
from context import B, REMOTE, run, save, stage_files

files=[]
for folder in ('proposal-feasibility-r8-final',):
    files.extend(p for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
files.extend(B/p for p in ('material-chain/20260920T024732535273Z.json',
                           'independent-review-04-custody/repair4_policy.json'))
staged=stage_files(files)
save('r8-stage-final.json',staged)
result=run('BASE='+repr(REMOTE)+'\nFILES='+repr(staged['files'])+'\n'+r'''
import datetime,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
B=Path(BASE);D=B/'r8-native-final';fixture=D/'economic-loop-ascent-20260919';C=fixture/'continuation-01'
if D.exists():raise ValueError('reconcile_existing_qualification')
for row in FILES:
 p=Path(row['path'])
 if not p.is_absolute():p=B/p
 if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('stage_hash:'+str(p))
shutil.copytree(B/'r7-native/economic-loop-ascent-20260919',fixture)
for folder in ('proposal-feasibility-r8-final','proposal-feasibility-r8-review'):
 shutil.copytree(B/folder,C/folder)
for name in ('material-chain/20260920T024732535273Z.json','independent-review-04-custody/repair4_policy.json'):
 p=C/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(B/name,p)
inventory=[]
for p in sorted(fixture.rglob('*')):
 if p.is_file() and '__pycache__' not in p.parts:
  inventory.append({'path':str(p.relative_to(fixture)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size})
(D/'input-manifest.json').write_text(json.dumps({'files':inventory,'isolated_test_only':True},indent=2)+'\n')
checks=[]
behavior_python='/opt/quant-fabric/06_services/freqtrade/venv/bin/python'
for optimized in (False,True):
 for scope,args in [('proposal-feasibility-r8-final',['qualify.py']),
                    ('proposal-feasibility-r8-review',['challenge.py','--candidate',str(C/'proposal-feasibility-r8-final/candidate'),'--output',str(D/('challenge-optimized.json' if optimized else 'challenge.json'))]),
                    ('proposal-feasibility-r8-review',['-m','unittest','-v','test_receiver'])]:
  command=['nice','-n','15',behavior_python,'-B']+(['-O'] if optimized else [])+args
  env=dict(os.environ,QF_R8_CANDIDATE=str(C/'proposal-feasibility-r8-final/candidate'))
  p=subprocess.run(command,cwd=C/scope,env=env,capture_output=True,text=True,timeout=180)
  checks.append({'scope':scope,'optimized':optimized,'command':command,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
  if p.returncode:break
 if checks[-1]['returncode']:break
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'NATIVE_PASS' if len(checks)==6 and all(x['returncode']==0 for x in checks) else 'NATIVE_FAIL',
 'checks':checks,'input_manifest_sha256':hashlib.sha256((D/'input-manifest.json').read_bytes()).hexdigest(),
 'production_mutations':0,'model_calls':0,'economic_attempts':0}
with (D/'qualification.json').open('x') as f:json.dump(out,f,indent=2);f.write('\n')
print(json.dumps(out))
''',1100)
save('r8-native-qualification-final.json',result)
print(json.dumps({'at':result['at'],'status':result['status'],
 'checks':[{'scope':x['scope'],'optimized':x['optimized'],'returncode':x['returncode'],'stderr_tail':x['stderr'][-400:]} for x in result['checks']]},indent=2))
if result['status']!='NATIVE_PASS':raise SystemExit(1)
