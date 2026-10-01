"""Fresh read-only index/role CAS inputs and existing writer, without raw payloads."""
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
H = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("guard", H.parents[1] / "context.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
def read(p):
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=65536
 return p.read_bytes()
def ref(p,raw):return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
p=D/'knowledge/delivery-checkpoint.json';raw=read(p);idx=json.loads(raw)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'index':dict(ref(p,raw),text=raw.decode()),'roles':[]}
for e in idx['entries']:
 if e['role'] not in ('source_record','coordination','google_upload'):continue
 p=D/e['path'];assert p.resolve().is_relative_to(D);b=read(p)
 assert hashlib.sha256(b).hexdigest()==e['sha256']
 row=dict(ref(p,b),entry=e)
 if e['role']=='google_upload':row['text']=b.decode()
 out['roles'].append(row)
p=D/'offline-collaboration-20260911/existing_index_writer.py';b=read(p)
out['writer']=dict(ref(p,b),text=b.decode())
p=R/'00_root_seed/current_root_package.json';b=read(p);out['root']=ref(p,b)
out['remote_writes']=0;out['economic_bodies_read']=False
print(json.dumps(out))
'''
if __name__ == '__main__':
    value = c.run(CODE, 45)
    with (H / 'current-cas-inputs.json').open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'index': {k:v for k,v in value['index'].items() if k!='text'},
                      'roles': [{k:v for k,v in x.items() if k!='text'} for x in value['roles']],
                      'writer': {k:v for k,v in value['writer'].items() if k!='text'}}))
