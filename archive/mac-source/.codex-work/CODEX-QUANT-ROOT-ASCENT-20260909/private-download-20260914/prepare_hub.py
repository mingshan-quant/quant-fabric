"""Freeze the two-file Hub delta and exercise its exact retained CAS recovery."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
from context import B, save, stage_files

S = B / 'hub'
MUX = B / 'server-sidecar/mux/r2'
plan_rows = []
def freeze(p, raw):
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists(): assert p.read_bytes() == raw, str(p)
    else:
        with p.open('xb') as f: f.write(raw)

manifest = json.loads((MUX/'manifest.json').read_bytes())
for name, before, after in (
    ('main.py', B/'source/06_services/cloud-hub-api/main.py', S/'candidate/06_services/cloud-hub-api/main.py'),
    ('worker_transport_mux.py', MUX/'preimage/worker_transport_mux.py', MUX/'candidate/worker_transport_mux.py')):
    old, new = before.read_bytes(), after.read_bytes()
    if name.startswith('worker_'):
        assert hashlib.sha256(new).hexdigest() == manifest['after_sha256']
    relative = '06_services/cloud-hub-api/' + name
    freeze(S/'candidate'/relative, new); freeze(S/'preimage'/relative, old)
    plan_rows.append({'target': relative, 'source': 'candidate/'+relative,
        'before_sha256': hashlib.sha256(old).hexdigest(), 'after_sha256': hashlib.sha256(new).hexdigest()})
plan = {'batch': 'private-transport-20260914',
        'root_pointer_sha256': 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d',
        'existing_locks': [], 'files': plan_rows}
save('hub/plan.json', plan)
helper = B.parent/'live-preflight-20260913/hub-integration/r3/deploy_hub_delta.py'
spec = importlib.util.spec_from_file_location('retained_cas', helper)
deploy = importlib.util.module_from_spec(spec); spec.loader.exec_module(deploy)
root_raw = json.loads((B/'fresh-p0.json').read_bytes())['files']['/opt/quant-fabric/00_root_seed/current_root_package.json']['text'].encode()
assert hashlib.sha256(root_raw).hexdigest() == plan['root_pointer_sha256']
with tempfile.TemporaryDirectory(prefix='.rollback-', dir=S) as temporary:
    home = Path(temporary); root = home/'root'; stage = home/'stage';stage.mkdir()
    (root/'00_root_seed').mkdir(parents=True)
    (root/'00_root_seed/current_root_package.json').write_bytes(root_raw)
    for row in plan_rows:
        p=root/row['target'];p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes((S/'preimage'/row['target']).read_bytes());p.chmod(0o640)
        q=stage/row['source'];q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes((S/row['source']).read_bytes())
    preview=deploy.apply(root,stage,plan,'dry-run')
    applied=deploy.apply(root,stage,plan,'apply')
    restored=deploy.apply(root,stage,plan,'restore-before-first-new-seal')
    for row in plan_rows:
        assert (root/row['target']).read_bytes()==(S/'preimage'/row['target']).read_bytes()
        assert (root/row['target']).stat().st_mode&0o777==0o640
    assert (root/'00_root_seed/current_root_package.json').read_bytes()==root_raw
    receipt={'pass':True,'scope':'ISOLATED_EXACT_CAS_BYTES_MODES_ROOT_RESTORE',
             'helper_sha256':hashlib.sha256(helper.read_bytes()).hexdigest(),
             'preview':preview,'applied':applied,'restored':restored,
             'behavior_test_refs':['hub/api-test-receipt-r2.json','server-sidecar/mux/r2/manifest.json'],
             'production_restore_performed':False}
save('hub/rollback-drill.json',receipt)
files=[p for p in S.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
files += [p for p in MUX.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
files += [B/'prepare_hub.py']
stage_files(files)
print(json.dumps({'plan':plan,'rollback_pass':True}))
