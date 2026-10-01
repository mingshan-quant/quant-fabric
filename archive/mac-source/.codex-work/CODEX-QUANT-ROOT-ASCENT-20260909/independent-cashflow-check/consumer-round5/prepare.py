import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
import zipfile
HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
files=[r['path'] for r in json.loads((HERE.parent/'consumer-round4/PIN.json').read_bytes())['files']]
files += ['worker-v106/'+name for name in ['local_worker_client.py','qf_research_cashflow.py','qf_original_export_recovery.py','qf_original_export_audit.py','test_v106.py','HANDOFF.md','CAS_RECEIPT.json','local-worker-client_windows_v1_v106.zip','local-worker-client_windows_v1_v106_manifest.json']]
rows=[]
for rel in files:
    raw=(BASE/rel).read_bytes();dst=HERE/'snapshot'/rel
    assert not dst.exists();dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(raw)
    assert raw==(BASE/rel).read_bytes()
    rows.append(dict(path=rel,sha256=hashlib.sha256(raw).hexdigest()))
receipt=json.loads((HERE/'snapshot/worker-v106/CAS_RECEIPT.json').read_bytes())
hashes={r['path']:r['sha256'] for r in rows}
assert hashes['worker-v106/local_worker_client.py']==receipt['source_sha256']
assert hashes['worker-v106/local-worker-client_windows_v1_v106.zip']==receipt['package_sha256']
members=[]
with zipfile.ZipFile(HERE/'snapshot/worker-v106/local-worker-client_windows_v1_v106.zip') as z:
    for name,expected in receipt['changed_source_sha256'].items():
        matches=[v for v in z.namelist() if Path(v).name==name]
        assert len(matches)==1 and hashlib.sha256(z.read(matches[0])).hexdigest()==expected
        members.append(dict(path=matches[0],sha256=expected))
(HERE/'snapshot/tests/consumer-test-fixtures').mkdir()
(HERE/'PIN.json').write_text(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),files=rows,worker106_zip_members=members),indent=2)+'\n')
print(json.dumps(dict(consumer=hashes['candidate/original_export_consumer.py'],guard=hashes['candidate/original_export_custody.py'],fixture=hashes['tests/test_original_export_consumer.py'],worker106=receipt['source_sha256'],zip106=receipt['package_sha256'],member_check=True)))
