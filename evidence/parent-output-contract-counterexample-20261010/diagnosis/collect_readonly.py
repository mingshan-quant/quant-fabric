"""Main-authorized fixed SSH read; bounded output, create-only local receipt."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent


def main():
    target = B / 'REMOTE_READONLY.json'
    assert not target.exists()
    source = (B / 'remote_readonly_probe.py').read_bytes()
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-p', '443',
        'cloud-hub-01', '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
        input=source, capture_output=True, timeout=40)
    assert len(result.stdout) <= 1048576 and len(result.stderr) <= 16384
    if result.returncode:
        value = {'status': 'READONLY_PROBE_FAILED', 'returncode': result.returncode,
                 'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
                 'stderr_sha256': hashlib.sha256(result.stderr).hexdigest()}
        target = B / 'REMOTE_READONLY_FAILURE.json'
    else: value = json.loads(result.stdout)
    raw = (json.dumps(value, ensure_ascii=True, indent=2) + '\n').encode()
    with os.fdopen(os.open(target, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), 'wb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    print(json.dumps({'path': str(target), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'returncode': result.returncode}))
    raise SystemExit(result.returncode)


if __name__ == '__main__': main()
