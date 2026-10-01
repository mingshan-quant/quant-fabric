import hashlib
import json
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
files=['candidate/original_export_consumer.py','candidate/original_export_custody.py','candidate/development_economic_interpretation.py','tests/test_original_export_consumer.py','worker-v105/test_v105.py','worker-v105/local_worker_client.py','worker-v105/qf_research_cashflow.py','worker-v105/qf_original_export_recovery.py','worker-v105/qf_original_export_audit.py','worker-v105/CAS_RECEIPT.json','worker-v105/HANDOFF.md','worker-v105/local-worker-client_windows_v1_v105.zip','worker-tests/test_cashflow.py','worker-candidate/local_worker_client.py','worker-base/local_worker_client.py']
rows=[]
for rel in files:
    src=BASE/rel;raw=src.read_bytes();dst=HERE/'snapshot'/rel
    assert not dst.exists()
    dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(raw)
    assert src.read_bytes()==raw
    rows.append(dict(path=rel,sha256=hashlib.sha256(raw).hexdigest()))
(HERE/'snapshot/tests/consumer-test-fixtures').mkdir()
(HERE/'PIN.json').write_text(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),files=rows),indent=2)+'\n')
print(json.dumps(rows))
