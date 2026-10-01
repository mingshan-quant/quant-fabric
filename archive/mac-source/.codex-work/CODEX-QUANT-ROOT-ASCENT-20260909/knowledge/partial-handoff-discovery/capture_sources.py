#!/usr/bin/env python3
"""Bounded read-only capture of six discovered source/config files, never secrets."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
PATHS = ['/opt/quant-fabric/10_scripts/' + name for name in (
    'canonical_delivery_registry.py', 'hub_canonical_accept.py',
    'canonical_delivery_notification_dispatch.py', 'update_delivery_observer_job.py',
    'hermes_gateway_cloud_hub_run.sh')]
PATHS.append('/etc/cron.d/quant-fabric-canonical-delivery-registry')
SSH = ['/usr/bin/ssh', '-F', '/dev/null', '-i', '/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8', '-o', 'LogLevel=ERROR',
       'root@47.239.19.85', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
REMOTE = r'''
import hashlib,json,re,os,signal,socket,urllib.request,datetime,stat,sys
from pathlib import Path
signal.alarm(20)
stage='identity'
def safe_error(kind,value,tb):
 print(json.dumps({'error_type':kind.__name__,'stage':stage}))
sys.excepthook=safe_error
op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
a={'hostname':socket.gethostname(),'uid':os.getuid()}
for key in ('instance-id','region-id','eipv4'):
 with op.open('http://100.100.100.200/latest/meta-data/'+key,timeout=2) as r:
  a[key]=r.read(256).decode().strip()
assert a=={'hostname':'cloud-hub-01','uid':0,'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
files=[]
pattern=re.compile(r"(?i)(?:api_key|access_token|refresh_token|client_secret|password|authorization)\s*['\"]?\s*[:=]\s*['\"][^'\"]+['\"]|-----BEGIN .*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}|\bya29\.[A-Za-z0-9_-]+")
for name in paths:
 stage=name
 original=Path(name)
 allowed_link={'/opt/quant-fabric/10_scripts/canonical_delivery_notification_dispatch.py':
               '/opt/quant-fabric/09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py'}
 p=Path(allowed_link.get(name,name));assert original.resolve()==p and p.resolve()==p
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  s=os.fstat(f.fileno());assert stat.S_ISREG(s.st_mode) and s.st_size<131072
  raw=f.read(131072)
 lines=raw.decode().splitlines(True);redacted=[]
 for i,line in enumerate(lines):
  if pattern.search(line):lines[i]='# REDACTED_SECRET_LIKE_LITERAL\n';redacted.append(i+1)
 files.append({'path':name,'resolved_path':str(p),'source_sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw),
               'redacted_lines':redacted,'content':''.join(lines)})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'host_identity_verified':True,'hub_writes':0,'files':files}))
'''


def main():
    source = 'paths=' + repr(PATHS) + '\n' + REMOTE
    compile(source, '<read-only-probe>', 'exec')
    run = subprocess.run(SSH, input=source,
                         capture_output=True, text=True, timeout=30)
    if run.returncode or len(run.stdout) > 1048576:
        if run.stdout.startswith('{') and len(run.stdout) < 2048:
            print(run.stdout)
        raise RuntimeError('READ_ONLY_CAPTURE_FAILED')
    result = json.loads(run.stdout)
    (HERE / 'source').mkdir(exist_ok=True)
    for row in result['files']:
        content = row.pop('content')
        dest = HERE / 'source' / Path(row['path']).name
        dest.write_text(content)
        row['captured_sha256'] = hashlib.sha256(dest.read_bytes()).hexdigest()
        row['local_path'] = str(dest)
    (HERE / 'source_capture.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
