import hashlib
import json
from pathlib import Path
import sys

B = Path(__file__).resolve().parent
ROOT = B.parent / 'worker124-repair'
records = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
           for p in sorted(ROOT.rglob('*')) if p.is_file()}
if sys.argv[1] == 'before':
    target = B / 'preimage/inventory.json'
    if target.exists():
        raise SystemExit('preimage already exists')
    target.write_text(json.dumps(records, indent=2) + '\n')
else:
    old = json.loads((B / 'preimage/inventory.json').read_text())
    changed = [k for k in sorted(old.keys() | records.keys()) if old.get(k) != records.get(k)]
    assert 'deepseek_harness_canary.py' in changed
    assert set(changed) <= {'deepseek_harness_canary.py', 'local_worker_client.py'}, changed
    print(json.dumps({'changed': changed, 'unchanged_files': len(records) - 1,
                      'copied_release123_receipt': 'UNCHANGED_NOT_CURRENT124'}))
