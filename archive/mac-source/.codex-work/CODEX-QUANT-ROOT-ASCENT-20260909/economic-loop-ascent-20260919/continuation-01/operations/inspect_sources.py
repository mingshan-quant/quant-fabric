"""Bounded, read-only source and schema collection through the parent host guard."""
import hashlib
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent))
from context import run

CODE = r'''
from pathlib import Path
import datetime, hashlib, json, os, sqlite3
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
scripts=R/'10_scripts'
names=['reporting_snapshot.py','daily_evolution_organ.py','operating_daily_report.py']
names += [p.name for p in scripts.glob('test*report*.py')]
names += [p.name for p in scripts.glob('test*daily*.py')]
for name in sorted(set(names)):
 p=scripts/name
 if p.is_file() and p.stat().st_size<300000:
  raw=p.read_bytes();out['files'][str(p.relative_to(R))]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=1)
c.execute('PRAGMA query_only=ON')
out['schema']=[list(row) for row in c.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")]
out['sqlite_version']=sqlite3.sqlite_version
out['table_counts']={name:c.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in ('outbox','commits','commands')}
c.close()
out['root_script_names']=[p.name for p in scripts.glob('*.py') if any(x in p.name for x in ('report','snapshot','daily','capacity'))]
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['report_jobs']=[{k:j.get(k) for k in ('id','name','enabled','schedule','script','next_run_at')} for j in jobs if any(w in j.get('name','').lower() for w in ('daily','report','capacity'))]
out['recent_reports']=[{'path':str(p),'size':p.stat().st_size} for p in sorted((R/'04_reports/operating_daily').glob('*/current.json'))[-3:]]
fs=os.statvfs(R);out['capacity']={'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail}
print(json.dumps(out))
'''

if __name__ == '__main__':
    out = run(CODE, limit=75)
    BASE.mkdir(parents=True, exist_ok=True)
    for rel, item in out['files'].items():
        path = BASE/'preimage'/rel
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = item['text'].encode()
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        if path.exists():
            assert path.read_bytes() == raw
        else:
            path.write_bytes(raw)
    receipt = BASE/'source-inspection.json'
    with receipt.open('x') as f:
        json.dump({**out, 'files':{k:{a:b for a,b in v.items() if a!='text'} for k,v in out['files'].items()}},f,indent=2)
    print(json.dumps({k:v for k,v in out.items() if k!='files'},indent=2))
