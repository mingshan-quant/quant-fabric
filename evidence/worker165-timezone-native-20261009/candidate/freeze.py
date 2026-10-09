"""Freeze local affected-delta tests and artifacts; no remote operation."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def save(name, raw):
    with (BASE/name).open('xb') as stream:
        stream.write(raw)


def main():
    assert not (BASE/'MANIFEST.json').exists()
    run = subprocess.run([sys.executable, '-I', '-B', str(BASE/'test_candidate.py')],
                         capture_output=True, timeout=60)
    save('TEST_STDOUT.json', run.stdout)
    save('TEST_STDERR.txt', run.stderr)
    assert run.returncode == 0 and re.search(rb'Ran 10 tests', run.stderr)
    result = {'status': 'BUILDER_PASS_FIXED165_TZDATA_DELTA_PENDING_FARADAY',
        'tests': 10, 'test_exit_code': 0, 'Windows_native_tested': False,
        'isolated_no_system_TZPATH_no_site_tested': True,
        'original164_failure_reproduced': True, 'candidate_import_and06_window_passed': True,
        'original_failed001_preserved': True, 'Provider_calls': 0, 'SDK_calls': 0,
        'production_writes': 0, 'installed_published_dispatched': False,
        'public_dependency_downloads': 2, 'budget_algorithm_changed': False,
        'fixed_offset_or_UTC_substitution': False, 'business_acceptance': False,
        'review_scope': 'Only actual ZoneInfoNotFoundError dependency delta'}
    save('RESULT.json', (json.dumps(result, indent=2)+'\n').encode())
    files = []
    for path in sorted(BASE.rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts or 'test-work' in path.parts:
            continue
        raw = path.read_bytes()
        files.append({'path': path.relative_to(BASE).as_posix(), 'bytes': len(raw), 'sha256': sha(raw)})
    raw = (json.dumps({'schema': 'qf_fixed_worker165_timezone_delta_v1', 'files': files,
                      'total_bytes': sum(row['bytes'] for row in files)}, indent=2)+'\n').encode()
    save('MANIFEST.json', raw)
    print(json.dumps({'files': len(files), 'total_bytes': sum(row['bytes'] for row in files),
                      'manifest_sha256': sha(raw), 'tests': 10}))


if __name__ == '__main__':
    main()
