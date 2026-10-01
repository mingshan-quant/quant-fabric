"""Run unchanged host Registry consumer and preserve bounded call provenance."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
destination=HERE/('host-registry-refresh-'+str(time.time_ns())+'.json')
script=ROOT/'10_scripts/canonical_delivery_registry.py'
pin=hashlib.sha256(script.read_bytes()).hexdigest()
if pin!='e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff':
    raise ValueError('original_registry_consumer_changed')
started=time.monotonic()
result=subprocess.run([str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',str(script),'--refresh'],
    capture_output=True,timeout=90)
record=dict(at_utc=datetime.now(timezone.utc).isoformat(),exit_code=result.returncode,
    elapsed_seconds=time.monotonic()-started,consumer_sha256=pin,
    stdout_bytes=len(result.stdout),stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),
    stderr_bytes=len(result.stderr),stderr_sha256=hashlib.sha256(result.stderr).hexdigest(),
    host_original_consumer=True,not_independent_signature=True)
with destination.open('xb') as stream:
    stream.write((json.dumps(record,sort_keys=True,indent=2)+'\n').encode())
print(json.dumps(dict(receipt=str(destination),**record)))
result.check_returncode()
