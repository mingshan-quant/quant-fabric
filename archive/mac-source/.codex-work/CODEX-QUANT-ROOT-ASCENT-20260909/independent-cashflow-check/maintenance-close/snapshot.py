"""Append-only local snapshots; a snapshot is not operator authorization."""
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

OWN = Path(__file__).resolve().parent
SOURCE = OWN.parents[1] / 'worker-v106/runtime-investigation/route'
label = sys.argv[1]
assert label.isascii() and label.replace('-', '').isalnum()
dest = OWN / label
dest.mkdir(exist_ok=False)
files = ['maintenance_stage_failure_close.py', 'v8_canonical_kernel.py',
         'kernel_precommit_check.patch', 'BASE_PINS.json', 'HANDOFF.md', 'RELEASE.json',
         'base/v8_canonical_kernel.py', 'base/hub_main.py']
hashes = {}
for name in files:
    content = (SOURCE / name).read_bytes()
    target = dest / name
    target.parent.mkdir(exist_ok=True)
    with target.open('xb') as handle:
        handle.write(content)
    hashes[name] = hashlib.sha256(content).hexdigest()
assert all(hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() == value
           for name, value in hashes.items()), 'source changed during snapshot'
receipt = dict(observed_at=datetime.now(timezone.utc).isoformat(),
               source=str(SOURCE), label=label, sha256=hashes,
               actual_authorization=False, production_reads=False)
with (dest / 'READ_PINS.json').open('x') as handle:
    json.dump(receipt, handle, indent=2, sort_keys=True)
print(json.dumps(receipt, indent=2, sort_keys=True))
