"""Read only two existing consumer sources; no projection invocation."""
import json
import publish_knowledge as p

code = 'PATHS=' + repr(['/opt/quant-fabric/10_scripts/mission_live_facts.py', p.PARENT + '/' + p.WRITER]) + r'''
from pathlib import Path
import datetime, hashlib, json
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'Hub_writes':0}
for name in PATHS:
 q=Path(name)
 assert q.resolve()==q and q.is_file() and q.stat().st_size<=131072
 raw=q.read_bytes()
 out['files'].append({'path':name,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
print(json.dumps(out))
'''
if __name__ == '__main__':
    result = p.transport().run(code, 40)
    path = p.save('consumer-source-r2-' + p.k.sha(p.k.encode(result)) + '.json', result)
    print(json.dumps({'snapshot':str(path),'files':[{k:v for k,v in r.items() if k != 'text'} for r in result['files']]}))
