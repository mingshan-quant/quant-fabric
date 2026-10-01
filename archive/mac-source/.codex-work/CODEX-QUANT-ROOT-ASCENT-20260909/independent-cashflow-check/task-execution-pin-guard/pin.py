from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
OWN = Path(__file__).resolve().parent
BASE = OWN.parents[1] / 'research/task-execution-pin-guard'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
raw = (BASE / 'FINAL_RECEIPT.json').read_bytes()
assert sha(raw).startswith('1a0983')
release = json.loads(raw)
assert release['candidate_main_sha256'] == '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
pins = dict(release['files'], **{'FINAL_RECEIPT.json': sha(raw)})
for name, expected in pins.items():
    value = (BASE / name).read_bytes()
    assert sha(value) == expected
    target = OWN / 'snapshot' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as handle: handle.write(value)
with (OWN / 'READ_PINS.json').open('x') as handle:
    json.dump({'captured_at': datetime.now(timezone.utc).isoformat(), 'source_base': str(BASE),
               'sha256': pins, 'Hub_access': False}, handle, indent=2)
print(json.dumps({'candidate': release['candidate_main_sha256'], 'receipt': sha(raw)}))
