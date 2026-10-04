"""Read the existing delegation recovery binding; do not trigger any agent."""
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys

REMOTE = r'''
import hashlib,json
from pathlib import Path
from datetime import datetime,timezone
r=Path('/opt/quant-fabric')
p=r/'10_scripts/delegation_continuity_check.py'
b=p.read_bytes()
state_path=r/'04_reports/delegation_continuity_state.json'
state_bytes=state_path.read_bytes()
state=json.loads(state_bytes)
jobs_path=r/'09_configs/hermes/cron/jobs.json'
jobs_bytes=jobs_path.read_bytes()
jobs=json.loads(jobs_bytes)
rows=jobs if isinstance(jobs,list) else jobs.get('jobs',[])
keys=['id','name','enabled','no_agent','script','schedule','prompt','model','provider','last_run_at','last_status','next_run_at']
out={'schema':'quant-fabric/delegation-recovery-binding/1','observed_at_utc':datetime.now(timezone.utc).isoformat(),'read_only':True,
'source':{'path':str(p),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),'body':b.decode()},
'job':[{k:x.get(k) for k in keys} for x in rows if x.get('id')=='157960a3d7e7'],
'jobs_identity':{'bytes':len(jobs_bytes),'sha256':hashlib.sha256(jobs_bytes).hexdigest()},
'state':{'path':str(state_path),'bytes':len(state_bytes),'sha256':hashlib.sha256(state_bytes).hexdigest(),'as_of':state['as_of'],'pending_unhandled':state['pending_unhandled'],'pending_old':state['pending_old'],'handled_count':sum(bool(x['handled']) for x in state['delegations'])},
'scope':'Existing original Hermes delegation terminal recovery only; not a new GitHub engineering request claimant. No re-dispatch or resource grant performed.'}
print(json.dumps(out,ensure_ascii=False))
'''

def main():
    target=Path(sys.argv[1])
    if target.exists():
        raise ValueError('immutable_output_exists')
    cmd='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)
    result=subprocess.run(['ssh','-o','ConnectTimeout=12','cloud-hub-01',cmd],capture_output=True,timeout=35)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[-1000:])
    data=json.loads(result.stdout)
    raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode()
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(raw)
    print(json.dumps({'path':str(target),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'pending':data['state']['pending_old']}))

if __name__=='__main__':
    main()
