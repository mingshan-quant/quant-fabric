"""Verify frozen/evidence/source identities; never run another experiment or send."""
import json
from context import B, REMOTE, run, save

result=run('BASE='+repr(REMOTE)+r'''
import datetime,hashlib,json
from pathlib import Path
B=Path(BASE);M=B/'frozen/delivery-manifest.json';raw=M.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='24d3de54fdbc7f539b179babfcbcaa7e87ec3c988d84d6f14db99ce2ceb029fd'
m=json.loads(raw);checks=[]
for r in m['files']+m['evidence_references']+m['deployed_runtime']:
 p=Path(r['path']);b=p.read_bytes()
 checks.append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'expected_sha256':r['sha256'],'match':hashlib.sha256(b).hexdigest()==r['sha256'],'bytes':len(b)})
assert all(r['match'] for r in checks),'IDENTITY_DRIFT'
root=Path('/opt/quant-fabric/00_root_seed/current_root_package.json')
assert hashlib.sha256(root.read_bytes()).hexdigest()==m['active_root_sha256']
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'ALL_BOUND_REFERENCES_MATCH','checks':checks,'root_sha256':m['active_root_sha256'],'manifest_sha256':hashlib.sha256(raw).hexdigest(),'independent_acceptance':False,'economic_execution':False,'messages_sent':0}))
''',180)
save('runtime/final-identity-readback.json',result)
print(json.dumps({k:v for k,v in result.items() if k!='checks'}))
