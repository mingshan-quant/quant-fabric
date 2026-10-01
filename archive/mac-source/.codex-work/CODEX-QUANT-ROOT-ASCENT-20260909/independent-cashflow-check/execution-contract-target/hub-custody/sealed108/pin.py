"""Exact sealed108 read pin. No deployment, shared writes, or acceptance grant."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[3]
W=MISSION/'worker-v108'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
cas_raw=(W/'CAS_RECEIPT.json').read_bytes()
cas=json.loads(cas_raw)
assert cas['version']=='1.1.23.108'
assert cas['source_sha256']=='850948d90b455c4265bc182b7e5dc257e514f8f4a6a858f25ec68474c1eb1c44'
assert cas['package_sha256']=='13932980864954c1ed680ca9daf8d69e4f83b5aabc72b87e824090dc2965a3fc'
assert cas['manifest_sha256']=='9f803385c2afd1d1a7e816941a6ed3221579904903387a26bca2b8a3aa52abea'
package=W/'local-worker-client_windows_v1_v108.zip'
manifest_path=W/'local-worker-client_windows_v1_v108_manifest.json'
assert sha(package.read_bytes())==cas['package_sha256']
manifest_raw=manifest_path.read_bytes()
assert sha(manifest_raw)==cas['manifest_sha256']
manifest=json.loads(manifest_raw)
assert sha(json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())==cas['manifest_identity_sha256']
pins={}
names=['candidate/native_execution_result_custody.py','candidate/research_program_controller.py',
       'candidate/research_program_recovery.py','candidate/strategy_compatibility.py',
       'candidate/development_economic_interpretation.py','tests/test_native_result_custody.py']
names += ['worker-v108/'+name for name in ['CAS_RECEIPT.json','BASE_PINS.json',
    'local-worker-client_windows_v1_v108_manifest.json','local_worker_client.py',
    'qf_native_execution_artifact.py','qf_native_execution_contract.py','qf_research_cashflow.py']]
for name in names:
    raw=(MISSION/name).read_bytes();pins[name]=sha(raw)
    target=OWN/'snapshot'/name;target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as handle:handle.write(raw)
assert pins['worker-v108/local_worker_client.py']==cas['source_sha256']
with zipfile.ZipFile(package) as new,zipfile.ZipFile(MISSION/'worker-v107/local-worker-client_windows_v1_v107.zip') as old:
    assert len(new.namelist())==len(set(new.namelist()))==cas['package_members']==22
    assert set(new.namelist())-set(old.namelist())==set(cas['added_members'])
    assert set(old.namelist()) <= set(new.namelist())
    changed=[name for name in old.namelist() if old.read(name)!=new.read(name)]
    assert changed==cas['changed_original_members']==['local_worker_client.py']
    for item in manifest['files']:
        assert sha(new.read(item['path']))==item['sha256']
    for name in ['local_worker_client.py',*cas['paired_hub_modules']]:
        assert sha(new.read(name))==pins['worker-v108/'+name]
for name,expected in cas['paired_hub_modules'].items():
    assert pins['worker-v108/'+name]==expected
for name,expected in cas['cas_bases']['worker-v107'].items():
    assert sha((MISSION/'worker-v107'/name).read_bytes())==expected
receipt=dict(captured_at=datetime.now(timezone.utc).isoformat(),sha256=pins,
    package_sha256=cas['package_sha256'],manifest_identity_sha256=cas['manifest_identity_sha256'],
    exact_package_identity_verified=True,zip_members=22,original_members_unchanged=19,
    original_source_changed_only=True,paired_API_bytes_match_zip=True,
    status='IDENTITY_VERIFIED_NOT_RUNTIME_OR_CUSTODY_ACCEPTANCE')
with (OWN/'READ_PINS.json').open('x') as handle:json.dump(receipt,handle,indent=2)
print(json.dumps(receipt,indent=2))
