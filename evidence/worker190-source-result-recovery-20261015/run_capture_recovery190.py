"""Single read-only recovery capture using the unchanged original bounded runner."""
import argparse
import json
import os
from pathlib import Path
import sys
CALLER = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release190-source-carrier-r7-r6/main-transport-r1/caller-source190-actual-r1')
sys.path.insert(0, str(CALLER))
import support190 as s
ROOT = Path(__file__).resolve().parent
HUB = CALLER / 'capture-repair-r1'
RUNNER_SHA = 'de957d1369a509364e08576712ae841fe6f15d84764f10cdd376b1b4b91ab1e2'
PROGRESS = {'runner_invoked': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-sha256', required=True)
    args = parser.parse_args()
    s.need(ROOT == HUB and CALLER == s.HUB and Path(sys.executable).resolve() == s.PYTHON.resolve()
        and os.environ.get('QF_ROOT') in (None, '', str(s.ROOT)), 'fixed_Main_recovery_capture_runtime')
    contract = json.loads(s.read(ROOT / 'CONTRACT.json', 131072))
    pins = {r['path']: r['sha256'] for r in contract['files']}
    capture = s.load(ROOT / 'capture_recovery190.py', pins['capture_recovery190.py'])
    capture.reviewed(args.review_sha256)
    runner = s.load(CALLER / 'run_worker190.py', RUNNER_SHA)
    # Original180s/2MiB runner permits a30s readonly capture; own5s reap and O_EXCL/fsync unchanged.
    argv = [str(s.PYTHON), '-B', str(ROOT / 'capture_recovery190.py'),
        '--review-sha256', args.review_sha256]
    os.umask(0o077)
    logs = ROOT / 'runlogs'
    logs.mkdir(mode=0o700, exist_ok=True)
    s.need(not logs.is_symlink() and logs.resolve() == logs, 'plain_recovery_runlogs')
    PROGRESS['runner_invoked'] = True
    result = runner.run(argv, logs / 'capture-recovery-1', 30)
    print(json.dumps(result))
    return 0 if result['state'] == 'CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION' else 2


if __name__ == '__main__':
    try:
        status = main()
    except Exception as exc:
        name = type(exc).__name__
        text = str(exc).encode('utf-8', errors='replace')
        print(json.dumps(dict(schema='bounded_capture_recovery_launch_refusal_v1',
            stage='SUPERVISOR_RUN_OR_RETURN' if PROGRESS['runner_invoked'] else 'SUPERVISOR_PRELAUNCH', exception_class=name if name in {
                'ValueError','OSError','FileNotFoundError','PermissionError','KeyError','TypeError'} else 'OTHER',
            fixed_code='PRELAUNCH_REFUSAL_HASH_ONLY', error_bytes=len(text), error_sha256=s.sha(text),
            raw_error_exported=False, child_or_capture_started=None if PROGRESS['runner_invoked'] else False, automatic_retry=False)))
        status = 2
    raise SystemExit(status)
