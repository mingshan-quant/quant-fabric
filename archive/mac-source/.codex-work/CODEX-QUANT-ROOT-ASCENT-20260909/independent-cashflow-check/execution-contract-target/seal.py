"""Append-only receipt; verify every captured source is still unchanged."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

OWN = Path(__file__).resolve().parent
MISSION = OWN.parents[1]
pins = json.loads((OWN / 'READ_PINS.json').read_bytes())
for relative, expected in pins['sha256'].items():
    assert hashlib.sha256((MISSION / relative).read_bytes()).hexdigest() == expected, relative
    assert hashlib.sha256((OWN / 'snapshot' / relative).read_bytes()).hexdigest() == expected
results = json.loads((OWN / 'RESULTS-final.json').read_bytes())
assert results['passed'] == results['total'] == 36
names = ['READ_PINS.json', 'native_execution_contract.py', 'official_projection.py',
         'probe.py', 'pin.py', 'seal.py', 'REPORT.md', 'RESULTS.json',
         'RESULTS-official-projection.json', 'RESULTS-final.json']
receipt = dict(sealed_at=datetime.now(timezone.utc).isoformat(),
    scope='independent synthetic execution-contract proposal; not installed; no formal acceptance',
    shared_source_pins_unchanged=True, results=dict(passed=36, total=36),
    artifacts={name: hashlib.sha256((OWN / name).read_bytes()).hexdigest() for name in names})
raw = json.dumps(receipt, indent=2).encode()
with (OWN / 'FINAL_RECEIPT.json').open('xb') as handle:
    handle.write(raw)
print(json.dumps({'receipt_sha256': hashlib.sha256(raw).hexdigest(), **receipt}, indent=2))
