"""Fixed contract-only SSH read; no retry, no remote write."""
import hashlib,json,os,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent
target=B/'REMOTE_CONTRACT.json'
assert not target.exists()
proc=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
    input=(B/'remote_contract_probe.py').read_bytes(),capture_output=True,timeout=40)
assert len(proc.stdout)<=524288 and len(proc.stderr)<=8192
value=json.loads(proc.stdout) if proc.returncode==0 else {'status':'PROBE_FAILED',
    'returncode':proc.returncode,'stderr_sha256':hashlib.sha256(proc.stderr).hexdigest()}
raw=(json.dumps(value,indent=2)+'\n').encode()
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stream:stream.write(raw)
print(json.dumps({'path':str(target),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'returncode':proc.returncode}))
raise SystemExit(proc.returncode)
