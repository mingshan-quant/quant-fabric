#!/usr/bin/env python3
"""Read only the exact notification job and latest execution rows."""
import json
import subprocess
from capture import HERE, PREFIX, SSH

REMOTE=PREFIX+r'''
stage='latest_job'
g=gateway();jobs=doc(HOME/'cron/jobs.json');jobs=jobs if isinstance(jobs,list) else jobs['jobs']
j=next(j for j in jobs if j.get('id')==JOB)
job={k:j.get(k) for k in ('id','name','last_run_at','last_status','failure_streak','next_run_at')}
job['last_error']=sanitize(str(j.get('last_error') or ''))
import sqlite3
p=HOME/'cron/executions.db';assert not Path(str(p)+'-wal').exists()
db=sqlite3.connect('file:'+str(p)+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
rows=[]
for row in db.execute('SELECT id,job_id,pid,process_started_at,status,claimed_at,started_at,finished_at,error FROM executions WHERE job_id=? ORDER BY claimed_at DESC LIMIT 3',(JOB,)):
 row=dict(row);row['error']=sanitize(str(row.get('error') or ''));rows.append(row)
db.close()
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'gateway_pid':g['pid'],'gateway_start_ticks':g['process_start_ticks'],
 'job':job,'executions':rows,'hub_writes':0}))
'''

if __name__=='__main__':
    run=subprocess.run(SSH,input=REMOTE,capture_output=True,text=True,timeout=55)
    if run.returncode or len(run.stdout)>65536:raise RuntimeError('LATEST_READ_FAILED')
    data=json.loads(run.stdout)
    if 'error_type' in data:raise RuntimeError(str(data))
    (HERE/'latest_job.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(data,indent=2))
