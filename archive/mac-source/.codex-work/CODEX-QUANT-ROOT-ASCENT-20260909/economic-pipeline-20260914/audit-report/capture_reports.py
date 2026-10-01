"""Exact sealed/report/receipt source copies, guarded read-only Hub capture."""
from capture import HERE,guard,save
import hashlib,json
CODE=r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');D=R/'04_reports/operating_daily/qf-daily-20260914-bj0600'
paths=[R/'13_cold_archives/reporting_dimensions_preimage_20260914C1.py',R/'10_scripts/operating_report.py',R/'10_scripts/daily_report_v6.py',R/'04_reports/daily_report_20260914.md']
paths += [D/name for name in ('seal.json','current.json','delivery.json','delivery_message.md','previous_window_revision.json','revisions/0001.md','revisions/0001.json','revisions/0002.md','revisions/0002.json')]
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'missing':[],'Hub_writes':0}
for p in paths:
 if not p.exists():out['missing'].append(str(p));continue
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=2*1024*1024
 before=p.stat();raw=p.read_bytes();after=p.stat()
 assert (before.st_ino,before.st_mtime_ns,before.st_size)==(after.st_ino,after.st_mtime_ns,after.st_size)
 out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
print(json.dumps(out))
'''
def extract(snapshot):
    for row in snapshot['files']:
        rel=row['path'].removeprefix('/opt/quant-fabric/')
        assert rel!=row['path'] and '..' not in rel.split('/')
        dest=HERE/'remote'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        raw=row['text'].encode();assert hashlib.sha256(raw).hexdigest()==row['sha256']
        if dest.exists():assert dest.read_bytes()==raw
        else:
            with dest.open('xb') as f:f.write(raw)
if __name__=='__main__':
    result=guard.run(CODE,40);dest,sha=save('reports',result)
    extract(result)
    extract(json.loads((HERE/'fresh-20260914T012806339546Z.json').read_text()))
    print(json.dumps({'snapshot':str(dest),'sha256':sha,'files':[{k:v for k,v in row.items() if k!='text'} for row in result['files']],'missing':result['missing']}))
