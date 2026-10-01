#!/usr/bin/env python3
"""Read-only detailed storage follow-up and two bounded growth samples."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT=Path('/opt/quant-fabric')
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
def run(a):
    p=subprocess.run(a,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,timeout=35)
    return {'argv':a,'rc':p.returncode,'stdout':p.stdout}
out['dashboard']=run(['systemctl','show','hermes-dashboard-cloud-hub.service','-p','LoadState','-p','ActiveState','-p','UnitFileState','-p','MainPID','-p','Requires','-p','Wants','-p','RequiredBy','-p','WantedBy'])
out['tmp_du']=run(['du','-x','-k','--max-depth=1','/tmp'])
out['tmp_top_metadata']=[]
for p in Path('/tmp').iterdir():
    try:
        s=p.lstat()
        out['tmp_top_metadata'].append({'path':str(p),'size':s.st_size,'allocated':s.st_blocks*512,'mtime_ns':s.st_mtime_ns,'directory':p.is_dir(),'symlink':p.is_symlink()})
    except OSError: pass
out['tmp_top_metadata']=sorted(out['tmp_top_metadata'],key=lambda x:x['allocated'],reverse=True)[:30]
jobs=json.loads((ROOT/'09_configs/hermes/cron/jobs.json').read_text()).get('jobs',[])
out['retention_job']=[{k:v for k,v in j.items() if k in ('id','name','enabled','script','script_args','args','schedule','last_run_at','last_status','next_run_at','no_agent')} for j in jobs if 'retention' in str(j.get('name',''))]
out['retention_error_evidence']=[]
base=ROOT/'09_configs/hermes/cron/output'
for p in list(base.rglob('*e9f0a3c158d2*'))[:15]:
    if p.is_file() and p.stat().st_size<1024*1024:
        text=p.read_text(errors='replace')
        found=[l[:300] for l in text.splitlines() if re.search(r'required: --mode|unrecognized arguments|argparse|maintenance_retention|usage:',l) and not re.search('token|secret|password',l,re.I)]
        out['retention_error_evidence'].append({'path':str(p),'lines':found})
out['policy_context']=[]
for rel,lo,hi in [('10_scripts/self_operating_daemon.py',825,865),('10_scripts/disk_monitor.sh',1,70),('10_scripts/research_supply_starvation_detector.py',65,86)]:
    p=ROOT/rel
    text=p.read_text(errors='replace')
    out['policy_context'].append({'path':str(p),'sha256':hashlib.sha256(text.encode()).hexdigest(),'lines':[{'line':i,'text':l} for i,l in enumerate(text.splitlines(),1) if lo<=i<=hi and not re.search('token|secret|password|api.?key',l,re.I)]})
out['config_env_metadata']=[]
for base in (ROOT/'09_configs',ROOT/'06_services/cloud-hub-api'):
    for p in base.glob('**/.env'):
        if len(p.relative_to(base).parts)>4: continue
        try:
            s=p.stat(); t=p.read_text()
            out['config_env_metadata'].append({'path':str(p),'mode':oct(s.st_mode&0o777),'keys':sorted(set(re.findall(r'^([A-Za-z_][A-Za-z0-9_]*)=',t,re.M)))})
        except OSError: pass
out['containers']=run(['podman','ps','--all','--format','{{.Names}}\t{{.Status}}\t{{.Ports}}'])
out['logrotate_files']=[str(p) for p in Path('/etc/logrotate.d').iterdir() if p.is_file()]
out['logrotate_policy']=[]
for p in (Path('/etc/logrotate.conf'),Path('/etc/logrotate.d/syslog')):
    if p.exists():
        out['logrotate_policy'].append({'path':str(p),'lines':[l for l in p.read_text().splitlines() if not l.strip().startswith('#')]})
sample_paths=[ROOT/'09_configs/hermes/state.db',ROOT/'09_configs/hermes/state.db-wal',ROOT/'05_logs/cron/canonical_delivery_registry.log',ROOT/'05_logs/cron/research_observer.log',ROOT/'14_ledgers/v8_canonical_core.sqlite3',ROOT/'14_ledgers/results.jsonl',ROOT/'14_ledgers/tasks.jsonl']
def sample():
    s=os.statvfs(ROOT)
    r={'at':time.time(),'available':s.f_bavail*s.f_frsize,'used':(s.f_blocks-s.f_bfree)*s.f_frsize,'free_inodes':s.f_favail,'files':[]}
    for p in sample_paths:
        try:
            t=p.stat();r['files'].append({'path':str(p),'size':t.st_size,'allocated':t.st_blocks*512,'mtime_ns':t.st_mtime_ns,'inode':t.st_ino})
        except OSError:r['files'].append({'path':str(p),'missing':True})
    return r
out['samples']=[sample()]
time.sleep(65)
out['samples'].append(sample())
print(json.dumps(out,indent=2,sort_keys=True))
