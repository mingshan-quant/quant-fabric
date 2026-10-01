from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

own = Path(__file__).resolve().parent
pin = 'c101b45fd97db575542bb65e135e2696db69b599c2bfbb74381379618402eb00'
assert hashlib.sha256((own/'close_failed_update106.py').read_bytes()).hexdigest()==pin
assert hashlib.sha256((own.parent/'FINAL_RECEIPT.json').read_bytes()).hexdigest() == '7c6bd5c2420783c5e7d0f90da739a3df01277970be6cf9bdec64402fdbe49766'
results = json.loads((own/'RESULTS.json').read_text())
assert results['groups_met']==4 and results['groups_total']==5
receipt = dict(schema_version='independent_maintenance_operator_challenge_v1',
    sealed_at=datetime.now(timezone.utc).isoformat(),reviewed_source_sha256=pin,
    scope='critical-only one-shot apply wrapper',confirmed_p1_count=1,
    finding='status-query failure bypasses exact source restoration and failure receipt',
    groups_met=4,groups_total=5,formal_acceptance=False,production_calls=False,
    real_raw_read=False,original_maintenance_seal_preserved=True,
    evidence_sha256={name:hashlib.sha256((own/name).read_bytes()).hexdigest() for name in
        ['close_failed_update106.py','check.py','RESULTS.json','REPORT.md','seal.py']})
target=own/'FINAL_RECEIPT.json'
with target.open('x') as handle:
    json.dump(receipt,handle,indent=2,sort_keys=True)
print(json.dumps({'sealed_at':receipt['sealed_at'],'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                  'confirmed_p1_count':1,'groups':'4/5'}))
