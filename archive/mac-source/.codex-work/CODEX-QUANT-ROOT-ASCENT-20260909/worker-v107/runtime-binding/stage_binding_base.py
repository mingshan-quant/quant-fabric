"""Preserve exact local integration bases; no shared or remote writes."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MISSION = ROOT.parent.parent
files = [MISSION / 'candidate/research_runtime_compatibility.py',
         MISSION / 'candidate/research_program_controller.py',
         MISSION / 'candidate/original_export_consumer.py',
         MISSION / 'tests/test_runtime_compatibility.py']
pins = {str(path.relative_to(MISSION)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in files}
with (ROOT / 'legacy_runtime_compatibility.py').open('xb') as handle:
    handle.write(files[0].read_bytes())
with (ROOT / 'BASE_PINS.json').open('x') as handle:
    json.dump(pins, handle, indent=2)
print(json.dumps(pins, indent=2))
