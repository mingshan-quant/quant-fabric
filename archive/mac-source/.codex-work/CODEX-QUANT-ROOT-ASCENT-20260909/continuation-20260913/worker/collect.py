"""Bounded read-only Hub source custody and official versioned source fetch."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request

B = Path(__file__).resolve().parent
SSH = ['ssh', '-F', '/dev/null', '-i', '/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR',
       'root@47.239.19.85']
REMOTE = r'''
import datetime,hashlib,json,pathlib,socket,urllib.request
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
root=pathlib.Path('/opt/quant-fabric/11_packages/local-worker-client_windows_v1')
files={}
for name in ('deepseek_harness_canary.py','local_worker_client.py'):
 b=(root/name).read_bytes();files[name]={'text':b.decode('utf-8'),'sha256':hashlib.sha256(b).hexdigest()}
m=root.with_name(root.name+'_manifest.json').read_bytes()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'manifest_sha256':hashlib.sha256(m).hexdigest(),'manifest':json.loads(m)}))
'''

def main():
    result = subprocess.run(SSH + ['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],
                            input=REMOTE, text=True, capture_output=True, timeout=40, check=True)
    value = json.loads(result.stdout)
    (B/'baseline').mkdir(exist_ok=True)
    for name, item in value['files'].items():
        p = B/'baseline'/name
        raw = item.pop('text').encode('utf-8')
        if p.exists():
            assert p.read_bytes() == raw
        else:
            p.write_bytes(raw)
    (B/'baseline'/'receipt.json').write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps(value))

if __name__ == '__main__':
    main()
