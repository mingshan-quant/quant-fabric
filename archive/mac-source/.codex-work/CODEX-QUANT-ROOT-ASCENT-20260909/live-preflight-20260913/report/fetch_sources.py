"""Read explicit non-secret report sources through the existing guarded transport."""
import hashlib
import json
from pathlib import Path
import sys

N = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(N))
from context import run

PATHS = sys.argv[1:] or [
    '10_scripts/daily_report.sh',
    '10_scripts/daily_report_v6.py',
    '10_scripts/operating_report.py',
    '10_scripts/reporting_dimensions.py',
    '10_scripts/evolution_sentinel.py',
    '09_configs/hermes/scripts/daily_report_deliver_existing.sh',
    '09_configs/hermes/scripts/evolution_sentinel.sh',
]
assert all(p.startswith(('10_scripts/', '09_configs/hermes/scripts/'))
           and '..' not in Path(p).parts and Path(p).suffix in ('.py', '.sh') for p in PATHS)
data = run('PATHS=' + repr(PATHS) + r'''
from pathlib import Path
import datetime, hashlib, json
R = Path('/opt/quant-fabric')
out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'host_guard': 'PASS', 'files': {}}
for name in PATHS:
    p = R/name
    if not p.is_file():
        out['files'][name] = {'exists': False}
        continue
    assert p.stat().st_size < 500000, name
    raw = p.read_bytes()
    out['files'][name] = {'exists': True, 'sha256': hashlib.sha256(raw).hexdigest(), 'text': raw.decode()}
print(json.dumps(out))
''', 35)
for name, row in data['files'].items():
    if not row['exists']:
        continue
    destination = N/'report/preimage'/name
    raw = row.pop('text').encode()
    assert hashlib.sha256(raw).hexdigest() == row['sha256']
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        assert destination.read_bytes() == raw, 'Fresh source drift: ' + name
    else:
        with destination.open('xb') as handle:
            handle.write(raw)
receipt = N/'report'/('source-receipt-' + data['at'].replace(':', '').replace('+', '_') + '.json')
with receipt.open('x') as handle:
    json.dump(data, handle, indent=2)
print(json.dumps(data, indent=2))
