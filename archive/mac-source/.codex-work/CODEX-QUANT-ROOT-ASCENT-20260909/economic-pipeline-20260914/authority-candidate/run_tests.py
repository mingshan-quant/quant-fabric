"""Persist local isolated test output without economic or production effects."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent
p = subprocess.run([sys.executable, '-B', str(B / 'test_existing_authority.py')],
                   capture_output=True, text=True, timeout=60, cwd=B)
out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'exit_code': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr,
       'scope': 'Synthetic isolated fixtures and unchanged captured production functions; no economic execution.',
       'test_source_sha256': hashlib.sha256((B/'test_existing_authority.py').read_bytes()).hexdigest(),
       'source_hashes': {s.name: hashlib.sha256(s.read_bytes()).hexdigest() for s in (B/'source').glob('*.py')}}
name = 'tests-' + out['at'].replace(':', '').replace('.', '') + '.json'
with (B/name).open('x') as f:
    json.dump(out, f, indent=2); f.write('\n')
print(json.dumps({'receipt': str(B/name), 'exit_code': p.returncode, 'output': p.stderr}))
sys.exit(p.returncode)
