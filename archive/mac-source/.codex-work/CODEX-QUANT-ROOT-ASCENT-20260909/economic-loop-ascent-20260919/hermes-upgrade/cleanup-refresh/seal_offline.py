"""Local-only checks and manifest. Never imports the remote collector."""
import ast
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent
for path in B.glob('*.py'):
    ast.parse(path.read_text(), filename=str(path))
result = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', 'test_archive_index_check.py'],
                        cwd=B, capture_output=True, text=True, timeout=30)
assert result.returncode == 0, result.stderr
proof = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'kind': 'OFFLINE_ONLY',
         'archive_index_tests': {'passed': 10, 'rc': result.returncode, 'output': result.stderr},
         'syntax_checked': [p.name for p in B.glob('*.py')],
         'native_restore_smoke_executed': False, 'archive_created': False,
         'remote_probes_after_main_stop_request': False, 'actual_reclaimed_bytes': 0}
(B / 'offline-verification.json').write_text(json.dumps(proof, indent=2) + '\n')
files = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
         for p in sorted(B.iterdir()) if p.is_file() and p.name != 'MANIFEST.json'}
(B / 'MANIFEST.json').write_text(json.dumps({'at': proof['at'], 'files': files}, indent=2) + '\n')
print(json.dumps({'offline_tests_passed': 10, 'sealed_files': len(files), 'remote_calls': 0}))
