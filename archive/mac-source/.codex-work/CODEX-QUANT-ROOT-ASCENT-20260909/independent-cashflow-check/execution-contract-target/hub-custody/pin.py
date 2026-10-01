"""Freeze this bounded read; v108 is a consulted WIP API, not a release pin."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OWN = Path(__file__).resolve().parent
MISSION = OWN.parents[2]
FILES = ['candidate/native_execution_result_custody.py',
    'candidate/research_program_controller.py', 'candidate/research_program_recovery.py',
    'candidate/strategy_compatibility.py', 'candidate/development_economic_interpretation.py',
    'candidate/original_export_custody.py', 'tests/test_native_result_custody.py',
    'worker-v108/qf_native_execution_artifact.py', 'worker-v108/qf_native_execution_contract.py',
    'worker-v108/qf_research_cashflow.py', 'worker-v108/BASE_PINS.json']
pins = {}
for name in FILES:
    raw = (MISSION / name).read_bytes()
    pins[name] = hashlib.sha256(raw).hexdigest()
    target = OWN / 'snapshot' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as handle:
        handle.write(raw)
receipt = dict(observed_at=datetime.now(timezone.utc).isoformat(), sha256=pins,
    worker108_status='UNFROZEN_WIP_CONSULTED_ONLY',
    cas_receipt_present=(MISSION/'worker-v108/CAS_RECEIPT.json').exists())
with (OWN/'READ_PINS.json').open('x') as handle:
    json.dump(receipt, handle, indent=2)
print(json.dumps(receipt, indent=2))
