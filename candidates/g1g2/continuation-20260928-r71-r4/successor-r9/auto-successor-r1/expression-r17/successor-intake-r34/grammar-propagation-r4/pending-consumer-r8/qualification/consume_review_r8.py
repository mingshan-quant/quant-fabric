"""Read an actual native verdict and original canonical event; never sign."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import scoped_review_r8 as Q


def main(phase):
    guard, relay, runner, resource, target, request_ref = Q.validate(phase, observe=True)
    run_id, target_path = Q.PHASES[phase]
    folder = Q.HERE / 'native' / phase
    debit = guard.decode(guard.checked(Q.ROOT, guard.reference(Q.ROOT, Q.intent(phase))))
    Q.require(debit['authorization_ref'] == 'manifest-sha256:' + target['sha256']
        and debit['resource_revision'] == guard.reference(Q.ROOT, Q.RESOURCE)
        and debit['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'actual_scoped_debit')
    template = guard.decode(guard.checked(Q.ROOT, guard.NATIVE_TEMPLATE))['args'].copy()
    for flag, wanted in (('--max-turns', '24'), ('--run-budget', '300'), ('--timeout', '330')):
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
    _, _, proof = runner.inline_capture(Q.ROOT, folder, invocation)
    Q.require(proof == guard.decode(guard.raw(folder / 'capture-proof.json')),
        'original_capture_recomputed')
    execution = proof['execution']
    Q.require(execution['reason'] == 'exited' and execution['raw_complete'] is True
        and execution['native_exit_code'] in (0, 1)
        and execution.get('error') is None and execution.get('wrapper_signal') is None,
        'real_terminal_not_timeout')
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
    factory = Q.module(Q.INTAKE / 'installed_sources34.py',
        'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
    identity = Q.module(Q.ROOT / factory.ORIGINAL_IDENTITY, factory.ORIGINAL_IDENTITY_SHA)
    h, accepted_reader = identity.original(Q.ROOT)
    registry = identity.authority_registry(Q.ROOT,
        {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    signature, event_raw = accepted_reader._accepted(h, registry, Q.ROOT, target_path)
    signed = guard.decode(guard.checked(Q.ROOT, signature))
    Q.require(signed['reviewed_by'] == 'cloud-hub-01 / Hermes'
        and signed['manifest_sha256'] == target['sha256']
        and signed['decision'] in ('ACCEPTED', 'ACCEPTED_WITH_NOTES')
        and datetime.fromisoformat(signed['reviewed_at']) >= datetime.fromisoformat(debit['at']),
        'genuine_new_actor_signature')
    for level in ('p0', 'p1', 'p2'):
        path = Path(signed[level + '_snapshot_path'])
        Q.require(path.parent == Q.ROOT / '15_hub_acceptance/review_snapshots',
            'original_snapshot_custody')
        guard.checked(Q.ROOT, dict(path=str(path.relative_to(Q.ROOT)),
            sha256=signed[level + '_snapshot_sha256']))
    event_path = Q.HERE.parent / 'deployment' / ('accepted' if phase == 'qualification' else 'runtime-accepted') / 'registry-event.json'
    event_path.parent.mkdir(parents=True, exist_ok=True)
    guard.freeze(event_path, event_raw)
    actor_path = event_path.with_name('actor-receipt.json')
    actor = dict(schema_version='research_supply_migration_acceptance_v1',
        signature=signature, registry_readback=guard.reference(Q.ROOT, event_path))
    guard.freeze(actor_path, actor)
    receipt = dict(actor_receipt=guard.reference(Q.ROOT, actor_path),
        manifest=target, resource=debit['resource_revision'],
        native_capture=proof['files']['receipt'],
        registry_event_id=guard.decode(event_raw)['event_id'],
        consumer=guard.reference(Q.ROOT, Path(__file__).resolve()),
        builder_signing=False, economic_dispatch=False, economic_acceptance=False,
        original_failures_and_charges_preserved=True)
    guard.freeze(folder / 'consumption.json', receipt)
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=tuple(Q.PHASES), required=True)
    main(parser.parse_args().phase)

