#!/usr/bin/env python3
"""One-shot local release verification; never reads or writes a Hub."""
from datetime import datetime, timezone
import difflib
import hashlib
import importlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[5]
GUARD = MISSION/'research/task-execution-pin-guard'


def digest(path):
    assert path.is_file() and not path.is_symlink(), str(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preserved():
    result = {}
    for stage, pin in [('followup-v3', '20f52893c7cbd0a7c32054b3167b5ca71d42f0adddc560ba6ad0e5eecc946bc3'),
                       ('followup-v4', '6429ce11c766f807a9251f7fdfe501a3b20bee6b31221a5396262bb6ede505a1')]:
        base = HERE.parent/stage
        seal = base/'FILES_SHA256.json'
        assert digest(seal) == pin
        rows = json.loads(seal.read_text())['files']
        for row in rows:
            assert digest(base/row['path']) == row['sha256'], row['path']
        result[stage] = {'seal_sha256': pin, 'files_verified_unchanged': len(rows)}
    receipt = GUARD/'FINAL_RECEIPT.json'
    assert digest(receipt) == '1a0983bdf785a7825d6e1af560796ca194e12a35928eae714298fa8467bc4a9f'
    for name, expected in json.loads(receipt.read_text())['files'].items():
        assert digest(GUARD/name) == expected, name
    result['guard_stage_receipt_sha256'] = digest(receipt)
    return result


def emit(name, value):
    with (HERE/name).open('x') as stream:
        stream.write(json.dumps(value, sort_keys=True, indent=2)+'\n')


def main():
    assert not (HERE/'FILES_SHA256.json').exists(), 'FROZEN_RELEASE_NO_RESEAL'
    before = preserved()
    pins = json.loads((HERE/'MODULE_PINS.json').read_text())
    seven = MISSION/'research/v7-activation-pins.json'
    assert len(pins) == 9 and all(pins[k] == v for k, v in json.loads(seven.read_text()).items())
    for name in ('v8_canonical_kernel.py', 'capacity_guard.py'):
        assert digest(HERE.parent/'followup-v4/inputs/10_scripts'/name) == pins[name]
    stream = io.StringIO()
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name)
                               for name in ('test_transactions', 'test_v5', 'test_native_guard'))
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    print(stream.getvalue(), end='')
    assert result.wasSuccessful() and result.testsRun == 58 and not result.expectedFailures
    help_result = subprocess.run([sys.executable, '-B', str(HERE/'enable_v7.py'), '--help'],
                                 capture_output=True, text=True, timeout=10, check=True)
    assert '--register-wait' in help_result.stdout
    assert preserved() == before
    assert not any(p.is_dir() for p in HERE.iterdir()), 'test_scratch_not_cleaned'
    input_paths = [GUARD/'candidate_main.py', GUARD/'FINAL_RECEIPT.json', GUARD/'test_guard.py',
                   GUARD/'SINGER_INTERFACE.md', seven, HERE.parent/'followup-v4/NATIVE_PROBE.json',
                   HERE.parent/'followup-v4/TEST_RESULTS.json']
    emit('RELEASE_INPUTS.json', {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'preserved': before,
        'inputs': [{'path': str(p.relative_to(MISSION)), 'sha256': digest(p)} for p in input_paths],
        'api_source_sha256': digest(GUARD/'candidate_main.py'),
        'module_pins_sha256': digest(HERE/'MODULE_PINS.json'),
        'service_identity': 'MAIN_EXTERNAL_DEPLOYMENT_RECEIPT_REQUIRED_NOT_OBSERVED_HERE'})
    emit('TEST_RESULTS.json', {'timestamp': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
        'passed': True, 'failures': len(result.failures), 'errors': len(result.errors),
        'expected_failures_in_v5': len(result.expectedFailures), 'v4_historical_failure_preserved': True,
        'test_names_and_output': stream.getvalue(), 'cli_help_pass': True,
        'native_guard_proofs': importlib.import_module('test_native_guard').PROOFS,
        'hub_writes': 0, 'real_claims': 0, 'live_worker_readiness_asserted': False,
        'source_guard_not_running_process_proof': True, 'independent_acceptance': False})
    old = (HERE.parent/'followup-v4/enable_v7.py').read_text()
    new = (HERE/'enable_v7.py').read_text()
    with (HERE/'V4_TO_V5.patch').open('x') as stream:
        stream.write(''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                                fromfile='followup-v4/enable_v7.py', tofile='followup-v5/enable_v7.py')))
    emit('FILES_SHA256.json', {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'status': 'BUILDER_CANDIDATE_PENDING_MAIN_DEPLOYMENT_AND_INDEPENDENT_REVIEW',
        'files': [{'path': p.name, 'bytes': p.stat().st_size, 'sha256': digest(p)}
                  for p in sorted(HERE.iterdir()) if p.is_file()], 'hub_writes': 0,
        'independent_review': 'NOT_SELF_ACCEPTED'})
    print(json.dumps({'helper_sha256': digest(HERE/'enable_v7.py'),
                      'seal_sha256': digest(HERE/'FILES_SHA256.json'), 'tests': result.testsRun}))


if __name__ == '__main__':
    main()
