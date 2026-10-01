"""Create one append-only independent receipt; refuse source drift."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

own = Path(__file__).resolve().parent
snapshot = own / 'frozen-c453360f'
pins = json.loads((snapshot / 'READ_PINS.json').read_text())
release = json.loads((snapshot / 'RELEASE.json').read_text())
source = Path(pins['source'])
for name, expected in pins['sha256'].items():
    assert hashlib.sha256((source/name).read_bytes()).hexdigest() == expected, name
    assert hashlib.sha256((snapshot/name).read_bytes()).hexdigest() == expected, name
    if name in release['files']:
        assert release['files'][name] == expected, name
results = json.loads((own/'run-1/RESULTS.json').read_text())
assert results['passed'] == results['total'] == 20
receipt = dict(schema_version='independent_maintenance_close_challenge_v1',
    finished_at=datetime.now(timezone.utc).isoformat(),
    scope='frozen helper plus optional trusted kernel callback',
    component_challenge_only=True, formal_acceptance=False,
    operator_authorization=False, production_read=False, production_write=False,
    source_unchanged_at_finish=True, implementation_writes=False,
    real_raw_independently_read=False, builder_tests_executed=False,
    confirmed_new_p0_p1_code_findings=0, independent_groups_met=20,
    independent_groups_total=20, reviewed_sha256=pins['sha256'],
    unreviewed='deployment/apply wrapper and live release/retry admission',
    limitations=['late-result-after-close requires fresh custody and retry abort',
                 'exact approved projection CAS is not original command verification',
                 'callback requires trusted same-transaction reads and raise-on-refusal'],
    evidence_sha256={str(path.relative_to(own)):hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in sorted(own.rglob('*')) if path.is_file()})
target = own/'FINAL_RECEIPT.json'
with target.open('x') as handle:
    json.dump(receipt,handle,indent=2,sort_keys=True)
print(json.dumps(dict(path=str(target),sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                     finished_at=receipt['finished_at'],groups='20/20',source_unchanged=True)))
