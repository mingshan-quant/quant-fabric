#!/usr/bin/env python3
"""Read only the user-manager lifecycle around failed and recovered windows."""
import json
import subprocess
import sys
from capture import HERE, PREFIX, SSH

REMOTE=PREFIX+r'''
stage='bus_journal_window'
r=run(['/usr/bin/journalctl','-u','user@0.service','--since','2026-09-09 16:29:00 UTC',
       '--until','2026-09-09 16:54:00 UTC','--reverse','-n','80','--no-pager','-o','json',
       '--grep','User Manager|D-Bus User Message Bus Socket'])
rows=[]
for line in r.stdout.splitlines():
 row=json.loads(line)
 rows.append({'time':datetime.datetime.fromtimestamp(int(row['__REALTIME_TIMESTAMP'])/1e6,datetime.timezone.utc).isoformat(),
              'message':sanitize(str(row.get('MESSAGE','')))})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'journal_returncode':r.returncode,'max_rows':80,'rows':rows,'hub_writes':0,
 'observer_caveat':'SSH itself can activate and keep the non-lingering root user manager alive.'}))
'''

if __name__=='__main__':
    failure_window='--failure-window' in sys.argv
    if failure_window:
        REMOTE=REMOTE.replace('16:54:00 UTC','16:33:00 UTC')
    r=subprocess.run(SSH,input=REMOTE,text=True,capture_output=True,timeout=55)
    if r.returncode:raise RuntimeError('BUS_WINDOW_FAILED; raw stderr withheld')
    data=json.loads(r.stdout)
    if 'error_type' in data:raise RuntimeError(str(data))
    name='bus_failure_window.json' if failure_window else 'bus_window.json'
    (HERE/name).write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(data,indent=2))
