"""Bounded SSH metadata readback; prints JSON, writes no remote/local files."""
import json
import subprocess
import sys

REMOTE = r'''
import hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
root = Path('/opt/quant-fabric')
event_id = '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e'
state = root / '09_configs/research_settlement_receiver_state'
original = state / event_id
def audit(event, args):
    if event == 'open':
        flags = args[2] if len(args) > 2 else 0
        if isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise RuntimeError('readonly37:write_denied')
    if event.startswith(('socket.', 'subprocess.')) or event in {'os.system', 'os.remove', 'os.rename',
       'os.mkdir', 'os.rmdir', 'os.link', 'os.symlink', 'os.chmod', 'os.truncate'}:
        raise RuntimeError('readonly37:operation_denied:' + event)
sys.addaudithook(audit)
def read(path, limit=2097152):
    assert path.is_relative_to(root) and path.resolve() == path and path.is_file()
    assert path.stat().st_size <= limit
    data = path.read_bytes()
    assert len(data) <= limit
    return data
def ref(path):
    data = read(path)
    return dict(path=str(path.relative_to(root)), sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
def decode(path):
    return json.loads(read(path))
config_path = root / '09_configs/research_settlement_receiver.json'
registry_path = root / '09_configs/research_programs_v1.json'
config_raw, registry_raw = read(config_path), read(registry_path)
config, registry = json.loads(config_raw), json.loads(registry_raw)
event = decode(original / 'event.json')
received = decode(original / 'received.json')
native = sorted([*state.glob('*/native-attempts/*/launch-intent.json'),
                 *state.glob('*/repairs/*/native-attempts/*/launch-intent.json')])
receipts = sorted(state.glob('*/received.json'))
assert len(native) <= 128 and len(receipts) <= 128
pointer = registry['development_supply']
result = dict(schema_version='relay37_ssh_readonly_metadata_v1',
    at=datetime.now(timezone.utc).isoformat(), host='cloud-hub-01', root=str(root),
    relay=ref(root/'10_scripts/research_settlement_relay.py'),
    finite=ref(root/'10_scripts/research_development_finite_allocation.py'),
    event=ref(original/'event.json'), received=ref(original/'received.json'),
    original_missing={name:not (original/name).exists() for name in ('config.json', 'launch-intent.json', 'completion.json')},
    old_received=received, old_event=event, current_config=ref(config_path),
    current_config_selected={key:config.get(key) for key in ('engineering_manifest', 'max_events',
        'expires_at', 'authorization', 'operating_resource_revision')},
    current_registry=ref(registry_path), current_pointer=pointer, current_policy=ref(root/pointer['path']),
    supply_projection=decode(root/'14_ledgers/research_development_supply_state.json'),
    program_projection=decode(root/'14_ledgers/research_program_state.json'),
    native_intents=[ref(p) for p in native], original_received_inventory=[ref(p) for p in receipts],
    acceptance_verified=False, settled_predecessor_executed=False, production_modified=False,
    model_or_dispatch_called=False)
assert read(registry_path) == registry_raw
assert read(config_path) == config_raw
print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False))
'''

def main():
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', 'cloud-hub-01',
        'timeout 20s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
        input=REMOTE, capture_output=True, text=True, timeout=35)
    if result.returncode:
        sys.stderr.write(result.stderr[-2000:])
        raise SystemExit(result.returncode)
    value = json.loads(result.stdout)
    print(json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False))

if __name__ == '__main__':
    main()
