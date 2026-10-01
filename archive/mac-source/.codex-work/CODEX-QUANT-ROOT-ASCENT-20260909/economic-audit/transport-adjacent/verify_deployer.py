"""Local tests and append-only deployment handoff receipt. Never applies."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    outcomes = []
    files = [HERE / n for n in ('deploy.py', 'collect.py', 'candidate/worker_transport_mux.py',
             'source/worker_transport_mux.py', 'test_deploy.py', 'test_mux_cleanup.py',
             'DEPLOYMENT.md', 'verify_deployer.py', 'hub-deployer-check-20260909T104456Z.json')]
    for name in ('test_deploy.py', 'test_mux_cleanup.py'):
        command = [sys.executable, '-B', str(HERE / name)]
        result = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=30)
        log = HERE / (name[:-3] + '-' + stamp + '.log')
        log.write_text(result.stdout + result.stderr)
        files.append(log)
        outcomes.append({'command': command, 'exit_code': result.returncode, 'log': log.name})
    receipt = {'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'status': 'READY_NOT_APPLIED' if all(r['exit_code'] == 0 for r in outcomes) else 'TESTS_FAILED',
               'production_writes': False, 'production_restarts': 0, 'original_read_timeout_fixed': False,
               'test_results': outcomes,
               'files': {str(p.relative_to(HERE)): {'sha256': sha(p), 'bytes': p.stat().st_size} for p in files}}
    path = HERE / ('DEPLOYER-HANDOFF-' + stamp + '.json')
    path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'path': str(path), 'sha256': sha(path), 'status': receipt['status'],
                      'deploy_sha256': sha(HERE / 'deploy.py')}, indent=2))
    return 0 if receipt['status'] == 'READY_NOT_APPLIED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
