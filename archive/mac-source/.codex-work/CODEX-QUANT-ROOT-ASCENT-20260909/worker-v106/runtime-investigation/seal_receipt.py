"""Seal this read-only investigation without modifying any release artifact."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MISSION = ROOT.parent.parent
PINS = {
    'worker-v105/local_worker_client.py': '1eeb1bffc664e5af6b0c8a9db30eb61e56e9808f94268e1532b3ee6f874fae30',
    'worker-v105/local-worker-client_windows_v1_v105.zip': '4137f6f4e2526b2b321643678d429cca9f28b4348c7a527b48e305cc2b584c7f',
    'worker-v106/local_worker_client.py': '47cb59dbf9bc45028cfc0147ca30d1e1d4bdd42a6d5cd8cf1326784cfdfe8268',
    'worker-v106/local-worker-client_windows_v1_v106.zip': '5dc5ecea158a64e26b06eff52a1016e3d5e2e68f951cda776a09e12a7e7a73c9',
}
for relative, expected in PINS.items():
    assert hashlib.sha256((MISSION/relative).read_bytes()).hexdigest() == expected, relative
snapshot = sorted(ROOT.glob('hub-snapshot-*.json'))[-1]
data = json.loads(snapshot.read_text())
receipt = {'schema_version': 'worker_runtime_readonly_investigation_v1',
           'final_observed_at': data['observed_at'], 'latest_commit': data['latest_commit'],
           'hub_main_source_sha256': data['hub_source_sha256'],
           'sealed_release_pins_verified': PINS,
           'no_live_writes': True, 'no_windows_access': True,
           'no_cancellation_revocation_restart_enqueue': True,
           'read_bounds': data['read_bounds'],
           'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(ROOT.iterdir()) if p.is_file() and p.name != 'RECEIPT.json'}}
with (ROOT/'RECEIPT.json').open('x') as handle:
    json.dump(receipt, handle, indent=2)
    handle.write('\n')
print(json.dumps(receipt, indent=2))
