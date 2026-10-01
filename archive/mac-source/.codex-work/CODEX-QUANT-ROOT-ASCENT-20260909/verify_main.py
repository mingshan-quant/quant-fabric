"""Record fresh Builder tests without replacing previous test evidence."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = '/Users/dengmingshan/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
destination = ROOT / 'evidence' / stamp
destination.mkdir(parents=True, exist_ok=False)
receipt = {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'timestamp': stamp,
           'authority_class': 'BUILDER_TESTS_NOT_INDEPENDENT_ACCEPTANCE', 'tests': []}
for label, args in (
        ('controller_strategy_custody', ['-m', 'unittest', 'discover', '-s', str(ROOT / 'tests'), '-p', 'test_*.py', '-v']),
        ('worker_cashflow_host', ['-m', 'unittest', 'discover', '-s', str(ROOT / 'worker-tests'), '-p', 'test_*.py', '-v']),
        ('independent_builder_falsifiers', [str(ROOT / 'storage/research-review/falsifiers.py')])):
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'candidate')}
    result = subprocess.run([PYTHON, '-B', *args], capture_output=True, timeout=180, env=env)
    output = destination / (label + '.log')
    output.write_bytes(result.stdout + result.stderr)
    receipt['tests'].append({'label': label, 'returncode': result.returncode,
                             'output': str(output), 'sha256': hashlib.sha256(output.read_bytes()).hexdigest()})
receipt['source_hashes'] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for folder in ('candidate', 'research', 'tests', 'worker-candidate')
                          for p in sorted((ROOT / folder).glob('*.py'))}
receipt['status'] = 'PASS' if all(t['returncode'] == 0 for t in receipt['tests']) else 'FAIL'
path = destination / 'builder_checks.json'
path.write_text(json.dumps(receipt, indent=2))
print(json.dumps({'status': receipt['status'], 'receipt': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}))
sys.exit(receipt['status'] != 'PASS')
