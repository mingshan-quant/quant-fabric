"""Append-only reproduction and full-suite correction, preserving both freezes."""
import contextlib
import datetime
import hashlib
import io
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

B = Path(__file__).resolve().parent
FROZEN = B.parent / 'paired-successor'
N = B.parents[1]
TARGET = 'test_maintenance_recovery_keeps_original_execution_identity'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def artifact(path):
    return {'path': str(path), 'bytes': path.stat().st_size, 'sha256': sha(path)}


def save(name, value):
    with (B/name).open('xb') as stream:
        stream.write((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode())


def frozen_custody():
    out = []
    for folder, expected in ((B.parent, '4133fa1c0c0b1a59011d2b336b64e3c795a52d0b94e7eb7c485b9868c761f774'),
            (FROZEN, 'c615db01e54fb34f43610da6557f59bc2847c6efd42b5d3a37aac81a72682d0e')):
        manifest = folder/'manifest.json'
        assert sha(manifest) == expected, manifest
        objects = json.loads(manifest.read_bytes())['files']
        for f in objects:
            assert sha(folder/f['path']) == f['sha256'], f['path']
        out += [artifact(manifest), artifact(folder/'STAGED-DELIVERY.json')]
    return out


def main():
    before = frozen_custody()
    dependencies = [N/'hub-paired'/f for f in ('research_program_controller.py', 'paired_program_runtime.py',
        'paired_research_contract.py', 'test_hub_paired.py', 'test_paired_recovery_integration.py')]
    dependencies += [N/'paired/qf_paired_calibration.py', N/'worker/qf_paired_worker.py']
    dep_before = [artifact(p) for p in dependencies]
    loaded = runpy.run_path(str(FROZEN/'verify_successor.py'), run_name='report_overlay_no_frozen_write')
    original_suite = loaded['tests']
    sys.path.insert(0, str(FROZEN))
    import test_paired_report as paired
    sys.path.insert(0, str(B))
    import recovery_fixture_overlay as overlay

    def execute(name):
        captured = {}
        original_suite.__globals__['save'] = lambda ignored_name, value: captured.update(value)
        exit_code = 0
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                original_suite()
            except SystemExit as exc:
                exit_code = int(exc.code)
        captured.update(process_exit=exit_code, result_location=str(B/name))
        save(name, captured)
        return captured

    baseline = execute('original-fixture-latest-dependencies.json')
    assert baseline['run'] == 120 and baseline['errors'] == 0 and baseline['failures'] == 1, baseline
    assert 'FAIL: '+TARGET in baseline['raw_output'], 'unexpected failing test'
    with patch.object(paired.PairedReportTests, TARGET, getattr(overlay, TARGET)):
        corrected = execute('corrected-fixture-full-suite.json')
    assert corrected['run'] == 120 and corrected['errors'] == corrected['failures'] == 0, corrected
    after = frozen_custody()
    assert after == before, 'frozen package changed during tests'
    assert dep_before == [artifact(p) for p in dependencies], 'consumer changed while testing'
    receipt = {'schema': 'report_fixture_correction_receipt_v1',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'status': 'TEST_FIXTURE_CORRECTED_REPORT_PRODUCTION_UNCHANGED',
        'scope': 'LOCAL_SYNTHETIC_REPORT_INTEGRATION_WITH_REAL_HUB_CONSUMER_AND_CORE',
        'baseline': {'total': 120, 'pass': 119, 'fail': 1, 'reason': 'OLD_RECOVERY_FIXTURE_CLAIMED_NEW_EXECUTION'},
        'corrected': {'total': 120, 'pass': 120, 'fail': 0, 'additional_negative_subtests': 3},
        'replaced_test_only': TARGET, 'full_suite_not_skipped': True,
        'fixture_semantics': {'engine_started': False, 'execution_attempts': 0,
            'scope': 'original_attempt_metering_in_paired_result', 'wall_seconds': None,
            'outer_input_bytes': 'ABSENT', 'cli_input_bytes': 'ORIGINAL_PRESERVED',
            'execution_binding': 'EXACT_ALIAS_OF_ORIGINAL_EXECUTION_BINDING',
            'recovery_claim': 'SEPARATE_FROM_ORIGINAL_EXECUTION_CLAIM'},
        'new_execution_fields_rejected': ['engine_started=true', 'execution_attempts=1', 'alias_binding_mismatch'],
        'frozen_custody_before_after': after, 'tested_dependencies': dep_before,
        'production_code_changes': [], 'hub_writes': False, 'worker_dispatch': False,
        'actual_worker_recovery_test_this_run': False,
        'economic_attempts': 0, 'economic_evidence_delta': 0, 'independent_acceptance': False,
        'artifacts': [artifact(B/name) for name in ('recovery_fixture_overlay.py', 'verify_fixture_overlay.py',
            'README.md', 'original-fixture-latest-dependencies.json', 'corrected-fixture-full-suite.json')]}
    save('fixture-correction-receipt.json', receipt)
    print(json.dumps({'status': receipt['status'], 'corrected': receipt['corrected'],
        'receipt': artifact(B/'fixture-correction-receipt.json'), 'frozen_unchanged': True}, indent=2))


if __name__ == '__main__':
    main()
