from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
OWN = Path(__file__).resolve().parent
BASE = OWN.parents[1] / 'storage/initial-balance-audit/prospective-program/builder-v1/activation/followup-v5'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
seal = (BASE / 'FILES_SHA256.json').read_bytes()
pins = {'FILES_SHA256.json': sha(seal)}
for entry in json.loads(seal)['files']:
    raw = (BASE / entry['path']).read_bytes()
    assert sha(raw) == entry['sha256'] and len(raw) == entry['bytes']
    pins[entry['path']] = sha(raw)
assert pins['enable_v7.py'] == '118ae195f50eed282854baf1d5c1198c1a700f1c8de02de34ba9e272cbc5bde4'
for name, expected in pins.items():
    raw = (BASE / name).read_bytes()
    assert sha(raw) == expected
    target = OWN / 'snapshot' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as handle: handle.write(raw)
inputs = json.loads((BASE / 'RELEASE_INPUTS.json').read_bytes())
input_checks = {}
for row in inputs['inputs']:
    actual = sha((OWN.parents[1] / row['path']).read_bytes())
    assert actual == row['sha256']
    input_checks[row['path']] = actual
guard = OWN.parent / 'task-execution-pin-guard/snapshot'
assert sha((guard / 'candidate_main.py').read_bytes()) == inputs['api_source_sha256']
with (OWN / 'READ_PINS.json').open('x') as handle:
    json.dump({'captured_at': datetime.now(timezone.utc).isoformat(), 'source_base': str(BASE),
               'sha256': pins, 'release_inputs_verified': input_checks, 'Hub_access': False}, handle, indent=2)
print(json.dumps({'helper': pins['enable_v7.py'], 'seal': pins['FILES_SHA256.json'], 'inputs_verified': len(input_checks)}))
