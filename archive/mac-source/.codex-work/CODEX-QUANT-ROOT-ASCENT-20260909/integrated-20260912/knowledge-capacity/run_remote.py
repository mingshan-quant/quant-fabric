"""Bounded sidecar transport; outputs remain inside this work area."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SSH = ['ssh', '-F', '/dev/null', '-i', '/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR',
       'root@47.239.19.85']


def remote(code, output, python='/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python', timeout=120, show=True):
    result = subprocess.run(SSH + [python + ' -B -'], input=code, text=True, capture_output=True, timeout=timeout)
    path = HERE / output
    with path.open('x') as f:
        json.dump({'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}, f, indent=2)
    if show:
        print(result.stdout)
    if result.returncode:
        print(result.stderr, file=sys.stderr)
    return result


if __name__ == '__main__':
    code = (HERE / 'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
    code += '\nprint(json.dumps({"identity": identity(), "references": references(), "consumers": consumers(), "fs": fs()}))\n'
    p = remote(code, 'capacity-preflight.json', '/usr/bin/python3')
    raise SystemExit(p.returncode)
