"""Seal this candidate only; record current CAS drift without changing Main files."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MISSION = ROOT.parent.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


verification = json.loads((ROOT/'verification.json').read_bytes())
assert verification['passed'] and verification['tests'] == 27 and verification['sealed107_unchanged']
base = json.loads((ROOT/'BASE_PINS.json').read_bytes())
current = {name:sha((MISSION/name).read_bytes()) for name in base}
for path in ROOT.glob('*.py'):
    compile(path.read_bytes(), path.name, 'exec')
worker_seal = json.loads((ROOT.parent/'RELEASE.json').read_bytes())
assert all(sha((ROOT.parent/name).read_bytes()) == expected for name,expected in worker_seal['files'].items())
files = {path.name:sha(path.read_bytes()) for path in sorted(ROOT.iterdir()) if path.is_file()}
receipt = dict(status='STAGED_NOT_INTEGRATED_NOT_AUTHORIZED_FOR_DISPATCH', files=files,
    integration_cas_bases=base, integration_current_sha256=current,
    integration_base_drift=[name for name in base if base[name] != current[name]],
    tests=27, sealed_worker107_unchanged=True, live_writes=False, dispatch=False,
    real_original_outcome_read=False, caller_custody_and_atomic_admission_integration_required=True)
with (ROOT/'RELEASE.json').open('x') as handle:
    handle.write(json.dumps(receipt, indent=2)+'\n')
print(json.dumps(dict(handoff_sha256=files['HANDOFF.md'],
    adapter_sha256=files['research_runtime_compatibility.py'],
    helper_sha256=files['future_initial_balance_binding.py'],
    release_sha256=sha((ROOT/'RELEASE.json').read_bytes()),
    integration_base_drift=receipt['integration_base_drift']), indent=2))
