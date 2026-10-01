"""Restore declared read-only test custody, never an active runtime input."""
import base64
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save

items=json.loads((B/'grammar-r6/TEST_INPUTS.json').read_bytes())['inputs']
payload=[]
for row in items:
 p=Path(row['path']);name=str(p.relative_to(B.parent));raw=p.read_bytes()
 assert hashlib.sha256(raw).hexdigest()==row['sha256'] and len(raw)==row['bytes']
 assert len(raw)<2*1024*1024
 payload.append({'relative':name,'sha256':row['sha256'],'bytes':row['bytes'],'role':row['role'],'base64':base64.b64encode(raw).decode()})
out=run('BASE='+repr(REMOTE.rsplit('/',1)[0])+'\nPAYLOAD='+repr(payload)+'\n'+r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
from research_development_supply import frozen
B=Path(BASE);out=[]
for row in PAYLOAD:
 rel=Path(row['relative']);assert not rel.is_absolute() and '..' not in rel.parts
 p=B/rel;assert p.resolve().is_relative_to(B.resolve()) and not p.is_symlink()
 raw=base64.b64decode(row['base64'],validate=True)
 assert hashlib.sha256(raw).hexdigest()==row['sha256'] and len(raw)==row['bytes']
 existed=p.exists();frozen(p,raw)
 out.append({k:v for k,v in row.items() if k!='base64'}|{'path':str(p),'already_present':existed})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out,
 'scope':'historical read-only test dependencies; not admitted, dispatched or active market input',
 'model_calls':0,'economic_attempts':0}))
''',90)
save('grammar-r6-fixture-custody.json',out)
print(json.dumps({'files':len(out['files']),'new_bytes':sum(x['bytes'] for x in out['files'] if not x['already_present']), 'scope':out['scope']}))
