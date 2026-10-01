"""Existing formal updater publication; no direct Windows mutation."""
import json
import sys
from context import B, REMOTE, run, save, stage_files

if __name__ == '__main__':
    action = sys.argv[1]
    assert action in ('validate-stage', 'dry-run', 'publish', 'rollback')
    stage_files([p for p in (B / 'publication115').rglob('*') if p.is_file()
                 and '__pycache__' not in p.parts and '.offline-' not in str(p)])
    result = run('BASE=' + repr(REMOTE) + '\nACTION=' + repr(action) + r'''
from pathlib import Path
import json, subprocess, sys
B = Path(BASE) / 'publication115'
p = subprocess.run([sys.executable, '-B', str(B / 'publish_worker_v115.py'),
 '--stage', str(B / 'worker-v115'), '--state-dir', str(B / 'transaction-114-to-115'),
 '--expected-root-sha256', 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d',
 '--action', ACTION], capture_output=True, text=True, timeout=90)
print(json.dumps({'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}))
''', 120)
    save('worker115-' + action + '-transport.json', result)
    print(json.dumps(result))
    assert result['returncode'] == 0
