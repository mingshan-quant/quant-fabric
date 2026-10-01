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


def legacy_main():
    if sys.platform != 'linux' or not HERE.is_relative_to(ROOT / '04_reports'):
        raise ValueError('actual_authorized_Hub')
    guard = load(HERE / 'bounded_receiver_resource34_r2.py', '_receiver_guard_r2')
    guard.require(hashlib.sha256(guard.raw(SIG)).hexdigest() == SIG_SHA, 'actual_actor_bytes')
    signed = guard.decode(guard.raw(SIG))
    guard.require(signed['reviewed_by'] == 'cloud-hub-01 / Hermes'
                  and signed['manifest_path'] == str(OUT / 'manifest.json')
                  and signed['manifest_sha256'] == MANIFEST_SHA
                  and signed['decision'] in {'ACCEPTED', 'ACCEPTED_WITH_NOTES'}, 'actual_actor_scope')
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


def main(epoch_config=None, epoch_config_sha256=None, signature=None, signature_sha256=None):
    global OUT, MANIFEST_SHA, SIG, SIG_SHA
    if epoch_config is None:
        print(json.dumps(dict(status='INERT_REAL_INDEPENDENT_EPOCH_SIGNATURE_REQUIRED', paid_calls=0)))
        return
    if (epoch_config.resolve() != epoch_config or not epoch_config.is_relative_to(HERE.parent / 'freeze')
            or epoch_config.name != 'receiver-config.proposed.json' or epoch_config.stat().st_size > 2097152):
        raise ValueError('epoch_consumer_config_scope')
    data = epoch_config.read_bytes()
    if len(data) > 2097152 or hashlib.sha256(data).hexdigest() != epoch_config_sha256:
        raise ValueError('explicit_epoch_config_pin')
    config = json.loads(data)
    if 'receiving_epoch' not in config or 'receiving_continuation' in config:
        raise ValueError('epoch_consumer_mode')
    OUT, SIG, SIG_SHA = epoch_config.parent, signature, signature_sha256
    MANIFEST_SHA = config['engineering_manifest']['sha256']
    if config['engineering_manifest']['path'] != str((OUT / 'manifest.json').relative_to(ROOT)):
        raise ValueError('epoch_consumer_manifest')
    if signature is None or signature_sha256 is None:
        raise ValueError('explicit_independent_signature')
    guard = load(HERE / 'bounded_receiver_resource34_r2.py', '_epoch_consumer_preflight')
    if config['operating_resource_guard'] != guard.reference(ROOT, HERE / 'bounded_receiver_resource34_r2.py'):
        raise ValueError('epoch_consumer_guard')
    context = guard.validate(ROOT, config['operating_resource_revision'])
    if config != guard.actual_config(context, config['operating_resource_revision']):
        raise ValueError('epoch_consumer_target')
    if signature.resolve() != signature or signature.parent != ROOT / '15_hub_acceptance':
        raise ValueError('epoch_original_signature_scope')
    legacy_main()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--epoch-config', type=Path)
    parser.add_argument('--epoch-config-sha256')
    parser.add_argument('--signature', type=Path)
    parser.add_argument('--signature-sha256')
    args = parser.parse_args()
    main(args.epoch_config, args.epoch_config_sha256, args.signature, args.signature_sha256)
