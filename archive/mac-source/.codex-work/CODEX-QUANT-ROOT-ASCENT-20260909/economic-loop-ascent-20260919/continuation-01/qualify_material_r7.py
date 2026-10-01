"""Run Main integration qualification in an isolated, hashed Hub fixture tree."""
import datetime
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files

base = B/'r7-native/economic-loop-ascent-20260919'
orig = B.parent
mapping = {}
def add(source, relative=None):
    rel = relative or source.relative_to(orig)
    mapping[str(rel)] = source
for scope in ('material-projection-r7','material-reopen-r7'):
    for p in (B/scope).rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts: add(p)
dependencies=json.loads((B/'material-projection-r7/DEPENDENCIES.json').read_bytes())
for row in dependencies['files']:
    p=orig/row['path']
    if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('dependency_changed:'+str(p))
    add(p)
# Keep both candidate generations immutable, including their history tests.
# The receiver test exposes an explicit candidate-path override.
revision=B/'material-projection-r7/revision-01'
if not (revision/'DELIVERY.json').is_file():raise ValueError('projection_revision_not_frozen')
if not (B/'material-reopen-r7/DELIVERY.json').is_file():raise ValueError('receiver_not_frozen')
inventory=[]
for rel,p in sorted(mapping.items()):
    raw=p.read_bytes();dest=base/rel;dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():
        if dest.read_bytes()!=raw:raise ValueError('immutable_fixture_conflict:'+rel)
    else:
        with dest.open('xb') as f:f.write(raw)
    inventory.append({'path':rel,'source':str(p.relative_to(orig)),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
save('r7-native/input-manifest.json',{'files':inventory,'test_only':True,'production_writes':False})
save('r7-native/stage.json',stage_files([p for p in (B/'r7-native').rglob('*') if p.is_file() and p.name!='stage.json']))
receipt=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,hashlib,json,os,subprocess,sys
from pathlib import Path
B=Path(BASE);root=B/'r7-native/economic-loop-ascent-20260919';C=root/'continuation-01'
manifest=B/'r7-native/input-manifest.json'
for row in json.loads(manifest.read_bytes())['files']:
 if hashlib.sha256((root/row['path']).read_bytes()).hexdigest()!=row['sha256']:raise ValueError('fixture_hash')
checks=[]
for optimized in (False,True):
 for scope,entry in [('material-projection-r7/revision-01',['qualify.py']),
                     ('material-reopen-r7',['-m','unittest','-v','test_reopen','test_transaction'])]:
  command=['nice','-n','15',sys.executable,'-B']+(['-O'] if optimized else [])+entry
  env=dict(os.environ,QF_R7_MATERIAL_CANDIDATE=str(C/'material-projection-r7/revision-01/candidate'))
  p=subprocess.run(command,cwd=C/scope,env=env,capture_output=True,text=True,timeout=180)
  checks.append({'scope':scope,'optimized':optimized,'command':command,'returncode':p.returncode,
                 'stdout':p.stdout,'stderr':p.stderr})
  if p.returncode:break
 if checks[-1]['returncode']:break
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'NATIVE_PASS' if all(x['returncode']==0 for x in checks) and len(checks)==4 else 'NATIVE_FAIL',
 'checks':checks,'input_manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),
 'runtime_mutations':0,'model_calls':0,'economic_executions':0}
target=B/'r7-native/qualification.json'
with target.open('x') as f:json.dump(out,f,indent=2);f.write('\n')
print(json.dumps(out))
''', 800)
save('r7-native-qualification.json',receipt)
print(json.dumps({'at':receipt['at'],'status':receipt['status'],
 'checks':[{'scope':x['scope'],'optimized':x['optimized'],'returncode':x['returncode'],
            'summary':x['stderr'][-300:]} for x in receipt['checks']]},indent=2))
if receipt['status']!='NATIVE_PASS':raise SystemExit(1)
