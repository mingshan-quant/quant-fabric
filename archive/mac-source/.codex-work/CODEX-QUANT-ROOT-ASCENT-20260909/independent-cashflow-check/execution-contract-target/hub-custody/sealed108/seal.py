"""Append-only final read receipt for exact sealed108 retest."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[3]
pins=json.loads((OWN/'READ_PINS.json').read_bytes())
for relative,expected in pins['sha256'].items():
    assert hashlib.sha256((OWN/'snapshot'/relative).read_bytes()).hexdigest()==expected
    assert hashlib.sha256((MISSION/relative).read_bytes()).hexdigest()==expected, relative
assert hashlib.sha256((MISSION/'worker-v108/local-worker-client_windows_v1_v108.zip').read_bytes()).hexdigest()==pins['package_sha256']
results=json.loads((OWN/'RESULTS.json').read_bytes())
assert results['total']==11 and results['met']==3
files={str(p.relative_to(OWN)):hashlib.sha256(p.read_bytes()).hexdigest()
       for p in sorted(OWN.rglob('*')) if p.is_file() and not p.is_symlink()
       and 'snapshot' not in p.relative_to(OWN).parts and p.name!='FINAL_RECEIPT.json'}
receipt=dict(sealed_at=datetime.now(timezone.utc).isoformat(),exact_sealed_identity_verified=True,
    tested_sources_unchanged=True,Main_findings_closed=False,formal_acceptance=False,
    actual_native_API_used=True,native_API_oracle_used=False,
    case_summary=dict(total=11,met=3,unmet=8),artifacts=files)
raw=json.dumps(receipt,indent=2).encode()
with (OWN/'FINAL_RECEIPT.json').open('xb') as handle:handle.write(raw)
print(json.dumps({'receipt_sha256':hashlib.sha256(raw).hexdigest(),
    'report_sha256':files['REPORT.md'],'source_pin_stable':True,
    'Main_findings_closed':False,'cases':receipt['case_summary']},indent=2))
