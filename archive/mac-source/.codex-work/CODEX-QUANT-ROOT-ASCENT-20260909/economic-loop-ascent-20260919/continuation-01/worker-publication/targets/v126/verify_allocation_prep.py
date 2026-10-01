"""Record only local allocation tests; never execute the activation entry point."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PUB = HERE.parents[1]
C = PUB.parent
sys.path.insert(0, str(PUB))
from prepare_publication import enc, freeze, read, require, sha


if __name__ == '__main__':
    runs = []
    for label, flags in [('normal', []), ('optimized', ['-O'])]:
        command = [sys.executable, *flags, '-B', '-m', 'unittest', 'test_repair_allocation126', '-v']
        p = subprocess.run(command, cwd=C, capture_output=True, timeout=60,
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        raw = p.stdout+p.stderr
        path = HERE/f'allocation-prep-tests-{label}.raw.txt'
        freeze(path, raw)
        runs.append({'label': label, 'exit_code': p.returncode, 'path': str(path.relative_to(C)), 'sha256': sha(raw)})
        require(p.returncode == 0, 'allocation_tests_failed')
    files = {n: sha(read(C/n)) for n in ('repair_allocation126.py', 'test_repair_allocation126.py', 'activate_repaired_supply126.py')}
    receipt = {'status': 'LOCAL_PREP_COMPLETE_HELD_FAILED_ACTUAL126_PREFLIGHT',
               'runs': runs, 'tests_per_run': 18, 'files': files,
               'actual_preflight': {'path': 'preflight126-raw-inspection.json',
                                    'sha256': sha(read(C/'preflight126-raw-inspection.json')),
                                    'failure': 'PROFILE_COMPOSITION/QF_REVIEWED_RUNTIME_HASH_MISMATCH'},
               'old_budget': [6, 4, 9000], 'prepared_remaining_budget': [5, 4, 8700],
               'expiry': '2026-09-26T20:41:29.012197+00:00', 'refund': False,
               'production_writes': 0, 'activation': False, 'model_calls': 0,
               'frozen126_delivery_unchanged': sha(read(HERE/'delivery-staged-v126.json')) ==
                    '7099d97a2842ee2cf52573468b34b83d903cb92ef7d55d145f42ac1dff2212f2'}
    require(receipt['frozen126_delivery_unchanged'], 'frozen126_delivery_drift')
    raw = enc(receipt)+b'\n'
    freeze(HERE/'allocation-prep.json', raw)
    print(json.dumps({'receipt': str(HERE/'allocation-prep.json'), 'sha256': sha(raw), **receipt}))
