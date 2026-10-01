#!/usr/bin/env python3
"""Bounded passive read of gateway-descendant native worker argv and safe env keys."""
import json
import subprocess
from capture import HERE, PREFIX, SSH

REMOTE = PREFIX + r'''
import time
signal.alarm(55)
stage='gateway_snapshot';g=gateway()
stage='natural_window_metadata'
jobs=doc(HOME/'cron/jobs.json');jobs=jobs if isinstance(jobs,list) else jobs['jobs']
job=next(row for row in jobs if row.get('id')==JOB)
next_at=datetime.datetime.fromisoformat(job['next_run_at']).timestamp()
delay=0
stage='passive_native_child_watch'
seen=set();captured=[];deadline=time.monotonic()+45;polls=0
def children(pid):
 try:
  tasks=list((Path('/proc')/str(pid)/'task').iterdir());assert len(tasks)<=512
  result=set()
  for task in tasks:
   try:result.update(int(v) for v in raw(task/'children',16384).split())
   except (FileNotFoundError,ProcessLookupError):continue
  return list(result)
 except (FileNotFoundError,ProcessLookupError):return []
while time.monotonic()<deadline and len(captured)<3:
 polls+=1
 first=children(g['pid']);candidates=set(first)
 for pid in first:candidates.update(children(pid))
 for pid in candidates-seen:
  p=Path('/proc')/str(pid)
  try:
   argv=[x.decode() for x in raw(p/'cmdline',16384).split(b'\0') if x]
   if 'cron.scheduler' not in argv or '--external-worker-file' not in argv:continue
   # Launcher argv is positional, not job/prompt content.
   allowed_prefixes=('/opt/quant-fabric/','/usr/bin/systemd-run','/bin/systemd-run','MemoryMax=',
                     'MemoryAccounting=','hermes-worker-cron-')
   allowed_literals={'-m','--external-worker-file','--ack-file','cron.scheduler','--user',
                     '--scope','--quiet','--unit','--collect','--property','--'}
   assert all(v in allowed_literals or v.startswith(allowed_prefixes) for v in argv)
   env={}
   for item in raw(p/'environ',262144).split(b'\0'):
    key,sep,value=item.partition(b'=')
    if sep and key.decode(errors='replace') in ALLOW:env[key.decode()]=value.decode()
   captured.append({'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'pid':pid,'argv':argv,'cwd':os.readlink(p/'cwd'),'exe':os.readlink(p/'exe'),
     'env_whitelist':env,'cgroup':raw(p/'cgroup',16384).decode().splitlines()})
   seen.add(pid)
  except (FileNotFoundError,ProcessLookupError,PermissionError):continue
 time.sleep(0.002)
assert gateway()['process_start_ticks']==g['process_start_ticks']
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'gateway_pid':g['pid'],'gateway_start_ticks':g['process_start_ticks'],
 'hub_writes':0,'polls':polls,'watch_max_seconds':45,'natural_next_run_at':job['next_run_at'],
 'passive_wait_seconds':delay,'all_gateway_threads_covered':True,'captured_children':captured,
 'no_child_captured_is_not_absence_proof':True}))
'''

if __name__ == '__main__':
    compile(REMOTE,'<passive-child-watch>','exec')
    run=subprocess.run(SSH,input=REMOTE,capture_output=True,text=True,timeout=65)
    if run.returncode or len(run.stdout)>131072:
        raise RuntimeError('PASSIVE_WATCH_FAILED; raw stderr withheld')
    data=json.loads(run.stdout)
    if 'error_type' in data:raise RuntimeError(str(data))
    stamp=data['checked_at'].split('.')[0].replace(':','').replace('-','')
    (HERE/('native_child_observation_'+stamp+'.json')).write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(data,indent=2))
