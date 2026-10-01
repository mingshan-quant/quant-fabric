"""Preserve native review output byte-for-byte; never generate a verdict."""
import hashlib
import json
import argparse
from context import B, REMOTE, run, save

parser=argparse.ArgumentParser()
parser.add_argument('--review',choices=('04','05','06','07','08'),default='04')
review='independent-review-'+parser.parse_args().review
value=run('BASE='+repr(REMOTE)+'\nREVIEW='+repr(review)+r'''
import datetime,hashlib,json
from pathlib import Path
P=Path(BASE)/REVIEW
assert (P/'exit.json').is_file(),'review_still_running'
files={}
for p in sorted(P.iterdir()):
 if p.is_file() and p.suffix in ('.json','.md','.txt','.log'):
  raw=p.read_bytes();assert len(raw)<4*1024*1024
  files[p.name]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files}))
''',45)
dest=B/review;dest.mkdir(exist_ok=True)
for name,row in value['files'].items():
 raw=row['text'].encode();assert hashlib.sha256(raw).hexdigest()==row['sha256']
 p=dest/name
 if p.exists():assert p.read_bytes()==raw,'review_drift:'+name
 else:
  with p.open('xb') as stream:stream.write(raw)
  p.chmod(0o600)
save(review+'/COLLECTED.json',{'at':value['at'],'files':{
 key:{k:v for k,v in row.items() if k!='text'} for key,row in value['files'].items()}})
print(json.dumps({key:row['text'] for key,row in value['files'].items()
 if key in ('acceptance-consumption-receipt.json','governance-receipt.json','tests.json','exit.json','scope-verdict.json','native-output.private.log')},ensure_ascii=False,indent=2))
