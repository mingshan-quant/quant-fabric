import hashlib
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert not (HERE/'PIN.json').exists()
files=['worker-v105/'+n for n in ['local_worker_client.py','qf_research_cashflow.py','qf_original_export_recovery.py','qf_original_export_audit.py','CAS_RECEIPT.json','HANDOFF.md','RECOVERY_API.md','local-worker-client_windows_v1_v105.zip','local-worker-client_windows_v1_v105_manifest.json']]
files+=['candidate/original_export_custody.py','tests/test_original_custody.py']
rows=[]
for name in files:
    src,dst=BASE/name,HERE/'snapshot'/name
    before=sha(src)
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dst)
    assert before==sha(src)==sha(dst),name
    rows.append({'path':name,'sha256':before})
receipt=json.loads((HERE/'snapshot/worker-v105/CAS_RECEIPT.json').read_text())
assert receipt['source_sha256']=='1eeb1bffc664e5af6b0c8a9db30eb61e56e9808f94268e1532b3ee6f874fae30'
assert receipt['package_sha256']=='4137f6f4e2526b2b321643678d429cca9f28b4348c7a527b48e305cc2b584c7f'
assert sha(HERE/'snapshot/worker-v105/local-worker-client_windows_v1_v105.zip')==receipt['package_sha256']
with zipfile.ZipFile(HERE/'snapshot/worker-v105/local-worker-client_windows_v1_v105.zip') as z:
    for name,expected in receipt['changed_source_sha256'].items():
        match=[x for x in z.namelist() if x.rsplit('/',1)[-1]==name]
        assert len(match)==1 and hashlib.sha256(z.read(match[0])).hexdigest()==expected==sha(HERE/'snapshot/worker-v105'/name)
pin={'time':datetime.now(timezone.utc).isoformat(),'files':rows,'receipt':receipt,'source_and_package_pinned':True}
(HERE/'PIN.json').write_text(json.dumps(pin,indent=2)+'\n')
print(json.dumps({'files':rows},indent=2))
