"""Send bounded pure audit code over SSH stdin; Hub receives no files."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
codes = {name: (HERE / name).read_text() for name in ('collect.py', 'recompute.py', 'hub_check.py')}
program = '''
import contextlib, io, json
codes = CODES
collector = {'__name__': 'read_only_collector'}
exec(compile(codes['collect.py'], '<stdin-collector>', 'exec'), collector)
with contextlib.redirect_stdout(io.StringIO()) as output:
    collector['main']()
snapshot = json.loads(output.getvalue())
replay = {'__name__': 'read_only_replay'}
exec(compile(codes['recompute.py'], '<stdin-recompute>', 'exec'), replay)
exec(compile(codes['hub_check.py'], '<stdin-loader-check>', 'exec'), replay)
result = replay['check'](snapshot, replay['audit'](snapshot))
print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
'''.replace('CODES', repr(codes))
completed = subprocess.run(
    ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
     '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), 'root@47.239.19.85',
     '/opt/quant-fabric/06_services/freqtrade/venv/bin/python -B -'],
    input=program, text=True, capture_output=True, timeout=90)
sys.stderr.write(completed.stderr)
if completed.returncode:
    raise SystemExit(completed.returncode)
value = json.loads(completed.stdout)
sys.stdout.write(json.dumps(value, indent=2, sort_keys=True) + '\n')
