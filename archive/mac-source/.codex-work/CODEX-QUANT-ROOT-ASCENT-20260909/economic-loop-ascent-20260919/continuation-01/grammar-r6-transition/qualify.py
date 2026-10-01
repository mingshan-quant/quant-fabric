"""Offline native qualification. Only this folder and OS temp fixtures written."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def hashes():
    paths = sorted(HERE.glob('*.py'))+sorted((HERE/'captures').glob('*.json'))
    return {str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    before = hashes(); results = []
    for flags in (['-B'], ['-B', '-O']):
        command = [sys.executable, *flags, '-m', 'unittest', '-v', 'test_transition.py']
        proc = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=90)
        count = re.search(r'Ran (\d+) tests? in ', proc.stderr)
        results.append({'command': command, 'returncode': proc.returncode,
                        'tests': int(count.group(1)) if count else None,
                        'stdout': proc.stdout, 'stderr': proc.stderr})
    unchanged = hashes() == before
    passed = unchanged and all(x['returncode'] == 0 and x['tests'] == 20 for x in results)
    result = {'at': datetime.now(timezone.utc).isoformat(), 'status': 'PASS' if passed else 'FAIL',
              'scope': 'BUILDER_OFFLINE_NATIVE_TESTS_NOT_INDEPENDENT_ACCEPTANCE',
              'results': results, 'source_hashes': before, 'source_unchanged': unchanged,
              'model_calls': 0, 'production_writes': 0, 'activation': False}
    out = HERE/'qualification'; out.mkdir(exist_ok=True)
    path = out/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    raw = (json.dumps(result, sort_keys=True, indent=2)+'\n').encode()
    with path.open('xb') as stream: stream.write(raw)
    print(json.dumps({'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'status': result['status'], 'tests_each': [x['tests'] for x in results]}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
