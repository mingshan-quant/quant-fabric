"""Run the scoped probe over read-only SSH and retain only sanitized output."""
import datetime
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
command = ['ssh', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
           '-o', 'ConnectTimeout=10', 'root@47.239.19.85', 'python3 -B -']
completed = subprocess.run(command, input=(ROOT/'hub_readonly_probe.py').read_bytes(),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
if completed.returncode:
    raise SystemExit('read-only probe failed: '+completed.stderr.decode()[-1200:])
data = json.loads(completed.stdout)
stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
target = ROOT/('hub-snapshot-'+stamp+'.json')
target.write_bytes(completed.stdout)
print(str(target))
print(json.dumps({'observed_at': data['observed_at'], 'latest_commit': data['latest_commit'],
                  'canonical_records': len(data['canonical_rows'])}, indent=2))
