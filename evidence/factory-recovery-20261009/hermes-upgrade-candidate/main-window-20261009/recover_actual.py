"""Resume the qualified recovery path after the actual W3 deadline."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time

B = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate')
D = B / 'main-window-20261009'
R = D / 'recovery-1124'
PY = '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def save(name, value):
    with (R / name).open('x') as f:
        json.dump(value, f, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())

assert os.geteuid() == 0
p = B / 'revisions/window-W3/maintenance_window.py'
assert sha(p) == 'b8dda0b99d6f06a9db3c58d3ce6e05e3ac1923ed34df508adb2faf1c088f213d'
spec = importlib.util.spec_from_file_location('window', p)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
state = w.audit()
w.require_quiet(state)
assert not w.FENCE.exists() and not w.FENCE.is_symlink()
assert all(not Path('/proc', str(pid)).exists() for pid in (257484, 259783, 260676))
old_receipt = B / 'window-runs/1791515217538322631.json'
v = json.loads(old_receipt.read_text())
assert v['primary_error']['message'] == 'PHASE_DEADLINE_KEEP_STOPPED'
assert v['native_cleanup']['reaped'] and not v['phase_sequence_passed']
j = B / 'production-transaction-R2/journal.json'
assert sha(j) == '76973bac2fd19836f5515d97c704398523ec7d297402d97673bffd78922cd428'
R.mkdir(mode=0o700)
save('DRAINED.actual.json', state)
with (R / 'keeper.log').open('xb') as log:
    keeper = subprocess.Popen([PY, '-B', str(B / 'revisions/window-W3/main_fence_keeper.py'), '--seconds', '1800'],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
save('KEEPER.started.json', {'pid': keeper.pid, 'epoch': time.time(), 'scope': 'Main bounded recovery only'})
time.sleep(2)
assert keeper.poll() is None and w.FENCE.read_text().strip() == str(keeper.pid)
review = json.loads((D / 'MAIN_REVIEW.actual.json').read_text())
review['maintenance_pid'] = keeper.pid
review['approved_epoch'] = time.time()
review['evidence'].append({'path': str(old_receipt), 'sha256': sha(old_receipt), 'scope': 'Actual interrupted window; retained, not reclassified'})
review['limits'].append('This renewed Main adoption permits recovery only; no cutover replay or new independent signature.')
save('MAIN_REVIEW.actual.json', review)
permit = json.loads((D / 'MAIN_WINDOW.actual.json').read_text())
permit['expires_epoch'] = time.time() + 1200
permit['review_sha256'] = sha(R / 'MAIN_REVIEW.actual.json')
w.verify_files(permit['consumer_sha256'], permit['consumer_aliases'])
save('MAIN_WINDOW.actual.json', permit)
env = dict(os.environ)
for key in ('HERMES_RUNTIME_DIR', 'HERMES_INSTALL_ROOT', 'PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV'):
    env.pop(key, None)
with (R / 'WINDOW.log').open('xb') as log:
    proc = subprocess.Popen([PY, '-B', str(p), 'restore', '--seconds', '900', '--execute',
        '--review', str(R / 'MAIN_REVIEW.actual.json'), '--window', str(R / 'MAIN_WINDOW.actual.json')],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=env)
save('WINDOW.started.json', {'pid': proc.pid, 'epoch': time.time(), 'scope': 'R4 original transaction recovery', 'seconds': 900})
print(json.dumps({'keeper_pid': keeper.pid, 'recovery_pid': proc.pid, 'status': 'STARTED_NOT_COMPLETED'}))
