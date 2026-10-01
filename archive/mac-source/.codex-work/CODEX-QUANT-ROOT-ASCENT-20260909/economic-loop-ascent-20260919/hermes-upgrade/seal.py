"""Seal sanitized Builder evidence; never connects to or modifies the Hub."""
import ast
import datetime
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tomllib
from urllib.parse import urlparse

B = Path(__file__).resolve().parent
C = B / 'candidate'
OLD = '939e45c91d751fadd94dcd1b873ac3cb44846213'
NEW = '345cd2b057a452236de401d3534b8502a7465e8d'
TAG = 'v2026.9.14'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(name):
    return json.loads((B / name).read_text())


def git(*args):
    return subprocess.check_output(['git', '-C', str(C), *args])


def test_counts(name):
    result = read(name + '/results.json')
    counts = {k: sum(row['counts'].get(k, 0) for row in result['results'])
              for k in ('tests', 'failures', 'errors', 'skipped')}
    counts['passed'] = counts['tests'] - sum(counts[k] for k in ('failures', 'errors', 'skipped'))
    return {'at': result['at'], 'counts': counts, 'files': len(result['results']),
            'nonzero': [row['test'] for row in result['results'] if row['rc']],
            'network_denied': read(name + '/network-deny.json')['verified']}


def main():
    assert git('rev-parse', 'HEAD').decode().strip() == NEW
    assert git('rev-parse', TAG + '^{}').decode().strip() == NEW
    assert not git('status', '--porcelain=v1', '--untracked-files=no')
    source_identity = {}
    for path, expected in read('hub-dispatch.json')['code_identity'].items():
        actual = hashlib.sha256(git('show', OLD + ':' + path)).hexdigest()
        assert actual == expected, path
        source_identity[path] = {'live_equals_official_baseline': True, 'sha256': actual}
    lock = tomllib.loads((C / 'uv.lock').read_text())
    package = next(p for p in lock['package'] if p['name'] == 'pillow-heif')
    wheels = []
    for path in (B / 'wheels-linux').glob('*.whl'):
        row = next(w for w in package['wheels'] if Path(urlparse(w['url']).path).name == path.name)
        actual = digest(path)
        assert row['hash'] == 'sha256:' + actual and row['size'] == path.stat().st_size
        wheels.append({'file': str(path.relative_to(B)), 'sha256': actual, 'bytes': path.stat().st_size,
                       'official_lock_match': True, 'url': row['url'],
                       'abi': 'CPython 3.11 x86_64; manylinux 2.27/2.28 <= observed glibc 2.32'})
    assert len(wheels) == 1
    original = B.parent.parent / 'integrated-20260912/hermes-upgrade'
    origins = {}
    for name in ('retained_cutover_store.py', 'db_behavior.py', 'cold_store_tests.py', 'transaction.py'):
        origins[name] = {'source': str(original / name), 'source_sha256': digest(original / name),
                         'current_sha256': digest(B / name),
                         'unchanged': digest(original / name) == digest(B / name)}
    for path in B.glob('*.py'):
        ast.parse(path.read_text(), filename=str(path))
    native = test_counts('tests-attempt2')
    integration = test_counts('integration-tests')
    assert native['counts']['failures'] == 1 and native['counts']['errors'] == 0
    assert integration['counts']['failures'] == integration['counts']['errors'] == 0
    functional = read('functional-overlay-results/results.json')
    cold = read('cold-store-results/results.json')
    assert len(functional) == 12 and len(cold) == 4
    assert all(row['passed'] for row in functional + cold)
    packages = {d.metadata['Name']: d.version for d in importlib.metadata.distributions()}
    check = subprocess.run([sys.executable, '-m', 'pip', 'check'], capture_output=True, text=True, timeout=30)
    assert check.returncode == 0, check.stdout + check.stderr
    storage = B.parent / 'storage-before-scoped.json'
    summary = {
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'status': 'BUILDER_CANDIDATE_READY_NOT_DEPLOYED_NOT_ACCEPTED',
        'official': {'tag': TAG, 'tag_object': git('rev-parse', TAG).decode().strip(),
                     'commit': NEW, 'candidate_tracked_clean': True, 'cryptographic_signature_verified': False},
        'live_dispatch_source_identity': source_identity, 'linux_wheels': wheels,
        'tests': {'native': native, 'integration': integration,
                  'functional_overlay_passed': len(functional), 'cold_store_passed': len(cold),
                  'retained_failure': 'Mac /tmp -> /private/tmp upstream test fixture mismatch; Linux recheck mandatory',
                  'target_linux_executed': False, 'live_consumers_exercised': False},
        'local_runtime': {'python': sys.version, 'platform': platform.platform(), 'sqlite': sqlite3.sqlite_version,
                          'packages': dict(sorted(packages.items())), 'pip_check': check.stdout.strip(),
                          'not_a_linux_deployable_venv': True},
        'helper_origins': origins,
        'main_storage_evidence': {'path': str(storage), 'sha256': digest(storage),
                                  'v0210_bytes': 1050173440, 'v0211_bytes': 548360192,
                                  'reclaimed_bytes': 0, 'conditional_only': True},
        'performed': {'production_writes': False, 'service_restart': False, 'config_mutation': False,
                      'review_dispatch': False, 'model_api_calls': False, 'purge': False},
        'next_owner': 'Main: guarded Linux build/tests, quiesced integration, live consumer checks, independent Acceptor',
    }
    linux = B / 'remote-linux/linux-build-result.json'
    if linux.exists():
        live_result = json.loads(linux.read_text())
        assert live_result['status'] == 'LINUX_CANDIDATE_READY'
        assert all(not value['nonzero_files'] for value in live_result['tests'].values())
        summary['status'] = 'BUILDER_LINUX_CANDIDATE_READY_NOT_DEPLOYED_NOT_ACCEPTED'
        summary['linux_result'] = {'path': str(linux), 'sha256': digest(linux), **live_result}
        summary['tests']['target_linux_executed'] = True
        summary['tests']['retained_failure'] += '; target Linux test now passed'
        summary['performed']['hub_nonactive_candidate_writes'] = True
        summary['performed']['active_runtime_mutation'] = False
        summary['next_owner'] = 'Main: quiesced integration, actual consumers, independent Acceptor; do not rebuild'
    (B / 'verification-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    selected = {p for p in B.iterdir() if p.is_file() and p.name != 'ARTIFACTS.json'
                and p.suffix in ('.py', '.md', '.json', '.txt', '.diff', '.gz')}
    for folder in ('hub-source', 'home-overlay', 'wheels-linux'):
        selected.update(p for p in (B / folder).rglob('*') if p.is_file())
    if (B / 'remote-linux').exists():
        selected.update(p for p in (B / 'remote-linux').rglob('*') if p.is_file())
    for folder in ('tests-attempt1', 'tests-attempt2', 'integration-tests',
                   'functional-results', 'functional-overlay-results', 'cold-store-results'):
        selected.update(p for p in (B / folder).iterdir() if p.is_file()
                        and p.suffix in ('.json', '.log', '.xml'))
    artifacts = {str(p.relative_to(B)): {'sha256': digest(p), 'bytes': p.stat().st_size}
                 for p in sorted(selected)}
    (B / 'ARTIFACTS.json').write_text(json.dumps({'at': summary['at'], 'files': artifacts,
        'exclusions': ['candidate and baseline covered by provenance/git', 'local venv', 'synthetic fixture state',
                       'ARTIFACTS.json itself']}, indent=2) + '\n')
    print(json.dumps({'status': summary['status'], 'native': native['counts'],
                      'integration': integration['counts'], 'functional': len(functional),
                      'cold_store': len(cold), 'sealed_files': len(artifacts), 'wheel_lock_match': True}))


if __name__ == '__main__':
    main()
