"""Bounded current receiver/readiness evidence; no registration or model call."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '10_scripts'))

def read(rel):
    path = ROOT / rel
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_source:' + rel)
    raw = path.read_bytes()
    return json.loads(raw), dict(path=rel, sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))

registry, registry_ref = read('09_configs/research_programs_v1.json')
pointer = registry['development_supply']
policy, policy_ref = read(pointer['path'])
if policy_ref['sha256'] != pointer['sha256']:
    raise ValueError('policy_pointer_identity')
projection, projection_ref = read('14_ledgers/research_development_supply_state.json')
program_projection, program_projection_ref = read('14_ledgers/research_program_state.json')
program_rows = program_projection.get('programs', [])
if not isinstance(program_rows, list) or len(program_rows) > 64:
    raise ValueError('program_projection_bound')
import research_settlement_relay as relay
import research_program_controller as controller
try:
    event = relay.event(ROOT)
    event_error = None
except Exception as exc:
    event, event_error = None, type(exc).__name__ + ':' + str(exc)
decisions = []
for path in sorted((ROOT / pointer['path']).parent.glob('requests/[0-9][0-9][0-9]/decision.json')):
    v, ref = read(str(path.relative_to(ROOT)))
    decisions.append(dict(source=ref, status=v.get('status'), reason=v.get('reason'),
                          program=v.get('program'), execution_key=v.get('execution_key')))
program_path = '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json'
program, program_ref = read(program_path)
try:
    runtime, _ = controller.program_runtime(program, ROOT)
    runtime_error = None
except Exception as exc:
    runtime, runtime_error = None, type(exc).__name__ + ':' + str(exc)
record = dict(schema_version='same_mission_receiver_readiness_readback_v1',
    at=datetime.now(timezone.utc).isoformat(), registry=registry_ref,
    policy=policy_ref, policy_id=policy.get('policy_id'), budget=policy.get('budget'),
    finite_allocation=policy.get('finite_allocation'), expires_at=policy.get('expires_at'),
    projection_ref=projection_ref, projection=projection,
    program_projection_ref=program_projection_ref, program_projection=program_rows,
    original_decisions=decisions, original_receiver_event=event, event_error=event_error,
    published_program_ref=program_ref, runtime=runtime, runtime_error=runtime_error,
    read_only=True, model_calls=0, economic_dispatch=False)
out = HERE / 'receiver-observations'
out.mkdir(exist_ok=True)
path = out / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
raw = (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode()
with path.open('xb') as stream:
    stream.write(raw)
print(json.dumps(dict(receipt=str(path), sha256=hashlib.sha256(raw).hexdigest(),
    policy_id=record['policy_id'], budget=record['budget'],
    projection_status=projection.get('status'),
    original_decisions=decisions, program_status=runtime.get('status') if runtime else None,
    program_reason=runtime.get('reason') if runtime else None,
    event=event, event_error=event_error, runtime_error=runtime_error), ensure_ascii=False))
