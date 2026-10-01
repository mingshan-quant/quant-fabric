#!/usr/bin/env python3
"""Send only the owned bounded custody script and public code-file manifest."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess

HERE = Path(__file__).resolve().parent
audit_path = HERE / 'custody-audit.json'
audit = json.loads(audit_path.read_text())
assert audit['trees_unchanged']
for snap in ('consumer_before', 'consumer_after'):
    assert not any(audit[snap].get(k) for k in ('process_hits', 'active_control_refs', 'aliases', 'unknowns'))
assert all(x['custody'] == 'PRESERVE_UNIQUE_FILE' for x in audit['exceptions'])
request = {'identity': audit['identity'], 'audit_sha256': hashlib.sha256(audit_path.read_bytes()).hexdigest(),
           'unique_rows': [r for r in audit['rows'] if r['custody'] == 'PRESERVE_UNIQUE_FILE']}
source = (HERE / 'preserve_unique.py').read_text()
payload = source + '\npreserve(' + repr(request) + ')\n'
argv = ['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
        'root@47.239.19.85', '/usr/bin/timeout -k 5s 40s python3 -B -']
proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        universal_newlines=True, start_new_session=True)
try:
    out, err = proc.communicate(payload, timeout=60)
    if proc.returncode:
        raise RuntimeError('custody_failed_rc_' + str(proc.returncode) + '_stderr_sha_' + hashlib.sha256(err.encode()).hexdigest())
    result = json.loads(out)
    (HERE / 'unique-custody-receipt.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'restored_files'}, indent=2))
finally:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait(timeout=5)
