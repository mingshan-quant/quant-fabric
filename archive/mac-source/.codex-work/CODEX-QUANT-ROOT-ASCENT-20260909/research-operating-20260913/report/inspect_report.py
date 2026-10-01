"""Read-only Hub report consumer snapshot. No execution of production producers."""
import hashlib
import json
from pathlib import Path
import sys
import runpy

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent))
run = runpy.run_path(str(B.parent / 'context.py'), run_name='report_context')['run']

CODE = r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric')
paths=[R/'10_scripts/daily_report.sh',R/'10_scripts/daily_report_v6.py',R/'09_configs/hermes/scripts/daily_report_deliver_existing.sh']
paths+=list((R/'10_scripts').glob('*operating*daily*'))
paths+=list((R/'10_scripts').glob('*daily*report*'))
paths+=list((R/'04_reports/operating_daily/qf-daily-20260913-bj0600/revisions').glob('0001.*'))
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'ledger_names':[]}
for p in sorted(set(paths)):
 if p.is_file() and p.stat().st_size<500000:
  raw=p.read_bytes();out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
out['ledger_names']=[p.name for p in (R/'14_ledgers').iterdir() if p.is_file()]
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_text())['jobs']
out['jobs']=[j for j in jobs if 'daily' in str(j.get('name','')).lower() and 'evolution' not in str(j.get('name','')).lower()]
print(json.dumps(out,ensure_ascii=False))
'''

if __name__ == '__main__':
    d = run(CODE, 90)
    p = B / 'report-source-p0.json'
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n')
    for name, record in d['files'].items():
        q = B / 'preimage' / Path(name).relative_to('/opt/quant-fabric')
        q.parent.mkdir(parents=True, exist_ok=True)
        raw = record['text'].encode()
        assert hashlib.sha256(raw).hexdigest() == record['sha256']
        q.write_bytes(raw)
    print(json.dumps({'at':d['at'],'files':{k:{x:v[x] for x in ('sha256','bytes')} for k,v in d['files'].items()},'jobs':d['jobs']},ensure_ascii=False,indent=2))
