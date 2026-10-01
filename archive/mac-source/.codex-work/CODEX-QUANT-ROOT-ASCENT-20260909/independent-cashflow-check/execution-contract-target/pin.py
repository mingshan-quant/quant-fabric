"""Read-only source capture. All generated files stay in this challenge directory."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

OWN = Path(__file__).resolve().parent
MISSION = OWN.parents[1]
FILES = [
    'worker-v107/local_worker_client.py', 'worker-v107/qf_research_cashflow.py',
    'worker-v107/qf_original_export_audit.py', 'worker-v107/HANDOFF.md',
    'worker-v107/CAS_RECEIPT.json', 'candidate/original_export_consumer.py',
    'candidate/original_export_custody.py',
]
official = json.loads((OWN.parent / 'official_sources.json').read_bytes())
FILES += ['independent-cashflow-check/' + row['file'] for row in official]
FILES += ['independent-cashflow-check/worker107/snapshot/official-2026.8/' + name
          for name in ['commands/cli_options.py', 'configuration/configuration.py']]

def once(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, str(path)
    else:
        with path.open('xb') as handle:
            handle.write(raw)

pins = {}
for relative in FILES:
    raw = (MISSION / relative).read_bytes()
    pins[relative] = hashlib.sha256(raw).hexdigest()
    once(OWN / 'snapshot' / relative, raw)
for row in official:
    assert pins['independent-cashflow-check/' + row['file']] == row['sha256']
cas = json.loads((OWN / 'snapshot/worker-v107/CAS_RECEIPT.json').read_bytes())
assert pins['worker-v107/local_worker_client.py'] == cas['source_sha256']
receipt = OWN / 'READ_PINS.json'
if receipt.exists():
    assert json.loads(receipt.read_bytes())['sha256'] == pins
else:
    once(receipt, json.dumps({'observed_at': datetime.now(timezone.utc).isoformat(),
        'sha256': pins, 'official_sources': official}, indent=2).encode())
print(json.dumps(pins, indent=2))
