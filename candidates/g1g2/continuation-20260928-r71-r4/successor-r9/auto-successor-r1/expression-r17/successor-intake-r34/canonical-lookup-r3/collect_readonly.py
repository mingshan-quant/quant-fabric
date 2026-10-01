"""Run the bounded remote probe; write receipts ONLY beside this script."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
source = (HERE / 'probe_remote.py').read_bytes()
result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'LogLevel=ERROR',
    '-o', 'ConnectTimeout=10', 'cloud-hub-01', 'python3', '-'],
    input=source, capture_output=True, timeout=35)
(HERE / 'probe.stdout').write_bytes(result.stdout)
(HERE / 'probe.stderr').write_bytes(result.stderr)
receipt = {'exit_code': result.returncode, 'probe_sha256': hashlib.sha256(source).hexdigest(),
    'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
    'stderr_sha256': hashlib.sha256(result.stderr).hexdigest(), 'authority': 'capture_only_not_acceptance'}
(HERE / 'probe_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
(HERE / ('probe_receipt-' + stamp + '.json')).write_text(json.dumps(receipt, indent=2) + '\n')
(HERE / ('probe_stderr-' + stamp + '.raw')).write_bytes(result.stderr)
print(json.dumps(receipt, indent=2))
if result.returncode:
    raise SystemExit(result.stderr.decode())
proof = json.loads(result.stdout)
(HERE / 'measured_plans.json').write_text(json.dumps(proof, indent=2, sort_keys=True) + '\n')
