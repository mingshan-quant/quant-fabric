#!/usr/bin/env python3
"""Run the owned engine in Hub memory, with outer SSH/process-group deadlines."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess

HERE = Path(__file__).resolve().parent
engine = (HERE / 'cache_maintenance.py').read_text()
source_sha = hashlib.sha256(engine.encode()).hexdigest()
payload = '''import json,sys,time,hashlib
from pathlib import Path
ns={'__name__':'readonly_storage_probe','__file__':'<in-memory-storage-engine>'}
exec(compile(SOURCE,'<in-memory-storage-engine>','exec'),ns)
started=time.time()
with ns['bounded_run']():
    ident=ns['identity']()
    result=ns['plan']()
result.update(identity=ident,engine_sha256=SOURCE_SHA,elapsed_seconds=time.time()-started,
              runtime=sys.version.split()[0],authorization='READONLY_NO_NATIVE_LOCK_NO_MUTATION',
              shared_proof_sha256=hashlib.sha256(Path('/opt/quant-fabric/10_scripts/pre_mutation_consumer_proof.py').read_bytes()).hexdigest())
print(json.dumps(result,sort_keys=True))
'''.replace('SOURCE_SHA', repr(source_sha)).replace('SOURCE,', repr(engine) + ',')
argv = ['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=15', 'root@47.239.19.85',
        '/usr/bin/timeout -k 5s 250s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        universal_newlines=True, start_new_session=True)
try:
    out, err = proc.communicate(payload, timeout=275)
    if proc.returncode:
        raise RuntimeError('readonly_probe_failed_rc_' + str(proc.returncode) + '_stderr_sha256_' + hashlib.sha256(err.encode()).hexdigest())
    value = json.loads(out)
    (HERE / 'hub-final-readonly-plan.json').write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'files': len(value['items']), 'allocated_bytes': value['allocated_bytes'],
                      'elapsed_seconds': value['elapsed_seconds'], 'engine_sha256': source_sha,
                      'skipped': value['skipped']}, indent=2))
finally:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait(timeout=5)
