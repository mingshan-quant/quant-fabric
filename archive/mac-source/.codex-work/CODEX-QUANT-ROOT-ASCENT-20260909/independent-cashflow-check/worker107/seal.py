from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path

own=Path(__file__).resolve().parent
mission=own.parents[1]
official=mission/'storage/initial-balance-audit/official-2026.8'
pins=json.loads((own/'READ_PINS.json').read_text())['sha256']
for relative,expected in pins.items():
    path=official/relative.removeprefix('official-2026.8/') if relative.startswith('official-2026.8/') else mission/relative
    assert hashlib.sha256(path.read_bytes()).hexdigest()==expected,relative
results=json.loads((own/'RESULTS.json').read_text())
assert results['groups_met']==results['groups_total']==8
receipt=dict(schema_version='independent_worker107_balance_challenge_v1',
    sealed_at=datetime.now(timezone.utc).isoformat(),reviewed_sha256=pins,
    independent_groups_met=8,independent_groups_total=8,confirmed_p1_p2_findings=0,
    worker106_unchanged=True,source_unchanged_at_finish=True,native_engine_executed=False,
    production_actions=False,formal_acceptance=False,exact_decimal_binding_claimed=False,
    evidence_sha256={name:hashlib.sha256((own/name).read_bytes()).hexdigest() for name in
        ('READ_PINS.json','RESULTS.json','REPORT.md','probe.py','seal.py')})
with (own/'FINAL_RECEIPT.json').open('x') as handle:
    json.dump(receipt,handle,indent=2,sort_keys=True)
print(json.dumps(dict(sealed_at=receipt['sealed_at'],groups='8/8',confirmed_p1_p2_findings=0,
    receipt_sha256=hashlib.sha256((own/'FINAL_RECEIPT.json').read_bytes()).hexdigest())))
