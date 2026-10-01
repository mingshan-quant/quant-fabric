#!/usr/bin/env python3
"""Bounded read-only lifetime, source-preimage and lease metadata."""
import json
import subprocess
from capture import HERE, PREFIX, SSH

REMOTE = PREFIX + r'''
stage='lifetime';g=gateway();units={}
for unit in ('user@0.service','user-0.slice','hermes-gateway-cloud-hub.service'):
 r=run(['/usr/bin/systemctl','show',unit,'-p','ActiveState','-p','SubState',
        '-p','ActiveEnterTimestamp','-p','ExecMainStartTimestamp','-p','NRestarts',
        '-p','MainPID','-p','KillMode','-p','FragmentPath','-p','DropInPaths'])
 units[unit]=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
r=run(['/usr/bin/loginctl','show-user','root','-p','Linger','-p','State','-p','RuntimePath'])
user=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
r=run(['/usr/bin/journalctl','-u','user@0.service','--since','2026-09-09 14:30:00 UTC',
       '--until','2026-09-09 17:00:00 UTC','-n','60','--no-pager','-o','json'])
journal=[]
for line in r.stdout.splitlines():
 row=json.loads(line)
 journal.append({'time':row.get('__REALTIME_TIMESTAMP'),'message':sanitize(str(row.get('MESSAGE','')))})
pins={}
for relative in ('cron/scheduler.py','tools/process_registry.py','tools/environments/local.py'):
 p=INSTALL/relative;pins[relative]={'path':str(p),'sha256':sha(raw(p,524288))}
stage='leases'
import sqlite3
p=HOME/'cron/executions.db';assert not Path(str(p)+'-wal').exists()
db=sqlite3.connect('file:'+str(p)+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
counts=[dict(r) for r in db.execute('SELECT status,count(*) AS count FROM executions GROUP BY status')]
leases=[dict(r) for r in db.execute("SELECT id,job_id,pid,process_started_at,status,claimed_at,started_at FROM executions WHERE status IN ('claimed','running') ORDER BY claimed_at DESC LIMIT 30")]
db.close()
assert gateway()['process_start_ticks']==g['process_start_ticks']
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'gateway':g,'units':units,'user':user,'user_manager_journal':journal,'source_pins':pins,
 'execution_status_counts':counts,'active_lease_rows_bounded':leases,
 'hub_writes':0,'scheduler_module_executed':False}))
'''

if __name__ == '__main__':
    compile(REMOTE, '<read-only-lifetime>', 'exec')
    r = subprocess.run(SSH, input=REMOTE, text=True, capture_output=True, timeout=55)
    if r.returncode:
        raise RuntimeError('LIFETIME_READ_FAILED; raw stderr withheld')
    data = json.loads(r.stdout)
    if 'error_type' in data:
        raise RuntimeError(str(data))
    (HERE/'lifetime.json').write_text(json.dumps(data, indent=2)+'\n')
    print(json.dumps(data, indent=2))
