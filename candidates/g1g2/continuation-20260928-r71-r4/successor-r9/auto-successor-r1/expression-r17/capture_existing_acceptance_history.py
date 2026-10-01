"""Preserve signed historical consumption without weakening current acceptance."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_original_receipt_tools', HERE / 'collect_acceptance.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
signature = ROOT / '15_hub_acceptance/09960836a3e6ea43d038ecfb2bd0e9ecd2d2d60d8d3d6ff4e0b6a63ff267bbad.ff093c069fe947e4927548a65438f97c.json'
sig = json.loads(C.raw(signature))
identity_path = HERE.parent / 'finite-migration-r13/receiver-compat/receiver_identity21.py'
if hashlib.sha256(C.raw(identity_path)).hexdigest() != 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70':
    raise ValueError('original_identity_changed')
spec = importlib.util.spec_from_file_location('_original_authority', identity_path)
I = importlib.util.module_from_spec(spec)
spec.loader.exec_module(I)
release = I.release(ROOT, ROOT / I.RELEASE, I.RELEASE_SHA)
registry = I.authority_registry(ROOT, release)
if registry.acceptance_contract_errors(sig):
    raise ValueError('original_signature_invalid')
identity = registry.manifest_identity(Path(sig['manifest_path']), root_binding=registry.root_sha256())
if sig['reviewed_by'] != 'cloud-hub-01 / Hermes' or any(sig.get(k) != v for k, v in identity.items()):
    raise ValueError('signed_identity_mismatch')
events = []
with (ROOT / '14_ledgers/canonical_delivery_registry.jsonl').open('rb') as stream:
    while True:
        line = stream.readline(262145)
        if not line:
            break
        if len(line) > 262144 or stream.tell() > 268435456:
            raise ValueError('registry_lookup_bound')
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('manifest_path') == sig['manifest_path']:
            events.append(row)
            if len(events) > 32:
                raise ValueError('bounded_identity_history')
matching = [r for r in events if r.get('event_type') == 'CANONICAL_ACCEPTED'
            and r.get('acceptance_evidence_path') == str(signature)
            and r.get('acceptance_evidence_sha256') == C.ref(signature)['sha256']]
if len(matching) != 1 or matching[0].get('canonical_accepted') is not True:
    raise ValueError('actual_historical_consumption_absent')
latest = events[-1]
if latest.get('event_type') != 'DELIVERY_ROLE_RECLASSIFIED' or latest.get('canonical_accepted') is not False:
    raise ValueError('expected_reclassification_not_proven')
record = dict(schema_version='signed_historical_acceptance_custody_v1',
    at=datetime.now(timezone.utc).isoformat(), signature=C.ref(signature),
    historical_consumption=matching[0], latest_event=latest,
    current_deployment_acceptance=False, usable_for_deployment=False,
    original_current_verifier_unchanged=True,
    independent_scope='exported development arithmetic only; original frozen trial invalid remains',
    correction='Actor summary check was not full program_runtime; separate Builder/Carver full-gate proof is not backdated Actor proof')
out = HERE / 'existing-execution-governance-review/history-readback.json'
C.freeze(out, record)
print(json.dumps(dict(receipt=C.ref(out), historical_event=matching[0]['event_id'], current_accepted=False)))
