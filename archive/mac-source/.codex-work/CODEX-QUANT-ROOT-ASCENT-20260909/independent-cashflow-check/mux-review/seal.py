from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path

own=Path(__file__).resolve().parent
source=own.parents[1]/'economic-audit/transport-adjacent'
pins=json.loads((own/'READ_PINS.json').read_text())['sha256']
for name,sha in pins.items():
    assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha, name
    assert hashlib.sha256((own/'snapshot'/name).read_bytes()).hexdigest()==sha, name
results=json.loads((own/'RESULTS.json').read_text())
assert results['independent_groups_met']==8 and results['groups_total']==9
receipt=dict(schema_version='independent_mux_source_challenge_v1',
    sealed_at=datetime.now(timezone.utc).isoformat(),reviewed_sha256=pins,
    independent_groups_met=8,independent_groups_total=9,
    confirmed_new_p0_p1_findings=0,conditional_p2_findings=1,
    conditional_p2='backend half-close discards later upstream bytes; actual backend applicability unproven',
    original_manifest_timeout_root='UNKNOWN',formal_acceptance=False,
    production_calls=False,implementation_writes=False,source_unchanged_at_finish=True,
    evidence_sha256={name:hashlib.sha256((own/name).read_bytes()).hexdigest() for name in
        ('READ_PINS.json','RESULTS.json','REPORT.md','probe.py','seal.py')})
with (own/'FINAL_RECEIPT.json').open('x') as handle:
    json.dump(receipt,handle,indent=2,sort_keys=True)
print(json.dumps(dict(sealed_at=receipt['sealed_at'],groups='8/9',
    new_p0_p1_findings=0,conditional_p2_findings=1,
    receipt_sha256=hashlib.sha256((own/'FINAL_RECEIPT.json').read_bytes()).hexdigest())))
