"""Fresh Main successor pin against the same sealed108 package; preserve old files."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[3]
OLD=OWN.parent/'sealed108'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
before=json.loads((OLD/'READ_PINS.json').read_bytes())
pins={}
for name in before['sha256']:
    raw=(MISSION/name).read_bytes();pins[name]=sha(raw)
    target=OWN/'snapshot'/name;target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as handle:handle.write(raw)
    if name.startswith('worker-v108/'):
        assert pins[name]==before['sha256'][name], name
cas=json.loads((OWN/'snapshot/worker-v108/CAS_RECEIPT.json').read_bytes())
package=MISSION/'worker-v108/local-worker-client_windows_v1_v108.zip'
assert sha(package.read_bytes())==before['package_sha256']==cas['package_sha256']
with zipfile.ZipFile(package) as archive:
    assert len(archive.namelist())==len(set(archive.namelist()))==22
    for name,expected in cas['paired_hub_modules'].items():
        assert sha(archive.read(name))==pins['worker-v108/'+name]==expected
receipt=dict(captured_at=datetime.now(timezone.utc).isoformat(),sha256=pins,
    package_sha256=cas['package_sha256'],manifest_identity_sha256=cas['manifest_identity_sha256'],
    sealed108_unchanged=True,previous_Main_pins={k:v for k,v in before['sha256'].items()
        if k in ('candidate/native_execution_result_custody.py','candidate/research_program_controller.py')})
with (OWN/'READ_PINS.json').open('x') as handle:json.dump(receipt,handle,indent=2)
old_files=['READ_PINS.json','RESULTS.json','REPORT.md','HARNESS_NOTE.md','probe.py','seal.py']
closure=dict(reason='Main successor arrived during predecessor final stability check; no old report altered',
    predecessor_tested_Main_pins=receipt['previous_Main_pins'],
    predecessor_hashes={name:sha((OLD/name).read_bytes()) for name in old_files},
    predecessor_final_receipt_existed=(OLD/'FINAL_RECEIPT.json').exists())
with (OWN/'PREDECESSOR_CLOSURE.json').open('x') as handle:json.dump(closure,handle,indent=2)
print(json.dumps(receipt,indent=2))
