"""One native independent intake for the already frozen correction."""
import hashlib
import json
import os
import subprocess
import review_runner as common


def main():
    os.umask(0o077)
    base = common.B
    previous = base / 'independent-review-02'
    assert json.loads((previous / 'exit.json').read_bytes())['returncode'] == 0
    assert json.loads((previous / 'decision.json').read_bytes())['decision'] == 'PARTIAL'
    identity = json.loads((base / 'successor-frozen/identity.json').read_bytes())
    assert hashlib.sha256((base / 'successor-frozen/delivery-manifest.json').read_bytes()).hexdigest() == identity['manifest_sha256']
    assert subprocess.check_output(['git', '-C', str(common.JUDGE), 'rev-parse', 'HEAD'], text=True).strip() == '939e45c91d751fadd94dcd1b873ac3cb44846213'
    brief = base / 'successor-review.brief.md'
    request = json.loads((base / 'successor-review-request.json').read_bytes())
    assert hashlib.sha256(brief.read_bytes()).hexdigest() == request['brief_sha256']
    assert request['delivery_identity'] == identity['delivery_identity']
    common.OUT = base / 'independent-review-03'
    assert not common.OUT.exists(), 'existing_review_reconcile_instead'
    common.OUT.mkdir(mode=0o700)
    env = dict(os.environ)
    for name in ('HERMES_YOLO_MODE', 'HERMES_ACCEPT_HOOKS'):
        env.pop(name, None)
    env['HERMES_HOME'] = str(common.R / '09_configs/hermes')
    command = ['/usr/bin/timeout', '--signal=TERM', '--kill-after=30s', '960s',
        '/usr/bin/nice', '-n', '15', str(common.JUDGE / 'venv/bin/hermes'),
        'chat', '-Q', '--provider', 'deepseek', '--model', 'deepseek-flash',
        '--reasoning', 'max', '--toolsets', 'terminal,file,code_execution',
        '--max-turns', '24', '--run-budget', '900', '--query-file', str(brief)]
    common.record('launch.json', {'at': common.utc(), 'pid': os.getpid(),
        'command': command, 'request': request, 'new_session': True,
        'old_approval_session_resumed': False, 'approval_override_used': False,
        'automatic_retry': False, 'corrected_target_not_same_unfixed_retry': True})
    log = common.OUT / 'native-output.private.log'
    with log.open('xb') as stream:
        process = subprocess.Popen(command, cwd=common.JUDGE, env=env,
            stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        common.record('process.json', {'at': common.utc(), 'pid': process.pid})
        rc = process.wait()
    common.record('exit.json', {'at': common.utc(), 'returncode': rc,
        'bytes': log.stat().st_size, 'output_sha256': hashlib.sha256(log.read_bytes()).hexdigest(),
        'zero_exit_is_not_acceptance': True, 'automatic_retry': False})


if __name__ == '__main__':
    main()
