"""Verify exact frozen126 locally; append a successor handoff, never publish."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PUB = HERE.parents[1]
OLD_DELIVERY_SHA = '2e6520906a57eef3bdf7f083f0680c51653cb8d43ff5632cdf1aeb029fdad517'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory():
    return {str(p.relative_to(HERE)): sha(p.read_bytes())
            for p in sorted((HERE / 'stage-v126').rglob('*')) if p.is_file()}


def entry(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(PUB)), 'bytes': len(raw), 'sha256': sha(raw)}


if __name__ == '__main__':
    assert sha((HERE / 'delivery-v126.json').read_bytes()) == OLD_DELIVERY_SHA
    from predecessor_integrity import snapshot
    predecessor = json.loads((HERE / 'predecessor-integrity.before.json').read_bytes())
    assert all(snapshot().get(name) == digest for name, digest in predecessor.items())
    before = inventory()
    started = datetime.now(timezone.utc).isoformat()
    run_dir = HERE / 'exact-tests' / started.replace(':', '').replace('+', '_')
    run_dir.mkdir(parents=True, exist_ok=False)
    runs = []
    commands = [
        [sys.executable, '-B', 'publish_worker_v126.py', '--action', 'validate-stage', '--stage', str(HERE / 'stage-v126')],
        [sys.executable, '-B', 'test_frozen126.py'],
    ]
    for index, command in enumerate(commands):
        result = subprocess.run(command, cwd=HERE, capture_output=True, timeout=150,
                                env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        stdout = run_dir / f'{index}.stdout.txt'
        stderr = run_dir / f'{index}.stderr.txt'
        stdout.write_bytes(result.stdout)
        stderr.write_bytes(result.stderr)
        runs.append({'command': command, 'exit_code': result.returncode,
                     'stdout': entry(stdout), 'stderr': entry(stderr)})
        print(result.stdout.decode(errors='replace'))
        print(result.stderr.decode(errors='replace'))
    receipt = {'schema_version': 'worker126_exact_stage_local_tests_v1', 'started_at': started,
               'finished_at': datetime.now(timezone.utc).isoformat(), 'runs': runs,
               'passed': all(r['exit_code'] == 0 for r in runs),
               'stage_unchanged': inventory() == before,
               'predecessor_files_unchanged': all(snapshot().get(name) == digest for name, digest in predecessor.items()),
               'prior_delivery_unchanged': sha((HERE / 'delivery-v126.json').read_bytes()) == OLD_DELIVERY_SHA,
               'production_writes': 0, 'dispatch': False, 'model_calls': 0,
               'native_windows_execution': False, 'independent_acceptance': False}
    receipt_path = run_dir / 'receipt.json'
    receipt_path.write_text(json.dumps(receipt, indent=2) + '\n')
    if not receipt['passed'] or not receipt['stage_unchanged'] or not receipt['prior_delivery_unchanged'] or not receipt['predecessor_files_unchanged']:
        print(json.dumps({'status': 'TEST_FAILURE_RECORDED', 'receipt': str(receipt_path)}))
        raise SystemExit(1)
    manifest = {'schema_version': 'worker126_staged_successor_delivery_v1',
                'status': 'FROZEN126_STAGE_TESTED_READY_FOR_MAIN_DRYRUN',
                'supersedes_scope': 'new126 staging; frozen125 predecessor and pre-receipt126 delivery retained',
                'prior_delivery': entry(HERE / 'delivery-v126.json'),
                'tests': entry(receipt_path), 'preparation': entry(HERE / 'preparation-receipt.json'),
                'publisher': entry(HERE / 'publish_worker_v126.py'),
                'support': [entry(HERE/n) for n in ('prepare_v126.py','test_adapter.py','tests.json','test_frozen126.py','base-readonly.json','predecessor-integrity.before.json','predecessor-integrity.after.json','API.md','candidate-custody/RECEIPT.json','candidate-custody/manifest.json','candidate-custody/worker126-closure-proof.json','candidate-custody/closure-test-results.json')],
                'stage': [entry(HERE / relative) for relative in before],
                'runtime_transport_proved': False, 'intended_scope': 'MODEL_TRANSPORT_REPAIR_PROOF_PENDING',
                'production_writes': 0, 'dispatch': False, 'independent_acceptance': False,
                'next_consumer': 'Main under-lock native dryrun, publication and repair verification; no new task writer'}
    raw = (json.dumps(manifest, sort_keys=True, indent=2) + '\n').encode()
    destination = HERE / 'delivery-staged-v126.json'
    with destination.open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'delivery': str(destination), 'sha256': sha(raw), 'publisher': manifest['publisher'],
                      'preparation': json.loads((HERE / 'preparation-receipt.json').read_bytes())}))
