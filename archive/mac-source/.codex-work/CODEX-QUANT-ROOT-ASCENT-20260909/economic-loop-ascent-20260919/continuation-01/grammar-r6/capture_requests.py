"""Retain exact current/historical request policies for byte reconstruction."""
import base64
import json
from pathlib import Path
import sys
from snapshot import HERE,sha,enc,freeze

sys.path.insert(0,str(HERE.parent));import context
container=HERE.parent/'chain-evidence/20260920T010645892261Z.json'
data=json.loads(container.read_bytes())
paths=[]
for row in data['rounds']:
    paths.extend([row['request_reference']['path'],str(Path(row['request_reference']['path']).parents[2]/'policy.json')])
code='''
import base64,hashlib,json
from pathlib import Path
out={}
for name in %r:
 p=Path(name);b=p.read_bytes();assert len(b)<1000000
 out[name]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'base64':base64.b64encode(b).decode()}
print(json.dumps(out))
''' % paths
out=context.run(code,60);rows=[]
for i,row in enumerate(data['rounds']):
    target=HERE/'requests'/str(i+1)
    records={}
    for name,path in [('request',row['request_reference']['path']),('policy',str(Path(row['request_reference']['path']).parents[2]/'policy.json'))]:
        item=out[path];raw=base64.b64decode(item['base64'],validate=True)
        assert sha(raw)==item['sha256']
        if name=='request':assert sha(raw)==row['request_reference']['sha256']
        freeze(target/(name+'.json'),raw)
        records[name]={'path':path,'sha256':sha(raw),'local':str((target/(name+'.json')).relative_to(HERE))}
    rows.append(records)
freeze(HERE/'requests/manifest.json',enc({'container_sha256':sha(container.read_bytes()),'rows':rows,'production_writes':0}))
print(json.dumps(rows))
