import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
STAGE = MISSION / 'worker-package'
PRE = MISSION / 'preimage-worker-v102'
PKG = ROOT / '11_packages'
SOURCE = PKG / 'local-worker-client_windows_v1'
sys.path.insert(0, str(ROOT / '10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


gate = evaluate_worker_dispatch('local-01', require_idle=True, task_risk_class='read_only_light', task_type='freqtrade_basic_doctor')
if not gate.get('dispatch_eligible'):
    raise SystemExit('worker_not_idle_or_eligible:' + str(gate.get('blockers')))
current = PKG / 'local-worker-client_windows_v1_manifest.json'
old = json.loads(current.read_text())
if old['worker_version'] != 'V1.1.23.102' or old['package_hash'] != '5b2bc34214b1f1278a2ef417324c501125d17210ecf49aaa35b3e6cc414a079a':
    raise SystemExit('current_package_identity_changed')
new = json.loads((STAGE / current.name).read_text())
bundle = STAGE / 'local-worker-client_windows_v1.zip'
assert sha(bundle) == new['package_hash']
with zipfile.ZipFile(bundle) as archive:
    files = {item.filename: archive.read(item) for item in archive.infolist()}
assert all(hashlib.sha256(files[item['path']]).hexdigest() == item['sha256'] for item in new['files'])
for name in ('local_worker_client.py', 'qf_research_cashflow.py', 'qf_worker_host_observability.py'):
    compile(files[name], name, 'exec')
PRE.mkdir(exist_ok=False)
shutil.copy2(current, PRE / current.name)
shutil.copy2(PKG / bundle.name, PRE / bundle.name)
shutil.copytree(SOURCE, PRE / SOURCE.name)
pre_manifest = {'worker_version': old['worker_version'], 'package_sha256': sha(PRE / bundle.name),
                'manifest_sha256': sha(PRE / current.name),
                'source_sha256': sha(PRE / SOURCE.name / 'local_worker_client.py')}
(PRE / 'preimage_manifest.json').write_text(json.dumps(pre_manifest, indent=2) + '\n')
for name, content in files.items():
    path = SOURCE / name
    if path.exists() and path.read_bytes() == content:
        continue
    tmp = path.with_suffix(path.suffix + '.v103.tmp')
    tmp.write_bytes(content)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
# Publishing the manifest last keeps old readers pinned to the previous hash
# until the complete new transport object is present; mismatch always rejects.
for name in (bundle.name, current.name):
    target = PKG / name
    tmp = target.with_suffix(target.suffix + '.v103.tmp')
    shutil.copy2(STAGE / name, tmp)
    os.replace(tmp, target)
receipt = {'status': 'HUB_PACKAGE_PUBLISHED_WORKER_EXECUTION_NOT_YET_PROVEN',
           'new_package_sha256': sha(PKG / bundle.name), 'new_manifest_sha256': sha(current),
           'new_source_sha256': sha(SOURCE / 'local_worker_client.py'), 'preimage': str(PRE),
           'preimage_identity': pre_manifest, 'no_direct_windows_write': True}
(STAGE / 'publication_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt))
