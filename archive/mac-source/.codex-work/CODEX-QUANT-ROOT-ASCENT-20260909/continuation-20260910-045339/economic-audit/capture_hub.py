"""Capture only this audit's bounded, read-only SSH stdout locally."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
name = sys.argv[1] if len(sys.argv)>1 else 'hub_readonly'
assert name in ('hub_readonly', 'hub_authority')
script = (HERE/(name+'.py')).read_bytes()
command = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-i',
           str(Path.home()/'.ssh/aliyun_cloud_hub_01'), 'root@47.239.19.85', 'python3 -B -']
completed = subprocess.run(command, input=script, capture_output=True, timeout=60)
receipt = {'observed_at': datetime.now(timezone.utc).isoformat(), 'command': command,
           'implementation_sha256': hashlib.sha256(script).hexdigest(),
           'exit_code': completed.returncode, 'stdout_sha256': hashlib.sha256(completed.stdout).hexdigest(),
           'stderr_sha256': hashlib.sha256(completed.stderr).hexdigest(), 'remote_writes': False}
if completed.returncode:
    print(json.dumps(receipt))
    print(completed.stderr.decode()[-1800:])
    raise SystemExit(completed.returncode)
document = json.loads(completed.stdout)
(HERE/(('hub_snapshot' if name=='hub_readonly' else name)+'.json')).write_bytes(completed.stdout)
(HERE/(name+'_receipt.json')).write_text(json.dumps(receipt, indent=2)+'\n')
print(json.dumps({'receipt': receipt, 'identity': document.get('identity'),
                  'programs': [p['document']['program_id'] for p in document.get('programs',[])]}))
