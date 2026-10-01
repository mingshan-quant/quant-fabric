"""Bounded source/schema/schedule metadata only; never run a production producer."""
import json
from pathlib import Path
import sys

N = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(N))
from context import run

result = run(r'''
from pathlib import Path
import datetime, hashlib, json, sqlite3, subprocess
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host_guard':'PASS'}
folder=R/'04_reports/operating_daily/qf-daily-20260913-bj0600'
p=folder/'current.json';raw=p.read_bytes();pointer=json.loads(raw)
out['pointer']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),**pointer}
p=folder/pointer['json']['path'];raw=p.read_bytes();report=json.loads(raw)
out['sealed_metadata']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),
    **{k:report.get(k) for k in ('report_id','window','as_of','generated_at','revision','coverage_complete','source_identity','gaps')},
    'canonical':report.get('source_watermarks',{}).get('canonical'),
    'seven_dimension_schema':report.get('seven_dimensions',{}).get('schema')}
p=R/'14_ledgers/v8_canonical_core.sqlite3'
c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=1);c.execute('PRAGMA query_only=ON')
out['database']={'path':str(p),'exists':p.is_file(),'size':p.stat().st_size,
    'tables':{t:[r[1:3] for r in c.execute('PRAGMA table_info('+t+')')] for t in ('commits','outbox','kernel_meta')},
    'json1_constant_check':c.execute("SELECT json_extract('{\"constant\":1}','$.constant')").fetchone()[0]}
c.close()
p=R/'09_configs/hermes/cron/jobs.json';raw=p.read_bytes();jobs=json.loads(raw)['jobs']
out['jobs']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'selected':[{k:j.get(k) for k in
    ('id','name','enabled','no_agent','script','schedule','workdir','last_run_at','last_status','next_run_at')}
    for j in jobs if j.get('id') in ('fa3182fe5911','a0d694f41de7')]}
r=subprocess.run(['crontab','-l'],capture_output=True,text=True,timeout=3)
out['os_daily_schedule']={'status':r.returncode,'matched_lines':[line for line in r.stdout.splitlines() if 'daily_report.sh' in line]}
# Report metadata is public derived control state; no changes/economic arrays or private result bodies are returned.
print(json.dumps(out))
''', 35)
p = N/'report/fresh-source-diagnosis.json'
with p.open('x') as handle:
    json.dump(result, handle, indent=2)
print(json.dumps(result, indent=2))
