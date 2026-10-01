"""Bounded independent completion of an unsigned review; no approval overrides."""
import datetime
import hashlib
import json
import os
import subprocess
from pathlib import Path

N = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
JUDGE = R / '06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912'
OUT = N / 'independent-review-completion'


def record(name, value):
    with (OUT / name).open('xb') as f:
        f.write((json.dumps(value, indent=2) + '\n').encode())
        f.flush()
        os.fsync(f.fileno())


def main():
    os.umask(0o077)
    if OUT.exists():
        raise ValueError('reconcile_existing_completion')
    old = json.loads((N / 'independent-review/exit.json').read_bytes())
    if old['returncode'] != 0:
        raise ValueError('prior_review_not_normally_finished')
    identity = json.loads((N / 'frozen/identity.json').read_bytes())
    if hashlib.sha256(Path(identity['manifest_path']).read_bytes()).hexdigest() != identity['manifest_sha256']:
        raise ValueError('frozen_target_changed')
    head = subprocess.check_output(['git', '-C', str(JUDGE), 'rev-parse', 'HEAD'], text=True).strip()
    if head != '939e45c91d751fadd94dcd1b873ac3cb44846213':
        raise ValueError('judge_changed')
    OUT.mkdir(mode=0o700)
    env = dict(os.environ)
    for key in ('HERMES_YOLO_MODE', 'HERMES_ACCEPT_HOOKS'):
        env.pop(key, None)
    env['HERMES_HOME'] = str(R / '09_configs/hermes')
    cmd = ['/usr/bin/timeout', '--signal=TERM', '--kill-after=30s', '720s',
           '/usr/bin/nice', '-n', '15', str(JUDGE / 'venv/bin/hermes'), 'chat', '-Q',
           '--provider', 'deepseek', '--model', 'deepseek-flash', '--reasoning', 'max',
           '--toolsets', 'terminal,file', '--max-turns', '32', '--run-budget', '660',
           '--query-file', str(N / 'ACCEPTANCE_COMPLETION.md')]
    record('launch.json', {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                          'command': cmd, 'target': identity, 'judge_revision': head,
                          'prior_exit': old, 'approval_override': False, 'automatic_retry': False})
    log = OUT / 'native-output.private.log'
    with log.open('xb') as f:
        p = subprocess.Popen(cmd, cwd=N, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
        record('process.json', {'pid': p.pid})
        rc = p.wait()
    record('exit.json', {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        'returncode': rc, 'output_sha256': hashlib.sha256(log.read_bytes()).hexdigest(),
                        'bytes': log.stat().st_size, 'exit_is_not_acceptance': True})


if __name__ == '__main__':
    main()
