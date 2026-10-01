"""Local-only append-only pin of Singer's supplied frozen release."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OWN = Path(__file__).resolve().parent
BASE = OWN.parents[1] / 'storage/initial-balance-audit/prospective-program/builder-v1/activation/followup-v3'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
seal = (BASE / 'FILES_SHA256.json').read_bytes()
assert sha(seal) == '20f52893c7cbd0a7c32054b3167b5ca71d42f0adddc560ba6ad0e5eecc946bc3'
entries = json.loads(seal)['files']
pins = {'FILES_SHA256.json': sha(seal)}
for entry in entries:
    raw = (BASE / entry['path']).read_bytes()
    assert sha(raw) == entry['sha256'] and len(raw) == entry['bytes']
    pins[entry['path']] = sha(raw)
for name in pins:
    target = OWN / 'snapshot' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as handle:
        handle.write((BASE / name).read_bytes())
assert pins['enable_v7.py'] == '2bd742e5a9186195fb9802db2de99e7aed950bdd5a11026f85e1731ec011beb7'
with (OWN / 'READ_PINS.json').open('x') as handle:
    json.dump({'captured_at': datetime.now(timezone.utc).isoformat(), 'source_base': str(BASE),
               'sha256': pins, 'Hub_access': False}, handle, indent=2)
print(json.dumps({'helper': pins['enable_v7.py'], 'seal': pins['FILES_SHA256.json'], 'files': len(pins)}))
