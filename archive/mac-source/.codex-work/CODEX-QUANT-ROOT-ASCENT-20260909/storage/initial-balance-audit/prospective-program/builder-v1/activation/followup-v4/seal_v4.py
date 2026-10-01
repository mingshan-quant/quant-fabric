#!/usr/bin/env python3
"""Freeze only this local candidate, preserving the open native claim failure."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
V3 = HERE.parent/'followup-v3'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(name, value):
    with (HERE/name).open('x') as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write('\n')


def v3_check():
    raw = (V3/'FILES_SHA256.json').read_bytes()
    assert sha(raw) == '20f52893c7cbd0a7c32054b3167b5ca71d42f0adddc560ba6ad0e5eecc946bc3'
    files = json.loads(raw)['files']
    for item in files:
        actual = (V3/item['path']).read_bytes()
        assert sha(actual) == item['sha256'] and len(actual) == item['bytes']
    return len(files)


def main():
    assert not any((HERE/n).exists() for n in ['FILES_SHA256.json', 'TEST_RESULTS.json'])
    preserved = v3_check()
    outputs = []
    for name in ['test_transactions.py', 'test_v4.py']:
        run = subprocess.run([sys.executable, '-B', '-W', 'error::ResourceWarning', str(HERE/name)],
                             cwd=HERE, capture_output=True, text=True, timeout=30)
        output = run.stdout+run.stderr
        assert run.returncode == 0, output
        expected = 'Ran 45 tests' if name == 'test_transactions.py' else 'Ran 9 tests'
        assert expected in output
        if name == 'test_v4.py':
            assert 'OK (expected failures=1)' in output
        outputs.append({'suite': name, 'returncode': run.returncode, 'output': output})
    assert v3_check() == preserved
    remaining = [p.name for p in HERE.iterdir() if p.name.startswith(('probe-', 'v4-native-', 'v3-test-')) or p.name == '__pycache__']
    assert not remaining, remaining
    result = {'checked_at': datetime.now(timezone.utc).isoformat(),
        'status': 'BLOCKED_NATIVE_CLAIM_PIN_FIX', 'tests_run': 54, 'passed': 53,
        'known_native_failures': 1, 'unexpected_errors': 0, 'outputs': outputs,
        'production_registration_available': False, 'v3_frozen_files_unchanged': preserved,
        'preview_shared_cache_writes': False, 'preview_outcome_history_reads': False,
        'hub_writes': 0, 'real_claims': 0, 'live_108_readiness_proved': False,
        'local_transaction_guard': 'EXPLICIT_FINITE_FIXTURE_ASSUMPTION_ONLY',
        'temporary_directories_remaining': remaining}
    save('TEST_RESULTS.json', result)
    files = []
    for path in sorted(HERE.rglob('*')):
        assert not path.is_symlink()
        if path.is_file():
            raw = path.read_bytes()
            files.append({'path': str(path.relative_to(HERE)), 'bytes': len(raw), 'sha256': sha(raw)})
    save('FILES_SHA256.json', {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'status': 'BUILDER_CANDIDATE_BLOCKED_NATIVE_PIN_FIX', 'files': files,
        'independent_review': 'NOT_SELF_ACCEPTED', 'hub_writes': 0})
    print(json.dumps({'tests_run':54,'passed':53,'open_native_failure':1,
        'v3_frozen_files_unchanged':preserved,'helper_sha256':sha((HERE/'enable_v7.py').read_bytes()),
        'seal_sha256':sha((HERE/'FILES_SHA256.json').read_bytes()), 'files':len(files)}))


if __name__ == '__main__':
    main()
