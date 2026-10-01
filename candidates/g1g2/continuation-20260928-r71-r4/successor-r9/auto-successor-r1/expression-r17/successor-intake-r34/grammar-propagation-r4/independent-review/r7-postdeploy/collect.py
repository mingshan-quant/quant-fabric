"""SSH stdin collection with outputs saved only in this local review directory."""
from datetime import datetime, timezone
import base64
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
args = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '-o', 'StrictHostKeyChecking=yes',
        'cloud-hub-01', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
result = subprocess.run(args, input=(HERE / 'remote_readonly.py').read_bytes(), capture_output=True, timeout=90)
(HERE / 'ssh.stdout.raw.json').write_bytes(result.stdout)
(HERE / 'ssh.stderr.raw.txt').write_bytes(result.stderr)
(HERE / 'transport.json').write_text(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),
    command=args, returncode=result.returncode, remote_script_persisted=False,
    first_attempt='SSH authenticated but initial python -c quoting failed before probe execution'), indent=2) + '\n')
report = json.loads(result.stdout)
snapshot = HERE / 'snapshot'
snapshot.mkdir(exist_ok=True)
for name, row in report.get('files', {}).items():
    if 'base64' not in row:
        continue
    target = snapshot / name.lstrip('/')
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(row['base64'])
    assert len(raw) <= 2097152 and hashlib.sha256(raw).hexdigest() == row['sha256']
    target.write_bytes(raw)
summary = dict(returncode=result.returncode, partial=report.get('partial', False),
    hostname=report.get('hostname'), started=report.get('started'), finished=report.get('finished'),
    file_count=len(report.get('files', {})), failed_checks=[c for c in report.get('checks', []) if not c['passed']],
    health=report.get('health'), observation=report.get('observation'),
    native_count=len(report.get('native_inventory', [])), qualification_control=report.get('qualification_control'))
(HERE / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
print(json.dumps(summary, indent=2))
raise SystemExit(result.returncode)
