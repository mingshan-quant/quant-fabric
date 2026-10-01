"""Resume only the normal completed independent reviewer, never an approval timeout."""
import hashlib
import json
import os
import subprocess
import review_runner as common


def main():
    os.umask(0o077)
    previous = common.B / 'independent-review-03'
    assert json.loads((previous / 'exit.json').read_bytes())['returncode'] == 0
    log = (previous / 'native-output.private.log').read_bytes()
    assert b'session_id: 20260920_022352_3294d7' in log
    assert hashlib.sha256(log).hexdigest() == '0dbce8c085dfa9b08964f5d133f798fce940d1f302b00c01f7e79dbcb90edbb3'
    assert json.loads((previous / 'decision.json').read_bytes())['decision'] == 'ACCEPTED_WITH_NOTES'
    common.OUT = common.B / 'independent-review-03-recording'
    common.OUT.mkdir(mode=0o700)
    env = dict(os.environ)
    for key in ('HERMES_YOLO_MODE', 'HERMES_ACCEPT_HOOKS'):
        env.pop(key, None)
    env['HERMES_HOME'] = str(common.R / '09_configs/hermes')
    brief = common.B / 'review-recording-continuation.md'
    command = ['/usr/bin/timeout', '--signal=TERM', '--kill-after=30s', '360s',
        '/usr/bin/nice', '-n', '15', str(common.JUDGE / 'venv/bin/hermes'),
        'chat', '-Q', '--resume', '20260920_022352_3294d7',
        '--provider', 'deepseek', '--model', 'deepseek-flash', '--reasoning', 'max',
        '--toolsets', 'terminal,file', '--max-turns', '8', '--run-budget', '300',
        '--query-file', str(brief)]
    common.record('launch.json', {'at': common.utc(), 'command': command,
        'brief_sha256': hashlib.sha256(brief.read_bytes()).hexdigest(),
        'same_normal_completed_review': True, 'approval_override': False,
        'automatic_retry': False, 'new_acceptance_task': False})
    path = common.OUT / 'native-output.private.log'
    with path.open('xb') as stream:
        p = subprocess.Popen(command, cwd=common.JUDGE, env=env,
            stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        common.record('process.json', {'at': common.utc(), 'pid': p.pid})
        rc = p.wait()
    common.record('exit.json', {'at': common.utc(), 'returncode': rc,
        'output_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'bytes': path.stat().st_size, 'exit_zero_is_not_canonical_acceptance': True})


if __name__ == '__main__':
    main()
