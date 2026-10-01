"""Seal independent evidence without demanding stability from unfrozen v108."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[2]
pins=json.loads((OWN/'READ_PINS.json').read_bytes())['sha256']
current={}
for name,expected in pins.items():
    assert hashlib.sha256((OWN/'snapshot'/name).read_bytes()).hexdigest()==expected
    current[name]=hashlib.sha256((MISSION/name).read_bytes()).hexdigest()
for name in ('candidate/native_execution_result_custody.py','candidate/research_program_controller.py'):
    assert current[name]==pins[name], 'Main target changed: '+name
artifacts={str(path.relative_to(OWN)):hashlib.sha256(path.read_bytes()).hexdigest()
           for path in sorted(OWN.rglob('*')) if path.is_file() and not path.is_symlink()
           and 'snapshot' not in path.relative_to(OWN).parts and path.name!='FINAL_RECEIPT.json'}
receipt=dict(sealed_at=datetime.now(timezone.utc).isoformat(),Main_target_pins_unchanged=True,
    consulted_source_sha256=pins,current_source_sha256=current,
    worker108_status='UNFROZEN_CONSULTED_API_NOT_RELEASE_ACCEPTED',
    findings=['F1 P1 execution claim generation/time closure',
              'F2 P2 source receipt identity contradictions',
              'F3 P2 conditional physical task sequence mismatch',
              'F4 P2 conditional late duplicate replay invalidation'],
    formal_acceptance=False,production_writes=False,artifacts=artifacts)
raw=json.dumps(receipt,indent=2).encode()
with (OWN/'FINAL_RECEIPT.json').open('xb') as handle:
    handle.write(raw)
print(json.dumps({'receipt_sha256':hashlib.sha256(raw).hexdigest(),
    'report_sha256':artifacts['REPORT.md'],'Main_pins_unchanged':True,
    'wip_api_consulted':pins['worker-v108/qf_native_execution_artifact.py'],
    'wip_api_current':current['worker-v108/qf_native_execution_artifact.py']},indent=2))
