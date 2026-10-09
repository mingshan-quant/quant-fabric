"""Freeze current tested local carrier, without executing engine or tests again."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B100 = HERE.parent


def row(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(B100)), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def create(name, value):
    with (HERE / name).open('x') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True); stream.write('\n')


def main():
    assert not (HERE / 'RESULT.json').exists() and not (HERE / 'MANIFEST.json').exists()
    result = json.loads((HERE / 'TEST_RESULT.json').read_bytes())
    assert result['passed'] and result['tests_run'] == 16
    assert row(HERE / 'runtime/qf_ft_fixed_carrier.py')['sha256'] == result['source_sha256']
    assert row(HERE / 'runtime/qf_freqtrade_offline_launcher.py')['sha256'] == result['launcher_sha256']
    assert row(HERE / 'test_carrier.py')['sha256'] == result['test_sha256']
    predecessors = {
        'storage-ft-fixed-output-r1': '01479a5313500592bcd46a00cddcd67a94e4140427840213d7bd2e9455788b83',
        'storage-dio-artifact-name-r1': '54019affd9a1a432e31785c9d4351ca57cae04edbb028756642fe9012f53cf35',
        'storage-managed-sampling-r2': '0840c4026d77ff95e180b9b547773931041af132c82d95b92414eb22314c261c'}
    inherited = []
    for name, expected in predecessors.items():
        identity = row(B100 / name / 'MANIFEST.json')
        assert identity['sha256'] == expected
        inherited.append(identity)
    spec = importlib.util.spec_from_file_location('build_overlay', HERE / 'build_overlay.py')
    build = importlib.util.module_from_spec(spec); spec.loader.exec_module(build)
    raw = (B100 / 'storage-managed-sampling-candidate/base/local_worker_client.py').read_bytes()
    patched = build.patched_worker(raw)
    assert hashlib.sha256(patched).hexdigest() == json.loads((HERE / 'BUILD_REFERENCES.json').read_bytes())[-1]['patched_in_memory_sha256']
    create('RESULT.json', {
        'status': 'IMPLEMENTED_CANDIDATE_PENDING_INDEPENDENT_REVIEW_NOT_ADOPTED',
        'author_thread_id': '01a11fe6-f320-7201-a0bc-0c8488badc91',
        'frozen_at': datetime.now(timezone.utc).isoformat(), 'tests': result,
        'runtime_and_callsite': [row(p) for p in sorted((HERE / 'runtime').glob('*.py'))] + [row(HERE / 'PARENT_CALLSITE.patch')],
        'inherited_manifests_unchanged': inherited,
        'sampler_or_USN_delta': False, 'sampling_R2_loaded_in_fixtures': True,
        'parent_checkpoint': 'ORIGINAL_DIO_STARTED_RECORD_ONLY',
        'new_task_boolean_authority': False, 'new_global_ledger': False,
        'same_task_different_root_reissue': False, 'automatic_retry': False,
        'recovery': 'PRESERVE_STARTED_CARRIER_CHILD_MARKER_PENDING_AND_PARTIALS_NO_REFUND',
        'carrier_max_bytes': 128 * 1024, 'config_read_max_bytes': 64 * 1024,
        'old_export_group_bytes_unchanged': 34615296,
        'carrier_group_included_in_old_export_group': False,
        'whole_task_allocated_bound': None, 'actual_task_allocation': None,
        'Windows_qualification': False, 'native_FT_engine_qualification': False,
        'Provider_calls': 0, 'Hub_calls': 0, 'production_writes': 0,
        'source_acceptance': False, 'research_grant': False, 'admission_allowed': False})
    files = [row(p) for p in sorted(HERE.rglob('*')) if p.is_file()]
    create('MANIFEST.json', {'schema': 'local_candidate_freeze_v1',
        'scope': 'fixed_BTC_1h_FT2026_8_original_DIO_parent_child_carrier',
        'files': files, 'file_count': len(files), 'total_bytes': sum(r['bytes'] for r in files),
        'manifest_self_excluded': True, 'deployment_authorized': False})
    print(json.dumps({'manifest': row(HERE / 'MANIFEST.json'), 'result': row(HERE / 'RESULT.json'),
                      'carrier': row(HERE / 'runtime/qf_ft_fixed_carrier.py'),
                      'file_count': len(files), 'total_bytes': sum(r['bytes'] for r in files)}))


if __name__ == '__main__':
    main()
