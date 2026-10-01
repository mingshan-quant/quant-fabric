#!/usr/bin/env python3
"""One-shot local Builder test/freeze; never touches predecessor or Hub files."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def create(name, value):
    with (HERE/name).open('x') as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write('\n')


def main():
    for name in ['FILES_SHA256.json', 'TEST_RESULTS.json', 'PREDECESSOR_READBACK.json']:
        if (HERE/name).exists():
            raise SystemExit('RELEASE_ALREADY_MATERIALIZED_NO_RESEAL')
    before = {}
    checks = []
    for base in [HERE.parent.parent, HERE.parent, HERE.parent/'followup-v2']:
        manifest_path = base/'FILES_SHA256.json'
        manifest = manifest_path.read_bytes()
        check = {'manifest': str(manifest_path.relative_to(HERE.parents[5])),
                 'manifest_sha256': digest(manifest), 'files_checked': 0, 'match': True}
        before[manifest_path] = digest(manifest)
        for item in json.loads(manifest)['files']:
            path = base/item['path']
            if path.resolve() != path or not path.is_file():
                raise SystemExit('PREDECESSOR_REGULAR_FILE_REQUIRED')
            raw = path.read_bytes()
            if digest(raw) != item['sha256'] or len(raw) != item['bytes']:
                raise SystemExit('FROZEN_PREDECESSOR_MISMATCH:'+item['path'])
            before[path] = digest(raw)
            check['files_checked'] += 1
        checks.append(check)
    run = subprocess.run([sys.executable, '-B', '-W', 'error::ResourceWarning', str(HERE/'test_followup_v3.py')],
                         cwd=HERE, capture_output=True, text=True, timeout=30)
    output = run.stdout+run.stderr
    print(output, end='')
    match = re.search(r'Ran (\d+) tests in ([0-9.]+)s', output)
    if run.returncode or not match or not output.rstrip().endswith('OK'):
        raise SystemExit('BUILDER_TEST_FAILURE_NO_FREEZE')
    for path, expected in before.items():
        if digest(path.read_bytes()) != expected:
            raise SystemExit('PREDECESSOR_CHANGED_DURING_TEST')
    if any(p.name.startswith('v3-test-') or p.name == '__pycache__' for p in HERE.iterdir()):
        raise SystemExit('TEMPORARY_TEST_ARTIFACT_REMAINS')
    native = json.loads((HERE/'NATIVE_SOURCE_READBACK.json').read_text())
    for item in native['files']:
        if digest((HERE/'native-source'/item['name']).read_bytes()) != item['sha256']:
            raise SystemExit('NATIVE_SNAPSHOT_PIN_MISMATCH')
    claim = json.loads((HERE/'CLAIM_SOURCE_READBACK.json').read_text())
    for item in claim['functions']:
        if digest((HERE/'claim-source'/(item['name']+'.py')).read_bytes()) != item['sha256']:
            raise SystemExit('CLAIM_SNAPSHOT_PIN_MISMATCH')
    create('PREDECESSOR_READBACK.json', {'checks': checks, 'before_and_after_match': True,
                                      'predecessor_writes': 0})
    create('TEST_RESULTS.json', {'checked_at': datetime.now(timezone.utc).isoformat(),
        'status': 'BUILDER_TEST_PASS_INDEPENDENT_REVIEW_PENDING',
        'tests_run': int(match[1]), 'seconds_reported': float(match[2]),
        'exit_code': run.returncode, 'failures': 0, 'errors': 0,
        'test_output': output, 'hub_writes': 0, 'live_activation': False,
        'full_native_cli_tested': False, 'pending_registration_implemented': False,
        'native_source_checked_at': native['checked_at'],
        'claim_source_checked_at': claim['checked_at'],
        'native_claim_version_ignores_fourth_component': True,
        'claim_receiver_invoked': False,
        'native_scope': 'Pinned lifecycle literals and unchanged functions in bounded local fixtures; not live dispatch evidence',
        'test_temporaries_remaining': False})
    files = []
    for path in sorted(HERE.rglob('*')):
        if path.is_symlink():
            raise SystemExit('RELEASE_SYMLINK_REFUSED')
        if path.is_file():
            raw = path.read_bytes()
            files.append({'path': str(path.relative_to(HERE)), 'bytes': len(raw), 'sha256': digest(raw)})
    create('FILES_SHA256.json', {'schema': 'activation_followup_v3_builder_freeze',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'files': files,
        'tests_passed': int(match[1]), 'independent_review': 'PENDING_BOOLE',
        'hub_writes': 0, 'enabled': False, 'pending_registration_mode': False})
    print(json.dumps({'seal_sha256': digest((HERE/'FILES_SHA256.json').read_bytes()),
                      'helper_sha256': digest((HERE/'enable_v7.py').read_bytes()),
                      'tests_passed': int(match[1]), 'files': len(files)}, sort_keys=True))


if __name__ == '__main__':
    main()
