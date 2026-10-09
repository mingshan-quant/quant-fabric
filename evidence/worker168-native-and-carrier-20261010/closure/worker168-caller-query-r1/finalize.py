"""Persist narrow tests and freeze exact candidate plus Main's existing readonly receipt."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import unittest

HERE = Path(__file__).resolve().parent
B100 = HERE.parent


def sha(raw): return hashlib.sha256(raw).hexdigest()


def identity(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(HERE)), 'bytes': len(raw), 'sha256': sha(raw)}


def create(name, value):
    with (HERE / name).open('x') as f:
        json.dump(value, f, ensure_ascii=True, indent=2); f.write('\n')


def main():
    for name in ('TEST_OUTPUT.txt', 'TEST_RESULT.json', 'RESULT.json', 'MANIFEST.json'):
        assert not (HERE / name).exists(), 'preserve existing receipt'
    refs = json.loads((HERE / 'SOURCE_REFERENCES.json').read_bytes())
    for ref in refs[:6]:
        assert sha((HERE / 'candidate' / ref['name']).read_bytes()) == ref['new_sha256']
        assert sha((B100 / 'worker168-readonly-diagnostic/caller-bound' / ref['name']).read_bytes()) == ref['old_sha256']
    actual_path = B100 / 'worker168-query-live-20261009T221857Z.json'
    actual_raw = actual_path.read_bytes()
    actual = json.loads(actual_raw)
    assert actual['candidate_sha256'] == refs[0]['new_sha256']
    assert actual['readonly'] is True and actual['dispatch_occurred'] is False
    with (HERE / 'history/MAIN_READONLY_OBSERVATION.json').open('xb') as f: f.write(actual_raw)
    spec = importlib.util.spec_from_file_location('test_query', HERE / 'test_query.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    output = io.StringIO()
    tests = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(module))
    with (HERE / 'TEST_OUTPUT.txt').open('x') as f: f.write(output.getvalue())
    result = {'tests_run': tests.testsRun, 'failures': len(tests.failures), 'errors': len(tests.errors),
        'passed': tests.wasSuccessful(), 'sqlite_version': sqlite3.sqlite_version,
        'candidate_sha256': refs[0]['new_sha256'], 'test_sha256': sha((HERE / 'test_query.py').read_bytes()),
        'scope': 'LOCAL_READ_PATH_FIXTURES_ONLY', 'Provider_calls': 0, 'Hub_calls_by_author': 0,
        'original_CLI_calls': 0, 'production_writes': 0}
    create('TEST_RESULT.json', result)
    assert tests.wasSuccessful() and tests.testsRun == 13
    create('RESULT.json', {
        'status': 'CANDIDATE_TESTED_MAIN_READONLY_OBSERVED_PENDING_INDEPENDENT_REVIEW',
        'author_thread_id': '01a11fe6-f320-7201-a0bc-0c8488badc91',
        'frozen_at': datetime.now(timezone.utc).isoformat(),
        'task_id': 'qf-worker168-D-readonly-20261010-001',
        'generation': '11f7a7f66d294bc2bac50c486f589b2c',
        'candidate_files': {r['name']: r['new_sha256'] for r in refs[:6]},
        'only_changed_function': 'existing_task', 'original_common_deadline_source_unchanged': True,
        'per_read_deadline_seconds': 5, 'total_read_deadline_seconds': 30,
        'metadata_page_rows': 128, 'max_metadata_pages': 128,
        'fixed_transaction_snapshot': True, 'history_floor_filter': False,
        'status_or_projected_filter': False, 'JSONL_substitution': False,
        'incomplete_read_returns_absent': False, 'new_index_or_schema': False,
        'tests': result, 'main_actual_readonly_observation': actual,
        'main_observation_source': str(actual_path), 'main_observation_sha256': sha(actual_raw),
        'future_performance_guaranteed': False, 'caller_qualified_by_author': False,
        'Provider_authorized': False, 'research_grant': False, 'Hermes_signature': False,
        'resource_grant': False, 'task_dispatched': False, 'production_changed': False})
    files = [identity(path) for path in sorted(HERE.rglob('*')) if path.is_file()]
    create('MANIFEST.json', {'schema': 'local_candidate_freeze_v1',
        'scope': 'worker168_existing_task_canonical_index_keyset_read_only_delta',
        'files': files, 'file_count': len(files), 'total_bytes': sum(x['bytes'] for x in files),
        'manifest_self_excluded': True, 'review_or_deployment_authorization': False})
    print(json.dumps({'manifest': identity(HERE / 'MANIFEST.json'), 'result': identity(HERE / 'RESULT.json'),
                      'candidate': identity(HERE / 'candidate/d_once.py'), 'tests': result}))


if __name__ == '__main__': main()
