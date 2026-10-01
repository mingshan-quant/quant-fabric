"""Append one corrected-suite receipt after a concurrent dependency revision."""
import contextlib
import datetime
import io
import json
import runpy
import sys
from unittest.mock import patch

import verify_fixture_overlay as custody


def main():
    frozen = custody.frozen_custody()
    parent = custody.B/'fixture-correction-receipt.json'
    previous = json.loads(parent.read_bytes())
    paths = [custody.Path(d['path']) for d in previous['tested_dependencies']]
    before = [custody.artifact(p) for p in paths]
    timestamp = datetime.datetime.now(datetime.timezone.utc)
    output = custody.B/('recheck-'+timestamp.strftime('%Y%m%dT%H%M%S%fZ'))
    output.mkdir()
    loaded = runpy.run_path(str(custody.FROZEN/'verify_successor.py'), run_name='final_report_readonly_tests')
    run = loaded['tests']
    captured = {}
    run.__globals__['save'] = lambda ignored, data: captured.update(data)
    sys.path.insert(0, str(custody.FROZEN))
    import test_paired_report as paired
    sys.path.insert(0, str(custody.B))
    import recovery_fixture_overlay as overlay
    code = 0
    with patch.object(paired.PairedReportTests, custody.TARGET, getattr(overlay, custody.TARGET)), contextlib.redirect_stdout(io.StringIO()):
        try:
            run()
        except SystemExit as exc:
            code = int(exc.code)
    captured['exit_code'] = code
    raw = (json.dumps(captured, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()
    with (output/'tests-result.json').open('xb') as stream:
        stream.write(raw)
    after = [custody.artifact(p) for p in paths]
    stable = before == after
    intact = custody.frozen_custody() == frozen
    passed = code == 0 and captured['run'] == 120 and captured['errors'] == captured['failures'] == 0
    receipt = {'schema': 'report_final_dependency_recheck_v1', 'at': timestamp.isoformat(),
        'status': 'READY_FOR_MAIN_INTEGRATION' if passed and stable and intact else 'RECHECK_NOT_READY',
        'parent_correction_receipt': custody.artifact(parent), 'tests': custody.artifact(output/'tests-result.json'),
        'overlay': custody.artifact(custody.B/'recovery_fixture_overlay.py'),
        'runner': custody.artifact(custody.B/'recheck_final.py'), 'test_count': captured['run'],
        'failures': captured['failures'], 'errors': captured['errors'],
        'tested_dependencies': before, 'dependencies_stable_through_run': stable, 'frozen_packages_unchanged': intact,
        'dependency_deltas_from_correction': [{'path': a['path'], 'prior': old['sha256'], 'current': a['sha256']}
            for a, old in zip(before, previous['tested_dependencies']) if a['sha256'] != old['sha256']],
        'production_changes': [], 'economic_attempts': 0, 'independent_acceptance': False,
        'actual_worker_cli_recovery_rerun': False,
        'consumer_for_this_receipt': 'MAIN_SINGLE_CAS_INTEGRATION_FINAL_HASH_REVIEW'}
    with (output/'receipt.json').open('xb') as stream:
        stream.write((json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode())
    print(json.dumps({'status': receipt['status'], 'tests': captured['run'],
        'receipt': custody.artifact(output/'receipt.json'), 'deltas': receipt['dependency_deltas_from_correction']}, indent=2))
    if not passed or not stable or not intact:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
