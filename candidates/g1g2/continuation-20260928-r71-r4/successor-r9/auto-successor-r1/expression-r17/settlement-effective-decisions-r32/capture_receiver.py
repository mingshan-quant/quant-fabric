"""Bounded receiver custody only; no event correction, allocation or model call."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
CONTROL = ROOT / '09_configs/research_settlement_receiver_state'
EVENT = '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e'

def capture(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError('physical_file_required')
    with path.open('rb') as stream:
        raw = stream.read(2097153)
    if len(raw) > 2097152:
        raise ValueError('bounded_source')
    return {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(raw).hexdigest(),
            'bytes': len(raw), 'content': json.loads(raw)}

rows = {}
for name in ('event.json', 'received.json', 'config.json', 'outcome.json', 'evidence.json'):
    path = CONTROL / EVENT / name
    rows[name] = capture(path) if path.exists() else {'status': 'MISSING'}
config = capture(ROOT / '09_configs/research_settlement_receiver.json')
children = list(CONTROL.iterdir())
if len(children) > 96:
    raise ValueError('receiver_inventory_bound')
received = []
for directory in children:
    if len(directory.name) != 64 or any(c not in '0123456789abcdef' for c in directory.name):
        continue
    path = directory / 'received.json'
    if path.exists():
        received.append(capture(path))
receipt = {'schema_version': 'r32_existing_settlement_receiver_custody_v1',
           'at': datetime.now(timezone.utc).isoformat(), 'current_config': config,
           'event_id': EVENT, 'current_event_files': rows,
           'received_logical_events': received, 'economic_dispatch': False,
           'model_calls': 0, 'production_state_mutation': False,
           'new_resource_authority': False, 'natural_successor_proven': False}
out = HERE / 'receiver-readback'
out.mkdir(exist_ok=True)
path = out / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
raw = (json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode()
with path.open('xb') as stream:
    stream.write(raw)
print(json.dumps({'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(raw).hexdigest(),
                  'received_event_count': len(received), 'files': {k: v.get('status', 'PRESENT') for k, v in rows.items()}}))
