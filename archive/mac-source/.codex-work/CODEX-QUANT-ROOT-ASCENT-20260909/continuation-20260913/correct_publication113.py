"""Mechanical version-reference repair before any 113 production publication."""
import ast
import base64
import hashlib
import json
from pathlib import Path
from deploy_worker import run,save,REMOTE
B=Path(__file__).resolve().parent;P=B/'publication113'
sha=lambda b:hashlib.sha256(b).hexdigest()

if __name__=='__main__':
 pins=json.loads((P/'build-receipt.json').read_bytes())
 receipt=(P/'worker-v113/CAS_RECEIPT.json').read_bytes()
 source=(B/'publication/publish_worker_v112.py').read_text()
 text=source.replace('112','113').replace('111','112')
 tree=ast.parse(text);lines=text.splitlines(keepends=True)
 for node in reversed(tree.body):
  if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):
   key=node.targets[0].id
   if key in ('PINS','RECEIPT_SHA'):
    value={112:pins['base'],113:pins['target']} if key=='PINS' else sha(receipt)
    lines[node.lineno-1:node.end_lineno]=[key+' = '+repr(value)+'\n']
 new={'publish_worker_v113.py':''.join(lines).encode(),
      'test_publication113.py':(B/'publication/test_publication112.py').read_text().replace('112','113').replace('111','112').encode()}
 payload={}
 for n,b in new.items():
  path=P/n;old=path.read_bytes();compile(b,n,'exec')
  pre=P/'pre-correction-1'/n;pre.parent.mkdir(exist_ok=True)
  with pre.open('xb') as f:f.write(old)
  path.write_bytes(b)
  payload[n]={'old_sha256':sha(old),'new_sha256':sha(b),'body':base64.b64encode(b).decode()}
 code='PAYLOAD='+repr(payload)+'; BASE='+repr(REMOTE)+r'''
import base64,hashlib,json,os,pathlib
B=pathlib.Path(BASE);P=B/'publication113'
assert not (B/'worker113-publish.json').exists(),'no post-publication mutation'
out=[]
for n,r in PAYLOAD.items():
 p=P/n;old=p.read_bytes();assert hashlib.sha256(old).hexdigest()==r['old_sha256']
 pre=P/'pre-correction-1'/n;pre.parent.mkdir(exist_ok=True)
 with pre.open('xb') as f:f.write(old)
 raw=base64.b64decode(r['body']);assert hashlib.sha256(raw).hexdigest()==r['new_sha256']
 temp=P/(n+'.correction-tmp')
 with temp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 os.replace(temp,p)
 out.append({'path':str(p),'before':r['old_sha256'],'after':r['new_sha256'],'preimage':str(pre)})
result={'files':out,'runtime_mutation':False,'reason':'First generator left old 111 references in nested template substitutions. Direct reuse of verified 112 publisher/test advances exactly one version.'}
with (B/'publication113-correction.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps(result))
'''
 save('publication113-correction.json',run(code))
