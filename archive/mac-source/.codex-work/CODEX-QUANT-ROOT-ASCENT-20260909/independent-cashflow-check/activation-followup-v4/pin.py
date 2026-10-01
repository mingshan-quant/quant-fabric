"""Append-only local read pin, no target execution."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
OWN = Path(__file__).resolve().parent
BASE = OWN.parents[1] / 'storage/initial-balance-audit/prospective-program/builder-v1/activation/followup-v4'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
seal = (BASE / 'FILES_SHA256.json').read_bytes()
assert sha(seal) == '6429ce11c766f807a9251f7fdfe501a3b20bee6b31221a5396262bb6ede505a1'
pins = {'FILES_SHA256.json': sha(seal)}
for entry in json.loads(seal)['files']:
    raw = (BASE / entry['path']).read_bytes()
    assert sha(raw) == entry['sha256'] and len(raw) == entry['bytes']
    pins[entry['path']] = sha(raw)
for name, expected in pins.items():
    raw = (BASE / name).read_bytes()
    assert sha(raw) == expected
    target = OWN / 'snapshot' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as handle: handle.write(raw)
assert pins['enable_v7.py'] == '205fc3021a7f7884117968a7716e35cbb6e4d513fc664c3864bd82e4b2dcc71a'
with (OWN / 'READ_PINS.json').open('x') as handle:
    json.dump({'captured_at': datetime.now(timezone.utc).isoformat(), 'source_base': str(BASE),
               'sha256': pins, 'Hub_access': False}, handle, indent=2)
print(json.dumps({'files': len(pins), 'helper': pins['enable_v7.py'], 'seal': pins['FILES_SHA256.json']}))
