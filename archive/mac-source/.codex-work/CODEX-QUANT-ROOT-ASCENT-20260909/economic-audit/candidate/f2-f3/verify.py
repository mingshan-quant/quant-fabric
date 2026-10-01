"""Local verification receipts and two-file patch; never touches live endpoints."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]
NAMES = ('evidence_index_bnb_min_backtest_absorber.py', 'development_economic_interpretation.py')
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(MISSION / 'candidate'))
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
receipt = {'authority': 'BUILDER_F2_F3_REPAIR_CHECKS_NOT_INDEPENDENT_ACCEPTANCE',
    'remote_writes': False, 'production_evidence_consumed': 0,
    'local_base_sha256': {n: sha(HERE / 'preimage' / n) for n in NAMES},
    'candidate_sha256': {n: sha(MISSION / 'candidate' / n) for n in NAMES}, 'tests': {}}
guards = [p for p in (MISSION / 'candidate').glob('*.py') if p.name not in NAMES]
guards += [MISSION / 'worker-candidate/qf_research_cashflow.py', MISSION / 'independent-cashflow-check/REPORT.md']
before = {str(p.relative_to(MISSION)): sha(p) for p in guards}
for label, directory, pattern in (('f2_f3_tests', HERE, 'test_repairs.py'), ('main_tests', MISSION / 'tests', 'test_*.py')):
    command = [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(directory), '-p', pattern, '-v']
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=120)
    log = HERE / (label + '.log'); log.write_text(result.stdout + result.stderr)
    receipt['tests'][label] = {'returncode': result.returncode, 'log': str(log), 'sha256': sha(log)}
receipt['nonowned_source_unchanged_during_verification'] = {
    str(p.relative_to(MISSION)): sha(p) == before[str(p.relative_to(MISSION))] for p in guards}
patch = ''
for name in NAMES:
    old = (HERE / 'preimage' / name).read_text().splitlines(True)
    new = (MISSION / 'candidate' / name).read_text().splitlines(True)
    patch += ''.join(difflib.unified_diff(old, new, fromfile='a/' + name, tofile='b/' + name))
(HERE / 'f2-f3.patch').write_text(patch)
receipt['patch_sha256'] = sha(HERE / 'f2-f3.patch')
receipt['candidate_unchanged_during_tests'] = all(sha(MISSION / 'candidate' / n) == receipt['candidate_sha256'][n] for n in NAMES)
receipt['status'] = 'PASS' if all(t['returncode'] == 0 for t in receipt['tests'].values()) and receipt['candidate_unchanged_during_tests'] else 'FAIL'
(HERE / 'verification.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
print(json.dumps(receipt, sort_keys=True))
raise SystemExit(0 if receipt['status'] == 'PASS' else 1)
