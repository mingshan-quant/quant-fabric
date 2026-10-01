"""Seal this local transport candidate and its synthetic test result only."""
import datetime
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    base = HERE / 'source/worker_transport_mux.py'
    candidate = HERE / 'candidate/worker_transport_mux.py'
    if sha(base) != '290d41cc4df55938993d487e9715a04de53cc8817e21b7a81d79954070a42d55':
        raise RuntimeError('CAS base drift')
    if sha(candidate) != 'e8b79a1156fe8ba66f8881ff8179d3a8778b0b471861e278f397a9025324c7ce':
        raise RuntimeError('candidate drift')
    patch = HERE / 'candidate/worker_transport_mux.patch'
    patch.write_text(''.join(difflib.unified_diff(base.read_text().splitlines(True),
        candidate.read_text().splitlines(True), fromfile='a/worker_transport_mux.py',
        tofile='b/worker_transport_mux.py')))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    command = [sys.executable, '-B', str(HERE / 'test_mux_cleanup.py')]
    run = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=30)
    log = HERE / ('tests-' + stamp + '.log')
    log.write_text(run.stdout + run.stderr)
    files = [base, candidate, patch, HERE / 'REPORT.md', HERE / 'collect.py',
             HERE / 'test_mux_cleanup.py', HERE / 'verify.py', log, *sorted(HERE.glob('snapshot-*.json'))]
    receipt = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'test_command': command, 'test_exit_code': run.returncode,
               'status': 'LOCAL_TESTS_PASS_NOT_DEPLOYED' if run.returncode == 0 else 'LOCAL_TESTS_FAILED',
               'production_writes': False, 'formal_acceptance': False,
               'original_timeout_root_established': False,
               'supersedes_preliminary_receipt': 'HANDOFF-20260909T102922Z.json',
               'files': {str(p.relative_to(HERE)): {'sha256': sha(p), 'bytes': p.stat().st_size} for p in files}}
    target = HERE / ('HANDOFF-' + stamp + '.json')
    target.write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'receipt': str(target), 'receipt_sha256': sha(target),
                      'status': receipt['status'], 'test_log': str(log)}, indent=2))
    return run.returncode


if __name__ == '__main__':
    raise SystemExit(main())
