"""Custody-only copying of Acceptor-created temporary evidence, not execution."""
import base64
import hashlib
import json
import argparse
from context import B, REMOTE, run, save

parser=argparse.ArgumentParser()
parser.add_argument('--review',choices=('04','05'),default='04')
number=parser.parse_args().review
review='independent-review-'+number
tmp={'04':'/tmp/qfir04','05':'/tmp/ir05'}[number]
value=run('BASE='+repr(REMOTE)+'\nREVIEW='+repr(review)+'\nTMP='+repr(tmp)+r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
from research_development_supply import frozen
B=Path(BASE);src=Path(TMP);dest=B/(REVIEW+'-custody')
assert (B/REVIEW/'exit.json').is_file()
out=[]
for p in sorted(src.iterdir()):
 assert not p.is_symlink()
 if not p.is_file():continue
 assert (p.suffix in ('.py','.log','.json','.txt','.diff','.md') or p.name in ('a1','a2','b1','b2')) and p.stat().st_size<4*1024*1024
 raw=p.read_bytes();target=dest/p.name;frozen(target,raw)
 out.append({'source_path':str(p),'custody_path':str(target),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()})
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'role':'BUILDER_CUSTODY_ONLY','execution':False,'independent_acceptance_created':False,'files':[{k:v for k,v in r.items() if k!='base64'} for r in out]}
frozen(dest/'receipt.json',(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode())
print(json.dumps({'receipt':receipt,'files':out}))
''',60)
dest=B/(review+'-custody');dest.mkdir(exist_ok=True)
for row in value['files']:
 raw=base64.b64decode(row['base64']);assert hashlib.sha256(raw).hexdigest()==row['sha256']
 p=dest/row['custody_path'].rsplit('/',1)[1]
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as f:f.write(raw)
save(review+'-custody/receipt.json',value['receipt'])
print(json.dumps(value['receipt']))
