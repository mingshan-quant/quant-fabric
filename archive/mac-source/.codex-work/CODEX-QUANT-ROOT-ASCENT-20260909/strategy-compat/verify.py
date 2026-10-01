"""Local Builder verification; generated outputs stay inside strategy-compat."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
environment = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(ROOT / 'candidate'))
groups = {
    'main_tests': [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(ROOT / 'tests'), '-p', 'test_*.py', '-v'],
    'compatibility_tests': [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(HERE), '-p', 'test_strategy_compatibility.py', '-v'],
}
receipt = {'authority': 'BUILDER_TESTS_NOT_FORMAL_ACCEPTANCE', 'remote_writes': False,
           'economic_outcomes': 0, 'tests': {}, 'source_sha256': {}}
for name, command in groups.items():
    result = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=120)
    log = HERE / (name + '.log')
    log.write_text(result.stdout + result.stderr)
    receipt['tests'][name] = {'returncode': result.returncode, 'log': str(log),
                            'sha256': hashlib.sha256(log.read_bytes()).hexdigest()}
for path in [ROOT / 'research/FundingCarryTemplate.py', ROOT / 'tests/test_funding_strategy.py', *HERE.glob('*.py')]:
    receipt['source_sha256'][str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
before = (HERE / 'preimage/FundingCarryTemplate.py').read_text().splitlines(True)
after = (ROOT / 'research/FundingCarryTemplate.py').read_text().splitlines(True)
(HERE / 'strategy-only.patch').write_text(''.join(difflib.unified_diff(before, after,
    fromfile='a/research/FundingCarryTemplate.py', tofile='b/research/FundingCarryTemplate.py')))
(HERE / 'recovery-helper.patch').write_text(''.join(difflib.unified_diff([], (HERE / 'strategy_compatibility.py').read_text().splitlines(True),
    fromfile='/dev/null', tofile='b/strategy_compatibility.py')))
receipt['status'] = 'PASS' if all(r['returncode'] == 0 for r in receipt['tests'].values()) else 'FAIL'
(HERE / 'verification.json').write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
print(json.dumps(receipt, sort_keys=True))
raise SystemExit(0 if receipt['status'] == 'PASS' else 1)
