"""Read the established producers without running, mutating, or sending."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
r = Path('/opt/quant-fabric')
jobs_path = r / '09_configs/hermes/cron/jobs.json'
raw = jobs_path.read_bytes()
assert len(raw) < 2 * 1024 * 1024
jobs = json.loads(raw)['jobs']
job = [x for x in jobs if x.get('id') == 'fa3182fe5911']
assert len(job) == 1
keys = ('id','name','enabled','no_agent','schedule','state','script','last_run_at',
        'last_status','next_run_at','last_dispatch','last_error','last_delivery_error')
producer = Path('/var/spool/cron/root').read_text()
lines = [line for line in producer.splitlines() if 'daily_report.sh' in line]
paths = ['10_scripts/daily_report.sh','10_scripts/daily_report_v6.py',
         '09_configs/hermes/scripts/daily_report_deliver_existing.sh']
sources = {}
for path in paths:
    b = (r / path).read_bytes()
    sources[path] = {'size_bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest()}
print(json.dumps({'at_utc': datetime.now(timezone.utc).isoformat(),
                  'generator_cron': lines, 'delivery': {k: job[0].get(k) for k in keys},
                  'wrappers': sources, 'natural_r14_generation_delivery': 'PENDING',
                  'job_changed_or_invoked': False}, ensure_ascii=False, indent=2))
