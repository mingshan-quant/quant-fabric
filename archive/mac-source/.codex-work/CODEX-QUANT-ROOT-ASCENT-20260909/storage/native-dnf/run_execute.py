#!/usr/bin/env python3
"""Send reviewed one-shot code and frozen native inventory, never a live code install."""
import json
from pathlib import Path
import subprocess
HERE = Path(__file__).resolve().parent
expected = json.loads((HERE / 'native-manifest.json').read_text())
program = (HERE / 'execute_native.py').read_text() + '\nmain(json.loads(' + repr(json.dumps(expected)) + '))\n'
result = subprocess.run(['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
                         '-o', 'ConnectTimeout=15', 'root@47.239.19.85',
                         '/usr/bin/timeout -k 5s 90s python3 -B -'], input=program, text=True,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=110)
if result.returncode:
    raise RuntimeError('remote cleanup rc=%s: %s' % (result.returncode, result.stderr[-2000:]))
receipt = json.loads(result.stdout)
(HERE / 'execution-receipt.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
print(json.dumps(receipt, indent=2, sort_keys=True))
