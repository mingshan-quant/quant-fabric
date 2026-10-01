"""Generate a diff, run local tests and inventory this bounded sidecar."""
import ast
import difflib
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
old = (HERE / 'baseline_supply.py').read_bytes()
new = (HERE / 'research_development_supply_candidate.py').read_bytes()
assert hashlib.sha256(old).hexdigest() == '712ba19d919eeb9be327d547c41a2d7d0d52a293ff4bcda77cbb30346f135d42'
for filename in ('baseline_supply.py', 'research_development_supply_candidate.py', 'canonical_request_candidate.py'):
    ast.parse((HERE / filename).read_bytes())
diff = ''.join(difflib.unified_diff(old.decode().splitlines(keepends=True),
    new.decode().splitlines(keepends=True), fromfile='a/10_scripts/research_development_supply.py',
    tofile='b/10_scripts/research_development_supply.py'))
(HERE / 'canonical_request.patch').write_text(diff)
result = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', 'test_canonical_lookup'],
    cwd=HERE, capture_output=True, timeout=30)
(HERE / 'tests.stdout').write_bytes(result.stdout)
(HERE / 'tests.stderr').write_bytes(result.stderr)
receipt = {'status': 'SYNTHETIC_TESTS_ONLY_NOT_ACCEPTANCE',
    'captured_utc': datetime.now(timezone.utc).isoformat(), 'exit_code': result.returncode,
    'python': platform.python_version(), 'sqlite_version': sqlite3.sqlite_version,
    'test_source_sha256': hashlib.sha256((HERE / 'test_canonical_lookup.py').read_bytes()).hexdigest(),
    'candidate_sha256': hashlib.sha256(new).hexdigest(),
    'baseline_sha256': hashlib.sha256(old).hexdigest(),
    'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
    'stderr_sha256': hashlib.sha256(result.stderr).hexdigest(),
    'output': result.stderr.decode()}
(HERE / 'test_results.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
print(json.dumps(receipt, indent=2))
if result.returncode:
    raise SystemExit(result.returncode)
lines = []
for file in sorted(HERE.iterdir()):
    if file.is_file() and file.name != 'SHA256SUMS':
        lines.append(hashlib.sha256(file.read_bytes()).hexdigest() + '  ' + file.name)
(HERE / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')

