#!/usr/bin/env python3
"""Final read-only identity, scheduler-contract, consumer and capacity probes."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.request

root=Path('/opt/quant-fabric')
out={'at':time.time(),'utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
def run(a):
    p=subprocess.run(a,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,timeout=15)
    return {'argv':a,'rc':p.returncode,'stdout':p.stdout}
out['identity']={}
for k in ('instance-id','region-id','eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3) as r:out['identity'][k]=r.read(256).decode().strip()
out['services']=run(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service','hermes-gateway-cloud-hub.service','quant-fabric-self-operating-daemon.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts'])
out['listeners']=run(['ss','-H','-lntup'])
out['xray']=run(['systemctl','show','x-ui.service','-p','LoadState','-p','ActiveState'])
out['bounded_groups']=[run(['du','-x','-k','--max-depth=1',str(p)]) for p in (root/'06_services/hermes',Path('/root/.cache'),Path('/tmp'))]
out['producer_metadata']=[]
for proc in Path('/proc').glob('[0-9]*'):
    try:
        name=(proc/'comm').read_text().strip()
        if name in ('uv','pip','pip3','python','python3','python3.11','dnf','rpm','tar','gzip','git'):
            out['producer_metadata'].append({'pid':proc.name,'name':name,'exe':os.readlink(proc/'exe'),'cwd':os.readlink(proc/'cwd')})
    except OSError:pass
out['tmp_references']=[]
target=Path('/tmp/qf-sidecar-dq-root-20260830')
for proc in Path('/proc').glob('[0-9]*'):
    for suffix in ('cwd','exe'):
        try:
            p=os.readlink(proc/suffix)
            if p.startswith(str(target)):out['tmp_references'].append({'pid':proc.name,'kind':suffix,'path':p})
        except OSError:pass
    try:
        for fd in (proc/'fd').iterdir():
            try:
                p=os.readlink(fd)
                if p.startswith(str(target)):out['tmp_references'].append({'pid':proc.name,'kind':'fd','path':p})
            except OSError:pass
    except OSError:pass
out['tmp_control_reference_paths']=[]
for base in (root/'10_scripts',root/'09_configs/hermes/scripts',Path('/etc/systemd/system')):
    for p in base.iterdir():
        if not p.is_file() or p.stat().st_size>4*1024*1024:continue
        t=p.read_text(errors='ignore')
        if str(target) in t:out['tmp_control_reference_paths'].append(str(p))
out['retention_last_error_signatures']=[]
jobs=json.loads((root/'09_configs/hermes/cron/jobs.json').read_text()).get('jobs',[])
for j in jobs:
    if 'retention' in j.get('name',''):
        t=json.dumps(j)
        out['retention_last_error_signatures'].append({'name':j['name'],'keys':sorted(j),'contains_required_mode':bool(re.search('required.*--mode',t)),'last_status':j.get('last_status')})
out['scheduler_contract']=[]
runtime=(root/'06_services/hermes/hermes-agent').resolve()
for p in (runtime/'cron').glob('*.py'):
    t=p.read_text(errors='replace')
    if 'no_agent' not in t and 'script_path' not in t:continue
    out['scheduler_contract'].append({'path':str(p),'sha256':hashlib.sha256(t.encode()).hexdigest(),
        'lines':[{'line':i,'text':l[:240]} for i,l in enumerate(t.splitlines(),1) if re.search(r'cmd =|command =|script_args|script_path\)|str\(script_path\)|subprocess.run|no_agent',l) and not re.search('token|secret|password',l,re.I)]})
out['source_hashes']={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'09_configs/hermes/scripts/maintenance_retention_v2.py',root/'10_scripts/pre_mutation_consumer_proof.py')}
s=os.statvfs(root)
out['disk']={'at':time.time(),'available_bytes':s.f_bavail*s.f_frsize,'used_bytes':(s.f_blocks-s.f_bfree)*s.f_frsize,'total_bytes':s.f_blocks*s.f_frsize,'reserved_bytes':(s.f_bfree-s.f_bavail)*s.f_frsize,'free_inodes':s.f_favail,'inodes':s.f_files}
print(json.dumps(out,indent=2,sort_keys=True))
