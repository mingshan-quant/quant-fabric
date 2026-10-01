"""Run the pinned read-only probe and retain its raw result in this audit only."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else 'probe'
    assert name in ('probe', 'runtime_probe', 'final_probe')
    probe = (BASE/(name+'.py')).read_bytes()
    argv = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-i',
            str(Path.home()/'.ssh/aliyun_cloud_hub_01'), 'root@47.239.19.85',
            '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
    started = datetime.now(timezone.utc).isoformat()
    run = subprocess.run(argv, input=probe, capture_output=True, timeout=60)
    stem = {'probe': 'readback', 'runtime_probe': 'runtime_readback', 'final_probe': 'final_readback'}[name]
    if (BASE/(stem+'.json')).exists():
        stem += '-'+datetime.now(timezone.utc).strftime('%H%M%S')
    (BASE/(stem+'.json')).write_bytes(run.stdout)
    (BASE/(stem+'.stderr.txt')).write_bytes(run.stderr)
    (BASE/(stem+'.input.py')).write_bytes(probe)
    receipt = {'registry_role': 'HISTORICAL_ATTACHMENT', 'argv': argv,
               'started_at': started, 'finished_at': datetime.now(timezone.utc).isoformat(),
               'probe_sha256': hashlib.sha256(probe).hexdigest(),
               'returncode': run.returncode,
               'stdout_sha256': hashlib.sha256(run.stdout).hexdigest(),
               'stderr_sha256': hashlib.sha256(run.stderr).hexdigest(),
               'hub_mutation': False}
    (BASE/(stem+'_receipt.json')).write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps(receipt, indent=2))
    if run.returncode:
        print(run.stderr.decode(errors='replace')[-1800:])
    run.check_returncode()


if __name__ == '__main__':
    main()
