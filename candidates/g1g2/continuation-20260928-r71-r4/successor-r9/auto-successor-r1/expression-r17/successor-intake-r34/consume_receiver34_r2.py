"""Consume an actual independent signature through the original Registry."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'receiver-freeze-r2'
MANIFEST_SHA = '579228831753fddc1bab0bd72109312cf1b8410ae3c6e2d70abeffd3ed64a380'
SIG = ROOT / '15_hub_acceptance/3ddbccfa4a26729aa8f519ff013524ed70783c3bde4401d2491f1fdf8b3fe805.b7cddc17054541799aff6b5ac16cfe22.json'
SIG_SHA = 'f7dc3769002ab4e60d352a068c8b9a061a04c8535d9d06cc5ad768aec5d72995'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    if sys.platform != 'linux' or not HERE.is_relative_to(ROOT / '04_reports'):
        raise ValueError('actual_authorized_Hub')
    guard = load(HERE / 'bounded_receiver_resource34_r2.py', '_receiver_guard_r2')
    guard.require(hashlib.sha256(guard.raw(SIG)).hexdigest() == SIG_SHA, 'actual_actor_bytes')
    signed = guard.decode(guard.raw(SIG))
    guard.require(signed['reviewed_by'] == 'cloud-hub-01 / Hermes'
                  and signed['manifest_path'] == str(OUT / 'manifest.json')
                  and signed['manifest_sha256'] == MANIFEST_SHA
                  and signed['decision'] == 'ACCEPTED_WITH_NOTES', 'actual_actor_scope')
    path = ROOT / '10_scripts/canonical_delivery_registry.py'
    guard.require(hashlib.sha256(guard.raw(path)).hexdigest() == guard.AUTHORITY[path.name],
                  'original_registry_identity')
    sys.path.insert(0, str(path.parent))
    registry = load(path, '_actual_receiver_registry')
    state = registry.refresh()
    rows = [row for row in state['deliveries']
            if row.get('delivery_identity') == signed['delivery_identity']
            and row.get('manifest_sha256') == MANIFEST_SHA]
    guard.require(len(rows) == 1 and rows[0].get('canonical_accepted') is True
                  and rows[0].get('acceptance_evidence_sha256') == SIG_SHA,
                  'unique_actual_registry_consumption')
    config = guard.decode(guard.raw(OUT / 'receiver-config.proposed.json'))
    context = guard.validate(ROOT, config['operating_resource_revision'])
    signature, event = guard.actor(ROOT, context)
    guard.require(signature == guard.reference(ROOT, SIG)
                  and guard.decode(event) == rows[0], 'original_actor_gate')
    guard.freeze(OUT / 'registry-event.json', rows[0])
    receipt = dict(schema_version='receiver_qualification_consumption_r2_v1',
        manifest=context['revision']['manifest'], signature=signature,
        registry_readback=guard.reference(ROOT, OUT / 'registry-event.json'),
        independent_candidate_qualified=True, deployed=False, economic_allocation=False,
        economic_acceptance=False, full_mission_acceptance=False)
    guard.freeze(OUT / 'actor-receipt.json', receipt)
    print(json.dumps(dict(actor_receipt=guard.reference(ROOT, OUT / 'actor-receipt.json'),
                          registry_event_id=rows[0]['event_id'], candidate_qualified=True,
                          deployed=False, economic_acceptance=False)))


if __name__ == '__main__':
    main()
