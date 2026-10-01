"""Read an actual native verdict and original canonical event; never sign."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import scoped_review_r13 as Q


def recorded_native(proof, result):
    execution = proof['execution']
    Q.require(execution['reason'] == 'exited' and execution['raw_complete'] is True
        and execution['native_exit_code'] in (0, 1)
        and execution.get('error') is None and execution.get('wrapper_signal') is None,
        'new_qualification_must_have_complete_native_record')
    Q.require(type(result) is dict and type(result.get('text')) is str
        and bool(result['text'].strip()), 'recorded_final_result_required')
    # Historical refusal words are not the new target's canonical decision.
    return dict(native_exit_code=execution['native_exit_code'],
        native_success=proof['native_success'])


def check_current_actor(signed, target, debit):
    Q.require(type(signed) is dict
        and signed.get('reviewed_by') == 'cloud-hub-01 / Hermes'
        and signed.get('manifest_sha256') == target['sha256']
        and signed.get('decision') in ('ACCEPTED', 'ACCEPTED_WITH_NOTES')
        and datetime.fromisoformat(signed['reviewed_at']) >= datetime.fromisoformat(debit['at']),
        'genuine_new_actor_signature')


def main(phase, verify_only=False):
    guard, relay, runner, resource, target, request_ref = Q.validate(phase, observe=True)
    run_id = Q.purpose(phase)['run_id']
    target_path = Q.ROOT / Q.purpose(phase)['target_path']
    folder = Q.HERE / 'native' / phase
    debit = guard.decode(guard.checked(Q.ROOT, guard.reference(Q.ROOT, Q.intent(phase))))
    Q.require(debit['authorization_ref'] == 'manifest-sha256:' + target['sha256']
        and debit['resource_revision'] == guard.reference(Q.ROOT, Q.RESOURCE)
        and debit['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'actual_scoped_debit')
    template = guard.decode(guard.checked(Q.ROOT, guard.NATIVE_TEMPLATE))['args'].copy()
    for flag, wanted in (('--max-turns', '24'), ('--run-budget', '240'), ('--timeout', '270')):
        template[template.index(flag) + 1] = wanted
    request = guard.checked(Q.ROOT, request_ref)
    args, unit = runner.inline_arguments(Q.ROOT, folder, template, request.decode(),
        debit['authorization_ref'], run_id, 24)
    invocation = dict(args=args, template=guard.NATIVE_TEMPLATE,
        request_sha256=relay.sha(request), automatic_from_settlement=False)
    Q.require(debit['unit'] == unit
        and invocation == guard.decode(guard.raw(folder / 'invocation.json'))
        and invocation == guard.decode(guard.raw(Q.intent(phase).parent / 'invocation.json')),
        'original_complete_invocation')
    _, native_result, proof = runner.inline_capture(Q.ROOT, folder, invocation)
    Q.require(proof == guard.decode(guard.raw(folder / 'capture-proof.json')),
        'original_capture_recomputed')
    native_record = recorded_native(proof, native_result)
    Q.require(proof['binding']['task_id'] == guard.MISSION
        and proof['binding']['run_id'] == run_id
        and proof['binding']['authorization_ref'] == debit['authorization_ref'],
        'native_scope_binding')
    for name, reference in proof['files'].items():
        if name in ('stdout', 'stderr'):
            Q.require(set(reference) == {'path', 'sha256'}, 'raw_stream_reference')
            stream_path = guard.physical(Q.ROOT, reference['path'])
            Q.require(stream_path.is_relative_to(folder / 'capture')
                and stream_path.name == name + '.raw', 'raw_stream_custody')
            raw = guard.raw(stream_path, 8388608)
            Q.require(hashlib.sha256(raw).hexdigest() == reference['sha256'], 'raw_stream_hash')
        else:
            guard.checked(Q.ROOT, reference)
    factory = Q.module(Q.BASE / 'installed_sources34.py',
        'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
    identity = Q.module(Q.ROOT / factory.ORIGINAL_IDENTITY, factory.ORIGINAL_IDENTITY_SHA)
    h, accepted_reader = identity.original(Q.ROOT)
    registry = identity.authority_registry(Q.ROOT,
        {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    signature, event_raw = accepted_reader._accepted(h, registry, Q.ROOT, target_path)
    signed = guard.decode(guard.checked(Q.ROOT, signature))
    check_current_actor(signed, target, debit)
    snapshots = []
    for level in ('p0', 'p1', 'p2'):
        path = Path(signed[level + '_snapshot_path'])
        Q.require(path.parent == Q.ROOT / '15_hub_acceptance/review_snapshots',
            'original_snapshot_custody')
        reference = dict(path=str(path.relative_to(Q.ROOT)),
            sha256=signed[level + '_snapshot_sha256'])
        guard.checked(Q.ROOT, reference)
        snapshots.append(reference)
    event_path = target_path.parent / 'accepted' / 'registry-event.json'
    actor_path = event_path.with_name('actor-receipt.json')
    event_ref = dict(path=str(event_path.relative_to(Q.ROOT)), sha256=relay.sha(event_raw))
    actor = dict(schema_version='research_supply_migration_acceptance_v1',
        signature=signature, registry_readback=event_ref)
    actor_ref = dict(path=str(actor_path.relative_to(Q.ROOT)), sha256=relay.sha(guard.encoded(actor)))
    receipt = dict(actor_receipt=actor_ref,
        manifest=target, resource=debit['resource_revision'],
        native_capture=proof['files']['receipt'],
        **native_record,
        registry_event_id=guard.decode(event_raw)['event_id'],
        consumer=guard.reference(Q.ROOT, Path(__file__).resolve()),
        builder_signing=False, economic_dispatch=False, economic_acceptance=False,
        original_failures_and_charges_preserved=True)
    consumption = folder / 'consumption.json'
    if verify_only:
        Q.require(guard.checked(Q.ROOT, event_ref) == event_raw
            and guard.checked(Q.ROOT, actor_ref) == guard.encoded(actor)
            and guard.raw(consumption) == guard.encoded(receipt),
            'complete_consumption_chain_readback')
        chain = [target, signature, debit['resource_revision'], request_ref,
            guard.reference(Q.ROOT, Path(__file__).resolve()),
            guard.reference(Q.ROOT, Q.HERE/'scoped_review_r13.py'),
            guard.reference(Q.ROOT, Q.intent(phase)),
            guard.reference(Q.ROOT, folder/'invocation.json'),
            guard.reference(Q.ROOT, Q.intent(phase).parent/'invocation.json'),
            guard.reference(Q.ROOT, folder/'capture-proof.json'),
            guard.reference(Q.ROOT, consumption), event_ref, actor_ref,
            *snapshots, *proof['files'].values()]
        print(json.dumps(dict(verified_consumption=True, receipt=receipt, chain=chain), ensure_ascii=False))
    else:
        event_path.parent.mkdir(parents=True, exist_ok=True)
        guard.freeze(event_path, event_raw)
        guard.freeze(actor_path, actor)
        guard.freeze(consumption, receipt)
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=tuple(Q.PHASES), required=True)
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    main(args.phase, args.verify_only)
