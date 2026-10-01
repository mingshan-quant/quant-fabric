"""One bounded follow-up for unfinished evidence, preserving native controls."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import review_runner as common


def main():
    os.umask(0o077)
    base = common.B
    prior = base / 'independent-review-01'
    assert json.loads((prior / 'exit.json').read_bytes())['returncode'] == 0
    assert hashlib.sha256((prior / 'native-output.private.log').read_bytes()).hexdigest() == 'dfacc6e0cab67f16110027dd1dc880e6d6b9e665126b4d3ef6f4f8363700d650'
    assert hashlib.sha256((base / 'frozen/delivery-manifest.json').read_bytes()).hexdigest() == '60d58438bbeea84666e25647c1191bcc57eca7284133dd431ebbdbd9af2d1ae2'
    assert subprocess.check_output(['git', '-C', str(common.JUDGE), 'rev-parse', 'HEAD'], text=True).strip() == '939e45c91d751fadd94dcd1b873ac3cb44846213'
    common.OUT = base / 'independent-review-02'
    assert not common.OUT.exists(), 'existing_review_reconcile_instead'
    common.OUT.mkdir(mode=0o700)
    brief = base / 'remaining-review.brief.md'
    request = json.loads((base / 'remaining-review-request.json').read_bytes())
    assert hashlib.sha256(brief.read_bytes()).hexdigest() == request['brief_sha256']
    env = dict(os.environ)
    for name in ('HERMES_YOLO_MODE', 'HERMES_ACCEPT_HOOKS'):
        env.pop(name, None)
    env['HERMES_HOME'] = str(common.R / '09_configs/hermes')
    command = ['/usr/bin/timeout', '--signal=TERM', '--kill-after=30s', '960s',
               '/usr/bin/nice', '-n', '15', str(common.JUDGE / 'venv/bin/hermes'),
               'chat', '-Q', '--provider', 'deepseek', '--model', 'deepseek-flash',
               '--reasoning', 'max', '--toolsets', 'terminal,file,code_execution',
               '--max-turns', '28', '--run-budget', '900', '--query-file', str(brief)]
    common.record('launch.json', {'at': common.utc(), 'pid': os.getpid(),
        'command': command, 'request': request, 'new_session': True,
        'old_approval_session_resumed': False, 'approval_override_used': False,
        'automatic_retry': False, 'previous_scope_reused': True})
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
