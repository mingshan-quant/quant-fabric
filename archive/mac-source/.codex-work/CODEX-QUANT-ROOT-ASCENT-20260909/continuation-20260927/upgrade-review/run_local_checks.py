"""Local-only runner. No old runner, old output directory or Hub connection."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / 'g1g2-ascent-20260926/upgrade'


def main():
    packet = HERE / 'official-20260926T211300Z'
    run = HERE / ('checks-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    run.mkdir()
    if sys.platform != 'darwin':
        raise RuntimeError('THIS_PARENT_RUNNER_IS_LOCAL_MAC_ONLY')
    prefix = ['/usr/bin/sandbox-exec', '-p', '(version 1)(allow default)(deny network*)(deny file-write*)',
              sys.executable, '-I', '-S', '-B']
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/var/empty', 'HERMES_HOME': '/var/empty',
           'PYTHONDONTWRITEBYTECODE': '1', 'HERMES_DISABLE_LAZY_INSTALLS': '1'}
    commands = {
        'smoke': [str(HERE / 'target_smoke.py'), '--packet', str(packet),
            '--old-sources', str(PRIOR / 'sources/old'), '--target-sources', str(PRIOR / 'sources/new')],
        'recovery': [str(HERE / 'test_recovery_evaluator.py')]}
    evidence = {'scope': 'LOCAL_SOURCE_AND_SYNTHETIC_EVIDENCE_ONLY', 'deployed': False, 'results': {}}
    for name, command in commands.items():
        result = subprocess.run(prefix + command, env=env, capture_output=True, timeout=30)
        for kind, raw in (('stdout', result.stdout), ('stderr', result.stderr)):
            with (run / (name + '-' + kind + '.txt')).open('xb') as stream:
                stream.write(raw)
        evidence['results'][name] = {'returncode': result.returncode,
            'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
            'stderr_sha256': hashlib.sha256(result.stderr).hexdigest()}
    with (run / 'summary.json').open('x') as stream:
        json.dump(evidence, stream, indent=2)
    print(json.dumps({'run': str(run), **evidence}, indent=2))
    return int(any(v['returncode'] for v in evidence['results'].values()))


if __name__ == '__main__':
    raise SystemExit(main())
