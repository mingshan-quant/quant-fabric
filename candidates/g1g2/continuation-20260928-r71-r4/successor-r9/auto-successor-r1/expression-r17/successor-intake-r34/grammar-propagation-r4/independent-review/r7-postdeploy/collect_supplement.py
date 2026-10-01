"""Second bounded observation. No business code is executed on either host."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
label = sys.argv[1] if len(sys.argv) == 2 else 'supplement'
assert label in ('supplement', 'final-observation', 'closure', 'terminal')
first = json.loads((HERE / 'ssh.stdout.raw.json').read_text())
baseline = {row['path']: row['expected'] for row in first['checks']
            if 'path' in row and 'expected' in row and row['passed']}
for path, row in first['files'].items():
    if path.endswith(('research_settlement_receiver.json', 'research_settlement_relay.py',
                      'research_programs_v1.json', '/deployment.json',
                      'research_development_supply_state.json', 'research_program_state.json')) and row.get('sha256'):
        baseline[path] = row['sha256']
prefix = (HERE / 'remote_readonly.py').read_text().split('\ndef main():', 1)[0]
script = {'closure': 'closure_remote.py', 'terminal': 'terminal_remote.py'}.get(label, 'supplement_remote.py')
source = prefix + '\nBASELINE = ' + repr(baseline) + '\n' + (HERE / script).read_text()
args = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '-o', 'StrictHostKeyChecking=yes',
        'cloud-hub-01', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
result = subprocess.run(args, input=source.encode(), capture_output=True, timeout=90)
report = json.loads(result.stdout)
snapshot = HERE / (label + '-snapshot')
for path, row in report.get('files', {}).items():
    encoded = row.pop('base64', None)
    if encoded is None:
        continue
    raw = base64.b64decode(encoded)
    assert len(raw) <= 2097152 and hashlib.sha256(raw).hexdigest() == row['sha256']
    target = snapshot / path.lstrip('/')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
payload = json.dumps(report, indent=2, sort_keys=True).encode() + b'\n'
assert len(payload) <= 2097152
(HERE / (label + '.json')).write_bytes(payload)
(HERE / (label + '.stderr.txt')).write_bytes(result.stderr)
print(json.dumps(dict(returncode=result.returncode, started=report.get('started'), finished=report.get('finished'),
    failed_checks=[c for c in report.get('checks', []) if not c['passed']],
    health=report.get('health'), observation=report.get('observation'), commands=report.get('commands'),
    partial=report.get('partial', False)), indent=2))
raise SystemExit(result.returncode)
