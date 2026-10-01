from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

own = Path(__file__).resolve().parent
source = own.parents[2]/'research/close_failed_update106.py'
pin = '640883600cad9b57be734ab394fed8dd92ffaa60736eb9c05819991dc9649b67'
for path in (source,own/'close_failed_update106.py'):
    assert hashlib.sha256(path.read_bytes()).hexdigest()==pin
assert hashlib.sha256((own.parent/'wrapper-review/FINAL_RECEIPT.json').read_bytes()).hexdigest()=='94162969c8206d6e8bb9dceb3b1bc9c2bc827a19c751e261c32502188edab6d4'
assert hashlib.sha256((own.parent/'FINAL_RECEIPT.json').read_bytes()).hexdigest()=='7c6bd5c2420783c5e7d0f90da739a3df01277970be6cf9bdec64402fdbe49766'
results=json.loads((own/'RESULTS.json').read_text())
assert results['groups_met']==results['groups_total']==2
receipt=dict(schema_version='independent_operator_p1_correction_seal_v1',
    sealed_at=datetime.now(timezone.utc).isoformat(),reviewed_source_sha256=pin,
    reproduced_p1_status='CLOSED',groups_met=2,groups_total=2,
    additional_high_risk_findings_in_scope=0,source_unchanged_at_finish=True,
    old_seals_preserved=True,production_calls=False,formal_acceptance=False,
    evidence_sha256={name:hashlib.sha256((own/name).read_bytes()).hexdigest() for name in
        ('REPORT.md','RESULTS.json','retest.py','close_failed_update106.py','seal.py')})
with (own/'FINAL_RECEIPT.json').open('x') as handle:
    json.dump(receipt,handle,indent=2,sort_keys=True)
print(json.dumps(dict(sealed_at=receipt['sealed_at'],reviewed_source_sha256=pin,
    receipt_sha256=hashlib.sha256((own/'FINAL_RECEIPT.json').read_bytes()).hexdigest(),
    reproduced_p1_status='CLOSED',groups='2/2')))
