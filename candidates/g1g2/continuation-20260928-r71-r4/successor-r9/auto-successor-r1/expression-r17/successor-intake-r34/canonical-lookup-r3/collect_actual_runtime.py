"""Exact API -B invocation; local-only proof capture, no remote files."""
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
INTERPRETER = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
payload = { 'full_candidate': (HERE / 'research_development_supply_candidate.py').read_text(),
    'isolated_candidate': (HERE / 'canonical_request_candidate.py').read_text() }
probe = (HERE / 'actual_runtime_probe.py').read_bytes()
stdin = ('PAYLOAD = ' + repr(payload) + '\n').encode() + probe
command = ['ssh', '-o', 'BatchMode=yes', '-o', 'LogLevel=ERROR', '-o', 'ConnectTimeout=10',
    'cloud-hub-01', INTERPRETER, '-B', '-']
result = subprocess.run(command, input=stdin, capture_output=True, timeout=35)
(HERE / 'actual_runtime.stdout').write_bytes(result.stdout)
(HERE / 'actual_runtime.stderr').write_bytes(result.stderr)
receipt = {'authority': 'capture_only_not_acceptance', 'command': command,
    'exit_code': result.returncode, 'probe_sha256': hashlib.sha256(probe).hexdigest(),
    'stdin_sha256': hashlib.sha256(stdin).hexdigest(),
    'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
    'stderr_sha256': hashlib.sha256(result.stderr).hexdigest()}
(HERE / 'actual_runtime_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt, indent=2))
if result.returncode:
    raise SystemExit(result.stderr.decode())
proof = json.loads(result.stdout)
(HERE / 'actual_runtime_proof.json').write_text(json.dumps(proof, indent=2, sort_keys=True) + '\n')

