"""Repair probe path resolution, preserve the first failure; one explicit read."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
source = (B/'remote_readonly_probe.py').read_text()
source = source.replace("SDK = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')",
                        "SDK = Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()")
source = source.replace('    assert path.resolve()', "    global LAST_READ\n    LAST_READ = str(path)\n    assert path.resolve()")
source = source.replace("if __name__ == '__main__': main()", """if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print(json.dumps({'status':'READONLY_PROBE_FAILED','exception_type':type(exc).__name__,
            'last_fixed_read_path':globals().get('LAST_READ'),'Provider_calls':0,'remote_writes':0}))
        raise SystemExit(2)
""")
target = B/'REMOTE_READONLY_R2.json'
assert not target.exists()
proc = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
    input=source.encode(),capture_output=True,timeout=40)
assert len(proc.stdout)<=1048576 and len(proc.stderr)<=16384
value=json.loads(proc.stdout) if proc.stdout else {'status':'SSH_UNKNOWN','returncode':proc.returncode}
value['probe_source_sha256']=hashlib.sha256(source.encode()).hexdigest()
raw=(json.dumps(value,indent=2)+'\n').encode()
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stream:stream.write(raw)
print(json.dumps({'path':str(target),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
    'status':value.get('status','READONLY_OBSERVED'),'returncode':proc.returncode,
    'last_fixed_read_path':value.get('last_fixed_read_path'),'exception_type':value.get('exception_type')}))
raise SystemExit(proc.returncode)
