import json
import sys
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from context import run

CODE=r'''
from pathlib import Path
import datetime, hashlib, json, sqlite3, time
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in ['10_scripts/operating_report.py','10_scripts/reporting_dimensions.py','10_scripts/daily_report_v6.py','09_configs/hermes/scripts/daily_report_deliver_existing.sh','09_configs/hermes/scripts/daily_report_generate_0600.sh']:
 p=R/rel
 if p.is_file() and p.stat().st_size<300000:
  raw=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=1)
c.execute('PRAGMA query_only=ON')
out['ledger_sizes']=[list(row) for row in c.execute('SELECT ledger_path,count(*),sum(length(payload_json)),max(length(payload_json)) FROM outbox GROUP BY ledger_path')]
out['command_types']=[list(row) for row in c.execute('SELECT command_type,count(*) FROM commands GROUP BY command_type')]
out['recent_command_ids']=[list(row) for row in c.execute('SELECT command_id,command_type,created_at FROM commands ORDER BY created_at DESC LIMIT 15')]
c.close()
sys_path=str(R/'10_scripts')
import sys
sys.path.insert(0,sys_path)
import reporting_snapshot as s
at=datetime.datetime.now(datetime.timezone.utc)
t=time.monotonic();rows,source=s._read_canonical_once(R,at,timeout_seconds=18)
out['baseline']={'source':source,'row_count':len(rows),'elapsed':time.monotonic()-t}
if source['status']=='READ':out['baseline']['task_ids']=sorted({r['task_id'] for r in rows})
report=json.loads((R/'04_reports/operating_daily/qf-daily-20260919-bj0600/current.json').read_bytes())
out['current_report_pointer']=report
out['program_state']=json.loads((R/'14_ledgers/research_program_state.json').read_bytes())
print(json.dumps(out))
'''
out=run(CODE,limit=90)
for rel,item in out['files'].items():
 p=BASE/'preimage'/rel;p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():p.write_text(item['text'])
 else:assert p.read_text()==item['text']
with (BASE/'reader-inspection.json').open('x') as f:json.dump({**out,'files':{k:{a:b for a,b in v.items() if a!='text'} for k,v in out['files'].items()}},f,indent=2)
print(json.dumps({k:v for k,v in out.items() if k not in ('files','program_state')},indent=2))
