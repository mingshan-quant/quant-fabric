#!/usr/bin/env python3
"""Capture bounded job-specific journal and native source, never execute the job."""
import hashlib
import json
from pathlib import Path
import subprocess

from inspect_failure import HERE, REMOTE as FAILURE_REMOTE, SSH

REMOTE = FAILURE_REMOTE.split("stage='job_error'")[0] + r'''
stage='job_journal'
import subprocess
r=subprocess.run(['/usr/bin/journalctl','-u','hermes-gateway-cloud-hub.service',
 '--since','2026-09-09 09:50:00 UTC','--until','2026-09-09 10:52:00 UTC',
 '--grep','d786d873fc34|canonical_delivery_notification_dispatch','-o','json','--no-pager','-n','120'],
 capture_output=True,text=True,timeout=8)
assert len(r.stdout)<1048576
messages=[]
for line in r.stdout.splitlines():
 row=json.loads(line);message=str(row.get('MESSAGE',''))
 messages.append({'time_us':row.get('__REALTIME_TIMESTAMP'),'pid':row.get('_PID'),
                  'message':sanitize(message),'original_message_sha256':hashlib.sha256(message.encode()).hexdigest()})
stage='native_script_runner_source'
install=(ROOT/'06_services/hermes/hermes-agent').resolve()
assert install.parent==ROOT/'06_services/hermes'
sources=[]
for path in (install/'cron/scheduler_script.py',install/'cron/scheduler.py',
             install/'tools/process_registry.py',install/'hermes_cli/_parser.py'):
 b=raw(path,262144)
 sources.append({'path':str(path),'sha256':hashlib.sha256(b).hexdigest(),'size':len(b),'content':b.decode()})
stage='fixed_criteria'
path=ROOT/'04_reports/v9_r2_compatibility_repair_criteria_20260825.json';b=raw(path,32768)
assert hashlib.sha256(b).hexdigest()=='4a52042c9e874e595f5b5ee678aa5c1867c9723d3a44b435452f744c84f62956'
criteria=json.loads(b)
assert set(criteria)=={'schema_version','criteria_id','frozen_at','active_root_sha256','delivery_scope','required_proofs','forbidden_outcomes','review_limit'}
stage='job_scope_journal'
q=subprocess.run(['/usr/bin/journalctl','--since','2026-09-09 09:50:00 UTC','--until','2026-09-09 10:52:00 UTC',
 '--grep','hermes-worker-cron-d786d873fc34','-o','json','--no-pager','-n','60'],capture_output=True,text=True,timeout=8)
assert len(q.stdout)<524288
scope_messages=[]
for line in q.stdout.splitlines():
 row=json.loads(line);message=str(row.get('MESSAGE',''))
 scope_messages.append({'time_us':row.get('__REALTIME_TIMESTAMP'),'pid':row.get('_PID'),
                        'message':sanitize(message),'original_message_sha256':hashlib.sha256(message.encode()).hexdigest()})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'host_identity_verified':True,'hub_writes':0,'journal':{'returncode':r.returncode,'messages':messages},
 'scope_journal':{'returncode':q.returncode,'messages':scope_messages},
 'criteria':{'path':str(path),'sha256':hashlib.sha256(b).hexdigest(),'contract':criteria},'sources':sources}))
'''


def main():
    compile(REMOTE, '<read-only-context>', 'exec')
    run = subprocess.run(SSH, input=REMOTE, capture_output=True, text=True, timeout=35)
    if run.returncode or len(run.stdout) > 524288:
        if run.stdout.startswith('{') and len(run.stdout) < 2048:
            print(run.stdout)
        raise RuntimeError('CONTEXT_CAPTURE_FAILED')
    data = json.loads(run.stdout)
    for row in data['sources']:
        content = row.pop('content')
        target = HERE / Path(row['path']).name
        target.write_text(content)
        row['local_file'] = target.name
        row['captured_sha256'] = hashlib.sha256(target.read_bytes()).hexdigest()
    (HERE / 'context_snapshot.json').write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps(data, indent=2))


if __name__ == '__main__':
    main()
