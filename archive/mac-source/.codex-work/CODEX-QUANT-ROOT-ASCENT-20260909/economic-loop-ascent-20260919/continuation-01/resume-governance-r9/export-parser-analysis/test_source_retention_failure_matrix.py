"""Synthetic failure preservation through actual capture and conformance bodies.

No Worker construction, engine execution, network, or actual archive replay.
Existing candidates and test receipts are read-only inputs.
"""
import json
from pathlib import Path
import sys
import tempfile
import zipfile
from unittest.mock import patch

sys.dont_write_bytecode = True
from test_export_diagnostics import HERE, STAGE, BASELINE, STRATEGY, sha, parse_segment
from test_source_capture import CANDIDATE, load_module, methods, native_ok


def main():
    paths = [Path(__file__).resolve(), HERE / 'test_export_diagnostics.py',
             HERE / 'test_source_capture.py', BASELINE, HERE / 'HANDOFF.json',
             HERE / 'results.json', HERE / 'source-capture-results.json',
             CANDIDATE / 'local_worker_client.py', CANDIDATE / 'qf_native_execution_artifact.py',
             STAGE / 'qf_native_execution_artifact.py', STAGE / 'qf_research_cashflow.py',
             STAGE / 'qf_native_execution_contract.py']
    pins = {str(path): sha(path.read_bytes()) for path in paths}
    frozen = json.loads((HERE / 'HANDOFF.json').read_bytes())
    for item in frozen['files_changed']:
        if sha(Path(item['path']).read_bytes()) != item['sha256']:
            raise ValueError('prior_handoff_changed:' + item['path'])
    native = load_module(CANDIDATE / 'qf_native_execution_artifact.py', 'matrix_native_artifact')
    records = []
    def check(condition, case):
        if not condition:
            raise AssertionError(case)
        records.append({'case': case, 'passed': True})
    cases = [
        ('tiny_number', 'numeric_bound_exceeded', b'{"diagnostic":1e-40}'),
        ('large_number', 'numeric_bound_exceeded', b'{"diagnostic":1e25}'),
        ('duplicate_key', 'duplicate_json_key', b'{"strategy":{},"strategy":{}}'),
        ('invalid_json', 'invalid_json', b'{'),
        ('invalid_utf8', 'invalid_json', b'{"diagnostic":"\xff"}'),
        ('nan', 'nonfinite_number', b'{"diagnostic":NaN}'),
        ('infinity', 'nonfinite_number', b'{"diagnostic":Infinity}'),
        ('object', 'object_limit', json.dumps({str(i): i for i in range(513)}).encode()),
        ('collection', 'collection_limit', json.dumps({'diagnostic': [0] * 10001}).encode()),
        ('string', 'value_limit', json.dumps({'diagnostic': 'x' * 4097}).encode()),
        ('key', 'invalid_text', b'{"bad\\nkey":0}'),
        ('depth', 'structure_limit', b'{"diagnostic":' + b'[' * 26 + b'0' + b']' * 26 + b'}'),
    ]
    with tempfile.TemporaryDirectory(prefix='failure-matrix-', dir=HERE) as temporary:
        root = Path(temporary)
        path = root / 'backtest-result-2026-09-20_05-26-30.zip'
        worker = methods(CANDIDATE / 'local_worker_client.py')
        task_id = 'synthetic-failure-matrix-only'
        worker._runtime_instance_id = 'fixture-generation'
        worker._current_claim_context = dict(task_id=task_id, claim_id='fixture-claim',
                                            worker_generation='fixture-generation', lease_token='fixture-lease')
        worker.config = {'current_task': task_id}
        worker.evidence_dir = root / 'evidence'
        worker.evidence_dir.mkdir()
        uploads = []
        def upload(tid, filename, evidence_type):
            uploads.append((tid, evidence_type, Path(filename).read_bytes()))
            return {'status': 'stored', 'evidence_id': 'synthetic:local-only'}
        worker.upload_evidence = upload
        audit = b'{"schema_version":"freqtrade_offline_metadata_runtime_audit_v1"}'
        backtest = {'started_at': '2026-09-20T05:26:22+00:00',
                    'finished_at': '2026-09-20T05:26:31+00:00'}
        embedded = b'# inert synthetic source, never executed\n'
        with patch.dict(sys.modules, {'qf_native_execution_artifact': native}):
            for name, code, stats in cases:
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr(path.stem + '.json', stats)
                    archive.writestr(path.stem + '_' + STRATEGY + '.py', embedded)
                path.with_suffix('.meta.json').write_bytes(b'{}')
                before = path.read_bytes()
                parsed = parse_segment(CANDIDATE / 'local_worker_client.py', worker, path, root)
                check(parsed['parse_error'] == 'native_export_parse_failed'
                      and parsed['native_parse_diagnostic']['code'] == code
                      and parsed['native_parse_diagnostic']['stage'] == 'parse_export_json'
                      and parsed['native_snapshot']['stats'] == stats,
                      name + ':capture_survives_exact_strict_error')
                structured = parsed['structured']
                check(structured['trade_cashflow_evidence']['status'] == 'INVALID'
                      and structured['trade_cashflow_evidence']['complete'] is False,
                      name + ':cashflow_not_upgraded')
                count = len(uploads)
                result = worker._native_execution_conformance(
                    task_id, {}, parsed['native_snapshot'], audit, structured, backtest)
                check(len(uploads) == count + 1 and result['source_capsule_receipt_present'] is True
                      and result['parse_diagnostic']['code'] == code
                      and result['parse_diagnostic']['stage'] == 'recompute_native_execution'
                      and result['source_error'] == 'native_execution_check_failed'
                      and 'report' not in result and not native_ok(result),
                      name + ':retained_receipt_cannot_satisfy_native_success')
                source, parts = native.read_capsule(uploads[-1][2])
                check(uploads[-1][:2] == (task_id, native.ARCHIVE_TYPE)
                      and parts['stats.json'] == stats and parts['strategy.py'] == embedded
                      and parts['export_metadata.json'] == b'{}' and parts['runtime_audit.json'] == audit
                      and source['worker_observed_native_zip_sha256'] == sha(before)
                      and path.read_bytes() == before,
                      name + ':exact_original_bytes_retained_without_mutation')
    check(all(sha(Path(path).read_bytes()) == digest for path, digest in pins.items()),
          'all_existing_candidates_receipts_and_source_inputs_unchanged')
    result = {
        'classification': 'SYNTHETIC_STRICT_FAILURE_RETENTION_MATRIX_NOT_ACTUAL_ROOT_REPLAY',
        'passed': True, 'test_count': len(records), 'fixture_count': len(cases),
        'testresults': records,
        'input_pins': [{'path': path, 'sha256': digest} for path, digest in sorted(pins.items())],
        'candidate_code_changes': False, 'strict_limits_changed': False,
        'actual_archive_available': False, 'actual_error_code': None,
        'uploads': 'local test doubles only', 'economic_runs': 0, 'model_calls': 0,
        'production_changes': 0, 'acceptance': False,
    }
    target = HERE / 'source-retention-matrix-results.json'
    if target.is_symlink():
        raise ValueError('output_symlink')
    target.write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'passed': True, 'test_count': len(records), 'fixture_count': len(cases),
                      'results_sha256': sha(target.read_bytes())}, indent=2))


if __name__ == '__main__':
    main()
