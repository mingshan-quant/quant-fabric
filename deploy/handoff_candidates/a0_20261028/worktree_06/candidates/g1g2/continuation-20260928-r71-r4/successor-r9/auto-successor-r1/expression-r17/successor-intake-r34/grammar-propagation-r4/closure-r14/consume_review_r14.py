"""Read an actual native verdict and original canonical event; never sign."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import importlib.util

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent


def load_terminal():
    path = HERE.parent / 'receiver-terminal-r14/retire_epoch_r14.py'
    expected = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
        'g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/'
        'successor-intake-r34/grammar-propagation-r4/closure-r14')
    if HERE != expected or HERE.resolve() != HERE or path.resolve() != path:
        raise ValueError('closure_r14:actual_Hub_namespace')
    # Authenticate code bytes with the frozen target before executing the helper.
    manifest_path = HERE / 'qualification/manifest.json'
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError('closure_r14:duplicate_key')
            out[key] = value
        return out
    with manifest_path.open('rb') as stream:
        raw = stream.read(2097153)
    if len(raw) > 2097152 or manifest_path.resolve() != manifest_path:
        raise ValueError('closure_r14:physical_bounded_manifest')
    manifest = json.loads(raw, object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
    reference = manifest['candidate_sources']['receiver_terminal_r14']
    with path.open('rb') as stream:
        body = stream.read(2097153)
    if (len(body) > 2097152 or reference != dict(
        path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(body).hexdigest())):
        raise ValueError('closure_r14:terminal_candidate_pin')
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_file_location('_closure_r14_terminal', path))
    exec(compile(body, str(path), 'exec', dont_inherit=True), module.__dict__)
    return module


def require(ok, why):
    if not ok:
        raise ValueError('closure_r14:' + why)



def recorded_native(proof, result):
    execution = proof['execution']
    require(execution['reason'] == 'exited' and execution['raw_complete'] is True
        and type(execution['native_exit_code']) is int
        and execution['native_exit_code'] in (0, 1)
        and execution.get('error') is None and execution.get('wrapper_signal') is None,
        'new_qualification_must_have_complete_native_record')
    require(type(result) is dict and type(result.get('text')) is str
        and bool(result['text'].strip()), 'recorded_final_result_required')
    # Historical refusal words are not the new target's canonical decision.
    return dict(native_exit_code=execution['native_exit_code'],
        native_success=proof['native_success'])


def check_current_actor(signed, target, debit):
    require(type(signed) is dict
        and signed.get('reviewed_by') == 'cloud-hub-01 / Hermes'
        and signed.get('manifest_sha256') == target['sha256']
        and signed.get('decision') in ('ACCEPTED', 'ACCEPTED_WITH_NOTES')
        and datetime.fromisoformat(signed['reviewed_at']).tzinfo is not None
        and datetime.fromisoformat(debit['at']).tzinfo is not None
        and datetime.fromisoformat(debit['at']) <= datetime.fromisoformat(signed['reviewed_at'])
            <= datetime.now().astimezone(),
        'genuine_new_actor_signature')


def main(phase, verify_only=False):
    require(phase == 'qualification', 'qualification_only')
    R = load_terminal()
    Q = R.legacy_driver(ROOT)
    guard, relay, runner, oldguard = Q.helpers()
    resource_ref = R.ref(ROOT, R.REVIEW_RESOURCE)
    resource = R.validate_resource(ROOT, resource_ref)
    target_path = ROOT / R.REVIEW / 'qualification/manifest.json'
    target = R.ref(ROOT, target_path.relative_to(ROOT))
    manifest = R.decode(R.read(target_path))
    require(manifest['registry_role'] == 'CURRENT_FROZEN_DELIVERY'
        and manifest['scope'] == 'EXACT_POST_REGISTRATION_TERMINAL_ONLY'
        and manifest['applicability'] ==
            'THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT; TRANSPORT_IS_NOT_RELEASED'
        and manifest['scoped_review_resource'] == resource
        and manifest['scoped_review_resource_reference'] == resource_ref
        and manifest['historical_qualification'] == resource['historical_qualification']
        and manifest['recovery_contract'] == resource['recovery_contract']
        and manifest['no_runtime_authority'] is True
        and manifest['source24_changed'] is False
        and manifest['candidate_sources'] == {'receiver_terminal_r14':
            R.ref(ROOT, R.OWNED / 'retire_epoch_r14.py')}, 'actual_frozen_scope')
    rows = manifest['files']
    require(0 < len(rows) <= 96 and len({row['path'] for row in rows}) == len(rows),
        'bounded_files')
    file_refs = []
    for row in rows:
        reference = {key: row[key] for key in ('path', 'sha256')}
        body = guard.checked(ROOT, reference)
        require(type(row['bytes']) is int and row['bytes'] == len(body), 'file_bytes')
        # This review cannot require its own future capture/signature/consumption.
        path = Path(row['path'])
        require(not path.is_relative_to(R.REVIEW / 'native')
            and not path.is_relative_to(R.REVIEW / 'qualification/accepted')
            and not path.is_relative_to(R.NEW_INTENT.parent.parent.parent),
            'no_own_future_proof_prereview')
        file_refs.append(reference)
    request_ref = R.ref(ROOT, R.REVIEW / 'request.txt')
    require(all(item in file_refs for item in (
        request_ref, resource['driver'], resource['owner_source'], resource['sop_source'],
        resource_ref, R.ref(ROOT, Path(__file__).relative_to(ROOT)),
        R.ref(ROOT, R.OWNED / 'retire_epoch_r14.py'),
        {'path': str(R.LEGACY_DRIVER), 'sha256': R.LEGACY_DRIVER_SHA})),
        'request_consumer_driver_and_terminal_bound')
    historical_refs = R.historical_references(ROOT, resource)
    historical_resource65 = guard.decode(guard.checked(ROOT,
        resource['historical_qualification']['resource']))
    prepared_v1 = guard.decode(guard.checked(ROOT, resource['superseded_unspent_resource']))
    prior = guard.decode(guard.checked(ROOT, historical_resource65['prior_prepared_resource']))
    inventory = oldguard.inventory(ROOT)
    historical64 = {item['path']: inventory[item['path']]
        for item in resource['historical_intents']
        if item['path'] != str(R.OLD_REVIEW_INTENT)}
    expected64, recovery = Q.historical_64(guard, prior, historical64)
    require(resource['historical_intents'] == sorted([
        *expected64, resource['historical_qualification']['intent']], key=lambda item: item['path'])
        and recovery == resource['recovery_contract'], 'full_original_h64_custody')
    old_folder = ROOT / R.OLD_REVIEW / 'native/qualification'
    old_invocation = guard.decode(guard.raw(old_folder / 'invocation.json'))
    _, _, old_proof = runner.inline_capture(ROOT, old_folder, old_invocation)
    require(old_proof == guard.decode(guard.checked(ROOT,
        resource['historical_qualification']['capture'])), 'whole_old65_capture_recomputed')
    run_id = R.RUN_ID
    folder = HERE / 'native' / phase
    intent_path = ROOT / R.NEW_INTENT
    debit = guard.decode(guard.checked(ROOT, R.ref(ROOT, R.NEW_INTENT)))
    scope = manifest['receiver_terminal_r14']
    proof63 = R.fenced_baseline(ROOT, R.load_helper(ROOT))
    R.exact_native_inventory(ROOT, inventory, proof63, dict(
        qualified_native_intent=scope['qualified_native_intent'],
        failed_h64=scope['failed_h64'],
        retired_old_runtime_intent_path=scope['retired_old_runtime_intent_path'],
        recovery_contract=scope['recovery_contract'],
        historical_qualification=scope['historical_qualification'],
        qualified_resource_revision=resource_ref, qualification={'manifest': target}))
    require(debit['authorization_ref'] == 'manifest-sha256:' + target['sha256']
        and debit['resource_revision'] == resource_ref
        and debit['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'actual_scoped_debit')
    template = guard.decode(guard.checked(ROOT, guard.NATIVE_TEMPLATE))['args'].copy()
    for flag, wanted in (('--max-turns', '32'), ('--run-budget', '240'), ('--timeout', '270')):
        require(template.count(flag) == 1, 'original_flag')
        template[template.index(flag) + 1] = wanted
    request = guard.checked(ROOT, request_ref)
    args, unit = runner.inline_arguments(ROOT, folder, template, request.decode(),
        debit['authorization_ref'], run_id, 32)
    invocation = dict(args=args, template=guard.NATIVE_TEMPLATE,
        request_sha256=relay.sha(request), automatic_from_settlement=False)
    require(debit['unit'] == unit
        and invocation == guard.decode(guard.raw(folder / 'invocation.json'))
        and invocation == guard.decode(guard.raw(intent_path.parent / 'invocation.json')),
        'original_complete_invocation')
    _, native_result, proof = runner.inline_capture(ROOT, folder, invocation)
    require(proof == guard.decode(guard.raw(folder / 'capture-proof.json')),
        'original_capture_recomputed')
    native_record = recorded_native(proof, native_result)
    require(proof['native_success'] is (proof['execution']['native_exit_code'] == 0),
        'native_success_consistency')
    require(proof['binding']['task_id'] == guard.MISSION
        and proof['binding']['run_id'] == run_id
        and proof['binding']['authorization_ref'] == debit['authorization_ref'],
        'native_scope_binding')
    for name, reference in proof['files'].items():
        if name in ('stdout', 'stderr'):
            require(set(reference) == {'path', 'sha256'}, 'raw_stream_reference')
            stream_path = guard.physical(ROOT, reference['path'])
            require(stream_path.is_relative_to(folder / 'capture')
                and stream_path.name == name + '.raw', 'raw_stream_custody')
            raw = guard.raw(stream_path, 8388608)
            require(hashlib.sha256(raw).hexdigest() == reference['sha256'], 'raw_stream_hash')
        else:
            guard.checked(ROOT, reference)
    outcome = guard.decode(guard.raw(folder / 'outcome.json'))
    require(outcome['receipt'] == proof['files']['receipt']
        and outcome['independent_text'] == native_result['text']
        and outcome['status'] == ('NATIVE_SUCCESS_NOT_ACCEPTANCE'
            if proof['native_success'] else 'NATIVE_FAILURE_PRESERVED')
        and all(outcome[key] is False for key in (
            'signature_checked', 'automatic_retry', 'registration')), 'new_outcome_exact')
    # Authority is read only after the complete new native capture has been verified.
    factory = Q.module(Q.BASE / 'installed_sources34.py',
        'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
    identity = Q.module(ROOT / factory.ORIGINAL_IDENTITY, factory.ORIGINAL_IDENTITY_SHA)
    h, accepted_reader = identity.original(ROOT)
    registry = identity.authority_registry(ROOT,
        {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    signature, event_raw = accepted_reader._accepted(h, registry, ROOT, target_path)
    signed = guard.decode(guard.checked(ROOT, signature))
    check_current_actor(signed, target, debit)
    snapshots = []
    for level in ('p0', 'p1', 'p2'):
        path = Path(signed[level + '_snapshot_path'])
        require(path.parent == ROOT / '15_hub_acceptance/review_snapshots',
            'original_snapshot_custody')
        reference = dict(path=str(path.relative_to(ROOT)),
            sha256=signed[level + '_snapshot_sha256'])
        guard.checked(ROOT, reference)
        snapshots.append(reference)
    event_path = target_path.parent / 'accepted' / 'registry-event.json'
    actor_path = event_path.with_name('actor-receipt.json')
    event_ref = dict(path=str(event_path.relative_to(ROOT)), sha256=relay.sha(event_raw))
    actor = dict(schema_version='research_supply_migration_acceptance_v1',
        signature=signature, registry_readback=event_ref)
    actor_ref = dict(path=str(actor_path.relative_to(ROOT)), sha256=relay.sha(guard.encoded(actor)))
    receipt = dict(actor_receipt=actor_ref,
        manifest=target, resource=debit['resource_revision'],
        native_capture=proof['files']['receipt'],
        **native_record,
        registry_event_id=guard.decode(event_raw)['event_id'],
        consumer=guard.reference(ROOT, Path(__file__).resolve()),
        builder_signing=False, economic_dispatch=False, economic_acceptance=False,
        original_failures_and_charges_preserved=True)
    consumption = folder / 'consumption.json'
    if verify_only:
        require(guard.checked(ROOT, event_ref) == event_raw
            and guard.checked(ROOT, actor_ref) == guard.encoded(actor)
            and guard.raw(consumption) == guard.encoded(receipt),
            'complete_consumption_chain_readback')
        chain = [target, signature, debit['resource_revision'], request_ref,
            guard.reference(ROOT, Path(__file__).resolve()),
            resource['driver'],
            guard.reference(ROOT, intent_path),
            guard.reference(ROOT, folder/'invocation.json'),
            guard.reference(ROOT, intent_path.parent/'invocation.json'),
            guard.reference(ROOT, folder/'capture-proof.json'),
            guard.reference(ROOT, consumption), event_ref, actor_ref,
            *snapshots, *proof['files'].values(),
            guard.reference(ROOT, folder/'request.txt'),
            guard.reference(ROOT, folder/'outcome.json'),
            resource['owner_source'], resource['sop_source'], resource['prior_prepared_resource'],
            resource['superseded_unspent_resource'],
            prepared_v1['driver'],
            historical_resource65['upper_config'], historical_resource65['prior_prepared_resource'],
            *file_refs, *historical_refs]
        chain = list({item['path']: item for item in chain}.values())
        require(len(chain) <= 256, 'bounded_complete_history_chain')
        print(json.dumps(dict(verified_consumption=True, receipt=receipt, chain=chain), ensure_ascii=False))
    else:
        event_path.parent.mkdir(parents=True, exist_ok=True)
        guard.freeze(event_path, event_raw)
        guard.freeze(actor_path, actor)
        guard.freeze(consumption, receipt)
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=('qualification',), required=True)
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    main(args.phase, args.verify_only)
