"""Offline fixture qualification and immutable local candidate inventory."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def freeze(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
    return hashlib.sha256(raw).hexdigest()


if __name__ == '__main__':
    results = []
    for flags in (['-B'], ['-B', '-O']):
        command = [sys.executable, *flags, '-m', 'unittest', '-v', 'test_readback.py']
        process = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=60)
        results.append({'command': command, 'returncode': process.returncode,
                        'stdout': process.stdout, 'stderr': process.stderr})
    evidence = {'schema': 'offline-qualification/v1', 'at': datetime.now(timezone.utc).isoformat(),
                'tests': results, 'targets_contacted': False, 'model_calls': 0,
                'passed': all(row['returncode'] == 0 for row in results)}
    evidence_hash = freeze(HERE / 'qualification.json', evidence)
    if not evidence['passed']:
        raise SystemExit(1)
    names = ['probe.py', 'collect.py', 'test_readback.py', 'qualify.py', 'README.md', 'qualification.json']
    files = [{'path': name, 'sha256': hashlib.sha256((HERE / name).read_bytes()).hexdigest(),
              'bytes': (HERE / name).stat().st_size} for name in names]
    manifest_hash = freeze(HERE / 'MANIFEST.json', {'schema': 'candidate-freeze/v1', 'files': files,
        'scope': 'READ_ONLY_DESTINATION_COLLECTOR_PREPARED_NOT_INVOKED',
        'qualification_sha256': evidence_hash, 'production_deployed': False,
        'acceptance': 'BUILDER_TESTS_ONLY'})
    print(json.dumps({'passed': True, 'manifest_sha256': manifest_hash,
                      'qualification_sha256': evidence_hash, 'targets_contacted': False}))
