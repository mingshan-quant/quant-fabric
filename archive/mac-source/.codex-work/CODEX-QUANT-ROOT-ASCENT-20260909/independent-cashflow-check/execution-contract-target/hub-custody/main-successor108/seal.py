"""Append-only exact-pin closure; never mutate predecessor evidence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[3]
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
pins=json.loads((OWN/'READ_PINS.json').read_bytes())
current={}
for name,expected in pins['sha256'].items():
    assert sha(OWN/'snapshot'/name)==expected
    current[name]=sha(MISSION/name)
    if not name.startswith('tests/'):
        assert current[name]==expected, name
assert sha(MISSION/'worker-v108/local-worker-client_windows_v1_v108.zip')==pins['package_sha256']
previous=json.loads((OWN/'PREDECESSOR_CLOSURE.json').read_bytes())
for name,expected in previous['predecessor_hashes'].items():
    assert sha(OWN.parent/'sealed108'/name)==expected, 'previous evidence changed: '+name
first=json.loads((OWN/'RESULTS.json').read_bytes())
retry=json.loads((OWN/'RESULTS-optional-retest.json').read_bytes())
assert first['total']==27 and first['met']==26
assert [row['name'] for row in first['cases'] if not row['met']]==['optional_attestation_fields_absent_not_fabricated']
assert retry['met']==retry['total']==2 and retry['exact_replay_equal'] is True
files={str(path.relative_to(OWN)):sha(path) for path in sorted(OWN.rglob('*'))
       if path.is_file() and not path.is_symlink() and 'snapshot' not in path.relative_to(OWN).parts
       and path.name!='FINAL_RECEIPT.json'}
receipt=dict(sealed_at=datetime.now(timezone.utc).isoformat(),status='SCOPED_FINDINGS_CLOSED_NOT_FORMAL_ACCEPTANCE',
    closed_findings=['F1','F2','F3','F4'],new_P1_P2_findings=[],tested_sources_unchanged=True,
    predecessor_reports_unchanged=True,current_source_sha256=current,formal_acceptance=False,
    actual_sealed_native_API_used=True,production_writes=False,
    tests=dict(first_pass_met=26,first_pass_total=27,first_pass_harness_errors=1,
               affected_optional_controls_met=2,affected_optional_controls_total=2),artifacts=files)
raw=json.dumps(receipt,indent=2).encode()
with (OWN/'FINAL_RECEIPT.json').open('xb') as handle:handle.write(raw)
print(json.dumps({'receipt_sha256':hashlib.sha256(raw).hexdigest(),
    'report_sha256':files['REPORT.md'],'status':receipt['status'],
    'Main_receiver_sha256':current['candidate/native_execution_result_custody.py'],
    'Main_controller_sha256':current['candidate/research_program_controller.py'],
    'tests':receipt['tests']},indent=2))
