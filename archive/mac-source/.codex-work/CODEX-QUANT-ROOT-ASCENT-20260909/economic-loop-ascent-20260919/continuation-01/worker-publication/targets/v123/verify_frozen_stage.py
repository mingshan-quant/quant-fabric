"""Verify exact frozen123 locally; append a successor handoff, never publish."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PUB = HERE.parents[1]
OLD_DELIVERY_SHA = '698e111af3a00f9bab50255ad508f61082e7a8de4d27235d589c48ed3e5acfaf'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory():
    return {str(p.relative_to(HERE)): sha(p.read_bytes())
            for p in sorted((HERE / 'stage-v123').rglob('*')) if p.is_file()}


def entry(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(PUB)), 'bytes': len(raw), 'sha256': sha(raw)}


if __name__ == '__main__':
    assert sha((PUB / 'delivery-v123.json').read_bytes()) == OLD_DELIVERY_SHA
    before = inventory()
    started = datetime.now(timezone.utc).isoformat()
    run_dir = HERE / 'exact-tests' / started.replace(':', '').replace('+', '_')
    run_dir.mkdir(parents=True, exist_ok=False)
    runs = []
    commands = [
        [sys.executable, '-B', 'publish_worker_v123.py', '--action', 'validate-stage', '--stage', str(HERE / 'stage-v123')],
        [sys.executable, '-B', 'test_frozen123.py'],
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
    receipt = {'schema_version': 'worker123_exact_stage_local_tests_v1', 'started_at': started,
               'finished_at': datetime.now(timezone.utc).isoformat(), 'runs': runs,
               'passed': all(r['exit_code'] == 0 for r in runs),
               'stage_unchanged': inventory() == before,
               'prior_delivery_unchanged': sha((PUB / 'delivery-v123.json').read_bytes()) == OLD_DELIVERY_SHA,
               'production_writes': 0, 'dispatch': False, 'model_calls': 0,
               'native_windows_execution': False, 'independent_acceptance': False}
    receipt_path = run_dir / 'receipt.json'
    receipt_path.write_text(json.dumps(receipt, indent=2) + '\n')
    if not receipt['passed'] or not receipt['stage_unchanged'] or not receipt['prior_delivery_unchanged']:
        print(json.dumps({'status': 'TEST_FAILURE_RECORDED', 'receipt': str(receipt_path)}))
        raise SystemExit(1)
    manifest = {'schema_version': 'worker123_staged_successor_delivery_v1',
                'status': 'FROZEN123_STAGE_TESTED_READY_FOR_MAIN_DRYRUN',
                'supersedes_scope': 'previous pre-receipt readiness only; prior delivery retained',
                'prior_delivery': entry(PUB / 'delivery-v123.json'),
                'tests': entry(receipt_path), 'preparation': entry(HERE / 'preparation-receipt.json'),
                'publisher': entry(HERE / 'publish_worker_v123.py'),
                'stage': [entry(HERE / relative) for relative in before],
                'model_execution_permitted': False, 'launcher_fix_claimed': False,
                'production_writes': 0, 'dispatch': False, 'independent_acceptance': False,
                'next_consumer': 'Main under-lock native dryrun, publication and diagnostic; no new task writer'}
    raw = (json.dumps(manifest, sort_keys=True, indent=2) + '\n').encode()
    destination = HERE / 'delivery-staged-v123.json'
    with destination.open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'delivery': str(destination), 'sha256': sha(raw), 'publisher': manifest['publisher'],
                      'preparation': json.loads((HERE / 'preparation-receipt.json').read_bytes())}))
