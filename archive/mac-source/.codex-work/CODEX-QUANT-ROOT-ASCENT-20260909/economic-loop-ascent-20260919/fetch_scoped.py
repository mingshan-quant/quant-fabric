"""Fetch explicitly selected non-secret source/evidence under the guarded Hub root."""
import hashlib,json,sys
from pathlib import Path
from context import B,run,save

paths=sys.argv[1:]
for path in paths:
    assert not Path(path).is_absolute() and '..' not in Path(path).parts
    assert not any(x in path.lower() for x in ('.env','secret','credential','.key','token.json','config.yaml'))
code='PATHS='+repr(paths)+r'''
import json,hashlib,datetime
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in PATHS:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 assert p.stat().st_size<2*1024*1024,rel
 b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
print(json.dumps(out))
'''
v=run(code,90)
for rel,e in v['files'].items():
 if 'text' not in e:continue
 p=B/'source-snapshot'/rel
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():
  if hashlib.sha256(p.read_bytes()).hexdigest()!=e['sha256']:
   p=p.with_name(p.name+'.'+e['sha256'][:12])
 if not p.exists():p.write_bytes(e['text'].encode())
 e['local_path']=str(p)
 del e['text']
print(json.dumps(v,ensure_ascii=False))
