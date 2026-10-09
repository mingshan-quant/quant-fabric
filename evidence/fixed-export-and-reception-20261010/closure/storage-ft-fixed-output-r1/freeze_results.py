"""Create-only local evidence index; no engine execution or external I/O."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B100 = HERE.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(B100)), 'bytes': len(raw), 'sha256': sha(raw)}


def create(name, value):
    with (HERE / name).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, allow_nan=False)
        stream.write('\n')


def main():
    for name in ('RESULT.json', 'FIXED_INPUT_FACTS.json', 'MANIFEST.json'):
        assert not (HERE / name).exists(), 'frozen output already exists'
    for receipt_name, prefix in (
        ('ENGINE_SOURCE_RECEIPT.json', HERE / 'sources/engine'),
        ('WORKER_SOURCE_RECEIPT.json', HERE / 'sources/worker'),
    ):
        receipt = json.loads((HERE / receipt_name).read_bytes())
        for item in receipt['files']:
            actual = identity(prefix / item['path'])
            assert (actual['sha256'], actual['bytes']) == (item['sha256'], item['bytes'])
    tests = json.loads((HERE / 'TEST_RESULT.json').read_bytes())
    candidate = identity(HERE / 'candidate/fixed_export.py')
    assert tests['passed'] and tests['tests_run'] == 15
    assert candidate['sha256'] == tests['source_sha256']
    parent = B100 / 'research-parent-context-candidate'
    package = parent / 'fixture-package/11_packages'
    task_path = package / 'research_programs/fixture-throttle12-parent-improvement/trial.task.json'
    artifact = package / 'research_artifacts/qf_research_artifact_fixture-throttle12-parent-improvement-trial_v1'
    task = json.loads(task_path.read_bytes())
    manifest = json.loads(artifact.with_suffix('.json').read_bytes())
    components = [{key: item[key] for key in ('component', 'row_count', 'byte_size', 'sha256')}
                  for item in manifest['components']]
    strategy = task['params']['strategy_file_content'].encode('utf-8')
    assert len(strategy) == 10714
    assert sha(strategy) == 'f333d4adba61dab8b8a3572ad988d4049e9adbe2e58268eb03bf1dedda986b89'
    inputs = [task_path, artifact.with_suffix('.json'), artifact.with_suffix('.zip'),
              parent / 'inputs/market-manifest.json', parent / 'inputs/market-bundle.zip',
              parent / 'inputs/execution-contract.json']
    dependencies = sorted((B100 / 'storage-managed-sampling-candidate/runtime/qf_d_storage').glob('*.py'))
    source_refs = [identity(path) for path in inputs + dependencies]
    source_refs.append(identity(B100 / 'storage-managed-sampling-candidate/base/local_worker_client.py'))
    frozen_predecessors = [identity(B100 / name / 'MANIFEST.json') for name in
                           ('storage-managed-sampling-r2', 'storage-dio-artifact-name-r1')]
    assert [item['sha256'] for item in frozen_predecessors] == [
        '0840c4026d77ff95e180b9b547773931041af132c82d95b92414eb22314c261c',
        '54019affd9a1a432e31785c9d4351ca57cae04edbb028756642fe9012f53cf35']
    limits = {'archive': 32 * 1024**2, 'metadata': 1024**2, 'latest': 4096,
              'intent': 4096, 'result': 4096}
    create('FIXED_INPUT_FACTS.json', {
        'task_identity_kind': 'EXISTING_FIXTURE_NOT_NEW_ALLOCATION',
        'task_id': task['task_id'], 'components': components,
        'component_data_bytes': sum(item['byte_size'] for item in components),
        'strategy_bytes': len(strategy), 'strategy_sha256': sha(strategy),
        'references_not_copies': source_refs, 'unchanged_predecessors': frozen_predecessors,
        'whole_input_allocated_bound': None})
    create('RESULT.json', {
        'status': 'PARTIAL_EXPORT_BOUND_IMPLEMENTED_NOT_ADOPTED',
        'author_thread_id': '01a11fe6-f320-7201-a0bc-0c8488badc91',
        'frozen_at': datetime.now(timezone.utc).isoformat(), 'candidate': candidate,
        'persistent_file_limits_bytes': limits, 'file_count': len(limits),
        'logical_file_data_bound': sum(limits.values()),
        'allocated_file_data_formula': 'sum(ceil(file_limit / actual_allocation_unit) * actual_allocation_unit)',
        'illustrative_allocation_unit_not_observed': 4096,
        'illustrative_rounded_file_data': sum((n + 4095) // 4096 * 4096 for n in limits.values()),
        'directory_metadata_bound': None, 'whole_task_allocated_bound': None,
        'native_codec_qualification': False, 'Windows_execution': False,
        'tests': tests, 'original_functions': [
            'freqtrade.optimize.optimize_reports.bt_storage.store_backtest_results',
            'freqtrade.optimize.optimize_reports.bt_storage._generate_filename',
            'freqtrade.misc.dump_json_to_file',
            'freqtrade.optimize.backtest_caching.get_backtest_metadata_filename'],
        'hook': 'FixedExport(...); install(backtesting, storage, boundary)',
        'original_parent_carrier_implemented': False,
        'failure': {'create_only': True, 'partial_files_retained': True,
                    'automatic_retry': False, 'risk_released': False,
                    'complete_in_memory_result_preserved_on_overflow': False},
        'production_writes': 0, 'Provider_calls': 0, 'engine_runs': 0,
        'SSH': 'READ_ONLY_PUBLIC_SOURCE_ONLY', 'new_task_created': False,
        'budget_admission': False, 'research_grant': False, 'independent_acceptance': False})
    files = [identity(path) for path in sorted(HERE.rglob('*')) if path.is_file()]
    create('MANIFEST.json', {'schema': 'local_candidate_freeze_v1',
           'scope': 'fixed_BTC_1h_FT2026_8_export_boundary_only',
           'files': files, 'file_count': len(files),
           'total_bytes': sum(item['bytes'] for item in files),
           'manifest_self_excluded': True, 'deployment_authorized': False})
    print(json.dumps({'manifest': identity(HERE / 'MANIFEST.json'),
                      'result': identity(HERE / 'RESULT.json'), 'candidate': candidate}))


if __name__ == '__main__':
    main()
