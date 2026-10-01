"""Receive the completed independent review verbatim; no signing or rerun."""
import hashlib
import json
from context import B, REMOTE, run, save

out=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,json,hashlib
from pathlib import Path
P=Path(BASE)/'independent-review-01'
assert (P/'exit.json').is_file(),'review_still_running'
files={}
for p in sorted(P.iterdir()):
 if p.is_file() and (p.suffix=='.json' or p.name=='native-output.private.log'):
  raw=p.read_bytes();assert len(raw)<4*1024*1024
  files[p.name]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files}))
''',45)
dest=B/'independent-review-01';dest.mkdir(exist_ok=True)
for name,row in out['files'].items():
    raw=row['text'].encode()
    assert hashlib.sha256(raw).hexdigest()==row['sha256'] and len(raw)==row['bytes']
    path=dest/name
    if path.exists():
        assert path.read_bytes()==raw,'review_drift:'+name
    else:
        with path.open('xb') as f:f.write(raw)
        path.chmod(0o600)
save('independent-review-01/COLLECTED.json',{'at':out['at'],'files':{
    k:{a:b for a,b in v.items() if a!='text'} for k,v in out['files'].items()}})
print(json.dumps({k:json.loads(v['text']) for k,v in out['files'].items()
                  if k in ('acceptance-consumption-receipt.json','governance-receipt.json','tests.json','exit.json')},ensure_ascii=False,indent=2))
