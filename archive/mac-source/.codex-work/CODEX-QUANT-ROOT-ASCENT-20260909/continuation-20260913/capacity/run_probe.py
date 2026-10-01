"""Run bounded capacity-only probes using the existing Mission SSH context."""
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(B.parent.parent / 'integrated-20260912'))
from context import SSH, PY

source = B / sys.argv[1]
output = B / sys.argv[2]
assert not output.exists(), 'Immutable evidence output already exists'
result = subprocess.run(SSH + [PY + ' -B -'], input=source.read_text(),
                        text=True, capture_output=True, timeout=65)
if result.returncode:
    import time
    with output.with_suffix('.error-'+str(time.time_ns())+'.json').open('x') as stream:
        json.dump({'exit_code': result.returncode, 'stderr': result.stderr[-5000:]}, stream, indent=2)
    raise RuntimeError(result.stderr[-5000:])
data = json.loads(result.stdout)
with output.open('x') as stream:
    json.dump(data, stream, ensure_ascii=False, indent=2)
    stream.write('\n')
print(json.dumps({'output': str(output), 'keys': list(data), 'identity': data.get('identity')}))
