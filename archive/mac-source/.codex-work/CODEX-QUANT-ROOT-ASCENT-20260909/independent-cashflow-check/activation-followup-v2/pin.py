"""Local-only source snapshot. PROOF live facts are claims, not refreshed here."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[1]
BASE=MISSION/'storage/initial-balance-audit/prospective-program/builder-v1/activation'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
seals=json.loads((BASE/'followup-v2/FILES_SHA256.json').read_bytes())
names=['enable_v7.py','test_enable.py','FILES_SHA256.json']+[
    'followup-v2/'+name for name in ['enable_v7.py','test_followup.py','PROOF.json','HANDOFF.md',
                                   'FILES_SHA256.json','TEST_RESULTS.json','seal_followup.py']]
pins={}
for name in names:
    raw=(BASE/name).read_bytes();pins[name]=sha(raw)
    target=OWN/'snapshot/activation'/name;target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as handle:handle.write(raw)
for entry in seals['files']:
    assert pins['followup-v2/'+entry['path']]==entry['sha256']
assert pins['enable_v7.py']=='13699807b120713695fe8c7979b46cb021c44a70e22778c3aa0c870071353c84'
assert pins['followup-v2/enable_v7.py']=='1d87e412322f8d1d5a31016da9cae28f6b7c72f9a783ae3b15ff16c597b934fa'
receipt=dict(captured_at=datetime.now(timezone.utc).isoformat(),sha256=pins,
    source_base=str(BASE),native_policy_actual_source_read=False,Hub_access=False,
    proof_status='builder-supplied local PROOF only; no refresh of live tasks or native policy')
with (OWN/'READ_PINS.json').open('x') as handle:json.dump(receipt,handle,indent=2)
print(json.dumps(receipt,indent=2))
