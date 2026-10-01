"""Mechanically stage a two-hunk optional transaction guard; never deploy."""
import difflib
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
base = (ROOT/'base/v8_canonical_kernel.py').read_text()
assert hashlib.sha256(base.encode()).hexdigest() == '6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d'
old_signature = '    metadata: dict | None = None,\n) -> dict:\n    root = Path(root).resolve()'
new_signature = '    metadata: dict | None = None,\n    precommit_check=None,\n) -> dict:\n    root = Path(root).resolve()'
old_guard = '        else:\n            writer_epoch = conn.execute('
new_guard = ('        else:\n            # A trusted caller may bind its decision to this write transaction.\n'
             '            if precommit_check is not None:\n                precommit_check(conn)\n'
             '            writer_epoch = conn.execute(')
assert base.count(old_signature) == base.count(old_guard) == 1
candidate = base.replace(old_signature,new_signature).replace(old_guard,new_guard)
with (ROOT/'v8_canonical_kernel.py').open('x') as handle:
    handle.write(candidate)
with (ROOT/'kernel_precommit_check.patch').open('x') as handle:
    handle.writelines(difflib.unified_diff(base.splitlines(True),candidate.splitlines(True),
        fromfile='a/10_scripts/v8_canonical_kernel.py',tofile='b/10_scripts/v8_canonical_kernel.py'))
print(hashlib.sha256(candidate.encode()).hexdigest())
