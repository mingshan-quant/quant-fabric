"""Offline qualification and local-only immutable inventory."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def frozen(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    with path.open('xb') as stream:stream.write(raw)
    return sha(raw)


if __name__ == '__main__':
    rows = []
    for flags in (['-B'], ['-B', '-O']):
        cmd = [sys.executable, *flags, '-m', 'unittest', '-v', 'test_repair3.py', 'test_transaction.py']
        result = subprocess.run(cmd, cwd=HERE, text=True, capture_output=True, timeout=60)
        rows.append({'command': cmd, 'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr})
    passed = all(row['returncode'] == 0 for row in rows)
    proof = frozen(HERE/'qualification.json', {'at': datetime.now(timezone.utc).isoformat(),
        'passed': passed, 'runs': rows, 'fixture_scope': 'Actual historical129; synthetic future130; offline only',
        'target_calls': 0, 'model_calls': 0, 'independent_acceptance': False})
    if not passed:raise SystemExit(1)
    names = ['repair3.py', 'transaction.py', 'prepare_from_files.py', 'capture_history.py',
             'test_repair3.py', 'test_transaction.py', 'README.md', 'qualify.py', 'qualification.json']
    paths = [HERE/name for name in names] + sorted((HERE/'fixtures').iterdir())
    files = [{'path': str(path.relative_to(HERE)), 'sha256': sha(path.read_bytes()), 'bytes': path.stat().st_size}
             for path in paths if path.is_file()]
    digest = frozen(HERE/'MANIFEST.json', {'schema': 'repair3-preparation-freeze/v1', 'files': files,
        'qualification_sha256': proof, 'scope': 'CANDIDATE_ONLY_MAIN_INTEGRATES_NO_ACTIVATION',
        'preparation_preimage': {'path': '../repair2-preparation/repair2.py',
            'sha256': '7813fbbea21fdcaa53c00397ef19a523707f214a963c2dbfeb9cdae2ceb81204'},
        'transaction_preimage': {'path': '../repair2-transaction-control/transaction.py',
            'sha256': 'e84152cf079d8f29b09ed28d47fe548c1e0519a9ae8cea394d8271ddf68e8063'},
        'real130_proof_supplied': False, 'production_modified': False})
    print(json.dumps({'manifest_sha256': digest, 'qualification_sha256': proof, 'passed': passed,
                     'helpers': {row['path']: row['sha256'] for row in files if row['path'] in ('repair3.py', 'transaction.py')}}))
