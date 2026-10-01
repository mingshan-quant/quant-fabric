"""Exact, bounded source/config captures through the guarded project transport."""
import hashlib,json,sys
from context import B,run,save
paths=sys.argv[1:]
assert paths and all(p.startswith(('10_scripts/','09_configs/schemas/','11_packages/strategy_family_candidates/','04_reports/','14_ledgers/')) and '..' not in p.split('/') for p in paths)
v=run('PATHS='+repr(paths)+r'''
import hashlib,json,datetime
from pathlib import Path
R=Path('/opt/quant-fabric');out={}
for rel in PATHS:
 p=R/rel
 if not p.is_file():out[rel]={'missing':True};continue
 if p.stat().st_size>1200000:out[rel]={'too_large':p.stat().st_size};continue
 raw=p.read_bytes();out[rel]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
print(json.dumps(out))
''',90)
for rel,e in v.items():
 if 'text' not in e:continue
 p=B/'source'/rel;p.parent.mkdir(parents=True,exist_ok=True);raw=e['text'].encode()
 assert hashlib.sha256(raw).hexdigest()==e['sha256']
 if p.exists():assert p.read_bytes()==raw,rel
 else:p.write_bytes(raw)
print(json.dumps({k:{z:x for z,x in v.items() if z!='text'} for k,v in v.items()}))
