"""Prepare an inert same-event receiver; no launch, signing or active config edit."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import types

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'receiver-freeze-r2'
STATE = ROOT / '09_configs/research_settlement_receiver_state'
EVENT = '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e'
OLD_CONFIG_SHA = 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
OLD_RELAY_SHA = '47005ecde50b2eea10798ad09f6595f6b63c90967a33649dfd2ce724d26e74d5'
SOURCE_SHA = 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'
REVISION = STATE / 'resource-revisions/receiver-source-r34-r2/revision.json'


def require(ok, why):
    if not ok:
        raise ValueError('freeze_receiver34:' + why)


def read(path):
    require(path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        data = stream.read(2097153)
    require(len(data) <= 2097152, 'bounded_file')
    return data


def ref(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(read(path)).hexdigest())


def enc(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def freeze(path, value):
    data = value if isinstance(value, bytes) else enc(value)
    path.parent.mkdir(mode=0o700 if path.is_relative_to(STATE) else 0o755,
                      parents=True, exist_ok=True)
    require(path.resolve() == path, 'physical_output')
    if path.exists():
        require(read(path) == data, 'immutable_output')
    else:
        with path.open('xb') as stream:
            if path.is_relative_to(STATE):
                os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return ref(path)


def module(path, pin=None):
    data = read(path)
    if pin is not None:
        require(hashlib.sha256(data).hexdigest() == pin, 'module_pin')
    value = types.ModuleType(path.stem)
    value.__file__ = str(path)
    exec(compile(data, str(path), 'exec'), value.__dict__)
    return value


def prepare():
    require(ROOT.resolve() == ROOT and HERE.is_relative_to(ROOT / '04_reports'), 'Hub_only')
    config_path = ROOT / '09_configs/research_settlement_receiver.json'
    old = json.loads(read(config_path))
    require(ref(config_path)['sha256'] == OLD_CONFIG_SHA, 'unchanged_active_config')
    require(ref(ROOT / '10_scripts/research_settlement_relay.py')['sha256'] == OLD_RELAY_SHA,
            'unchanged_active_relay')
    if (OUT / 'manifest.json').exists():
        manifest_ref = ref(OUT / 'manifest.json')
        manifest = json.loads(read(OUT / 'manifest.json'))
        for row in manifest['files']:
            require(ref(ROOT / row['path']) == {k: row[k] for k in ('path', 'sha256')},
                    'recovery_frozen_ref')
        resource_ref = freeze(REVISION, dict(
            schema_version='receiver_source_continuation_resource_v1', manifest=manifest_ref,
            **manifest['receiver_operating_resource']))
        config = manifest['receiver_operating_config']
        actual = dict(config, engineering_manifest=manifest_ref, operating_resource_revision=resource_ref,
                      pinned_inputs=config['pinned_inputs'] + [manifest_ref, resource_ref])
        actual_ref = freeze(OUT / 'receiver-config.proposed.json', actual)
        require(datetime.now(timezone.utc) < datetime.fromisoformat(actual['expires_at']),
                'recovery_upper_window')
        print(json.dumps(dict(manifest=manifest_ref, resource=resource_ref,
            proposed_config=actual_ref, recovery='IMMUTABLE_EXISTING_PREPARATION',
            candidate_registered=False, active_config_changed=False)))
        return
    original = STATE / EVENT
    event_ref, received_ref = ref(original / 'event.json'), ref(original / 'received.json')
    event = json.loads(read(original / 'event.json'))
    require(event['event_id'] == EVENT and not (original / 'config.json').exists()
            and not (original / 'launch-intent.json').exists(), 'actual_missing_config_event_not_rewritten')
    source_path = HERE.parent / 'predecessor-source-r35/review/manifest.json'
    source_ref = ref(source_path)
    require(source_ref['sha256'] == SOURCE_SHA, 'current_source35')
    source_reader = module(HERE / 'installed_sources34.py',
                           'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
    _, proof = source_reader.installed(ROOT, source_path, SOURCE_SHA)
    freeze(OUT / 'accepted-source-readback.json', proof)
    retained = HERE.parent.parent / 'choices-compat-r16/operating_resource.py'
    guard = module(retained, 'b0d68e61cc504158039bdfa64774ffbabc026f3e86bfcb75cea0f502f07fbf50')
    inventory = guard.inventory(ROOT)
    require(len(inventory) == 52, 'all52_debits_preserved')
    history = [ref(ROOT / path) for path in sorted(inventory)]
    history_ref = freeze(OUT / 'historical-intents52.json', history)
    upper_ref = freeze(OUT / 'active-config.preimage.json', read(config_path))
    old_relay = freeze(OUT / 'research_settlement_relay.preimage.py', read(ROOT / '10_scripts/research_settlement_relay.py'))
    adapter = module(HERE / 'qualification_adapter34.py',
                     'cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a')
    a1 = freeze(OUT / 'a1-current-source.json', adapter.engineering_projection(source_ref, proof['source_pins']))
    old_template_ref = old['governance_invocation']
    require(old_template_ref == old['acceptor_invocation']
            and ref(ROOT / old_template_ref['path']) == old_template_ref, 'native_template_origin')
    native_template = json.loads(read(ROOT / old_template_ref['path']))
    for flag, value in (('--run-budget', '240'), ('--timeout', '270'), ('--max-turns', '24')):
        require(native_template['args'].count(flag) == 1, 'unique_native_template_flag')
        native_template['args'][native_template['args'].index(flag) + 1] = value
    native_template['purpose'] = 'THREE_FINITE_RECEIVER_ROLES_NO_PERMISSION_CHANGE_OR_ECONOMIC_GRANT'
    native_ref = freeze(OUT / 'native-invocation.json', native_template)
    refs = dict(
        runner=ref(HERE / 'runner-fresh-process-r36/research_settlement_runner_r36.py'),
        relay=ref(HERE / 'relay-continuation-r37/research_settlement_relay_r37.py'),
        choices_contract=ref(HERE / 'choices_contract34.py'),
        operating_resource_guard=ref(HERE / 'bounded_receiver_resource34_r2.py'),
        intake_helper=ref(HERE / 'prepare_native_intake34.py'),
        qualification_adapter=ref(HERE / 'qualification_adapter34.py'),
        policy_template=ref(HERE / 'template-current34.json'), release=source_ref,
        evidence_index=old['evidence_index'], research_feedback=old['research_feedback'],
        governance_invocation=native_ref, acceptor_invocation=native_ref)
    mode = dict(schema_version='settlement_receiving_continuation37_v1',
                context_name='receiver-source-r34', original_event=event_ref, original_received=received_ref)
    deadline = old['expires_at']
    require(datetime.now(timezone.utc) < datetime.fromisoformat(deadline), 'actual_upper_not_expired')
    authorization = dict(old['authorization'], native_max_calls=55)
    config = dict(schema_version=old['schema_version'], enabled=True, max_events=old['max_events'],
                  expires_at=deadline, authorization=authorization,
                  eligible_predecessors=[event['policy']], include_registered_descendants=False,
                  repair_instructions=[], reports=str((OUT / 'runs').relative_to(ROOT)),
                  native_query_transport='literal_argv_v1',
                  receiving_continuation=mode, **refs)
    config['pinned_inputs'] = list({r['path']: r for r in refs.values()}.values())
    config_ref = freeze(OUT / 'receiver-config.snapshot.json', config)
    context = original / 'repairs/receiver-source-r34'
    short = EVENT[:20] + '-receiver-source-r34'
    purpose = lambda control, role, run: dict(control=str(control.relative_to(ROOT)), role=role,
        run_id=run, wrapper_unit='qf-settlement-' + EVENT[:24] + '-receiver-source-r34.service',
        max_turns=24, seconds=240, timeout=270)
    purposes = {
        'qualification': purpose(STATE / hashlib.sha256(b'receiver-source-r34-qualification').hexdigest() /
                                  'repairs/receiver-source-r34-qualification',
                                  'acceptor', 'receiver-source-r34-qual'),
        'governance': purpose(context, 'governance', short + '-gov'),
        'acceptor': purpose(context, 'acceptor', short + '-qual')}
    purposes['qualification']['wrapper_unit'] = 'qf-source-qualification.service'
    runtime_inputs = list({r['path']: r for r in [*refs.values(), ref(HERE / 'freeze_receiver34_r2.py'),
        ref(HERE / 'qualify_receiver34_r2.py'), ref(HERE / 'deploy_receiver34_r2.py'),
        ref(HERE.parent / 'rollout-r18/resource_runtime.py'),
        ref(OUT / 'qualification-request.txt')]}.values())
    resource_body = dict(created_at=datetime.now(timezone.utc).isoformat(), expires_at=deadline,
        owner_source=old['authorization']['source'], upper_config=upper_ref,
        source_manifest=source_ref, historical_intents=history_ref, purposes=purposes,
        limits=dict(historical_debits=52, additional_calls=3, global_total=55, parallel=1, paid_retries=0),
        configuration=config_ref, runtime_inputs=runtime_inputs,
        quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
        economic_allocation=False)
    scope = dict(source_manifest=source_ref, intake_helper=refs['intake_helper'],
        source_factory=ref(HERE / 'installed_sources34.py'),
        qualification_adapter=refs['qualification_adapter'], a1_qualification=a1,
        policy_template=refs['policy_template'])
    inputs = [*runtime_inputs, *scope.values(), event_ref, received_ref, config_ref, history_ref,
              resource_body['owner_source'], resource_body['upper_config'], old_relay,
              ref(OUT / 'accepted-source-readback.json'), old_template_ref]
    evidence_files = [
        'independent-receiver-review-r38/INDEPENDENT_SCOPE_FINAL.md',
        'independent-receiver-review-r38/R36_FINAL_BOUNDED_ADDENDUM.md',
        'independent-receiver-review-r38/FINAL_LITERAL_DATA_DELTA.md',
        'independent-receiver-review-r38/FINAL_ENTRY_PATH_R2.md',
        'independent-receiver-review-r38/evidence-p1-recheck.json',
        'independent-receiver-review-r38/deployment-final-recheck-evidence.json',
        'independent-receiver-review-r38/runner-final-recheck-evidence.json',
        'guard-hub-literal-data-fix.log', 'choices-hub35.log',
        'inline-hub-literal-data-fix.log', 'run_hub_inline36.py',
        'test_bounded_resource34.py', 'test_choices34.py',
        'runner-fresh-process-r36/verify36.py',
        'runner-fresh-process-r36/verification36-20261001T030845299768Z/verification.json',
    ]
    evidence_files += ['runner-fresh-process-r36/' + name for name in (
        'test_runner36.py', 'test_receiving36.py', 'test_protocol36.py',
        'test_side_effect36.py', 'test_inline36.py')]
    evidence_files += ['runner-fresh-process-r36/verification36-20261001T030845299768Z/' + name
                      for name in ('test_runner36.py.log', 'test_receiving36.py.log',
                                   'test_protocol36.py.log', 'test_side_effect36.py.log',
                                   'test_inline36.py.log')]
    inputs += [ref(HERE / path) for path in evidence_files]
    files = []
    for row in {r['path']: r for r in inputs}.values():
        require(ref(ROOT / row['path']) == row, 'current_frozen_ref')
        files.append(dict(row, bytes=len(read(ROOT / row['path']))))
    manifest = dict(schema_version='qf_scoped_builder_delivery_v1', builder='OpenAI Codex',
        manifest_id='g1g2-ascent-20260926-receiver-source-r34-r2', registry_role='CURRENT_FROZEN_DELIVERY',
        active_root_sha256=proof['active_root_sha256'] if 'active_root_sha256' in proof else
                          json.loads(read(source_path))['active_root_sha256'],
        finite_receiver_source_binding_v2=scope,
        settlement_receiving_continuation_v1=dict(mode, receiver_config=config_ref),
        receiver_operating_config=config, receiver_operating_resource=resource_body,
        receiver_runtime_installation=dict(relay=dict(source=refs['relay'],
            destination='10_scripts/research_settlement_relay.py',
            sha256=refs['relay']['sha256'], preimage=old_relay)),
        candidate_deployed=False, new_logical_event=False, automatic_paid_retry=False,
        resource_grant=False, economic_acceptance=False, files=files)
    manifest_ref = freeze(OUT / 'manifest.json', manifest)
    resource_ref = freeze(REVISION,
        dict(schema_version='receiver_source_continuation_resource_v1', manifest=manifest_ref, **resource_body))
    actual = dict(config, engineering_manifest=manifest_ref, operating_resource_revision=resource_ref,
                  pinned_inputs=config['pinned_inputs'] + [manifest_ref, resource_ref])
    actual_ref = freeze(OUT / 'receiver-config.proposed.json', actual)
    print(json.dumps(dict(manifest=manifest_ref, resource=resource_ref, proposed_config=actual_ref,
                         historical_debits=52, additional_calls=3, source_accepted=True,
                         candidate_registered=False, active_config_changed=False)))


def prepare_epoch(input_ref):
    """Main-only explicit immutable freeze. No default N, signing or dispatch."""
    require(ROOT.resolve() == ROOT and HERE.is_relative_to(ROOT / '04_reports'), 'Hub_only')
    input_path = ROOT / input_ref['path']
    require(input_path.is_relative_to(ROOT / '04_reports') and input_path.resolve() == input_path,
            'epoch_input_report_scope')
    inputs = json.loads(read(ROOT / input_ref['path']))
    require(ref(ROOT / input_ref['path']) == input_ref
            and inputs['schema_version'] == 'receiver_epoch_main_freeze_inputs_r7_v1'
            and inputs['status'] == 'MAIN_EXPLICIT_FREEZE_NOT_ACCEPTANCE', 'explicit_main_freeze_input')
    guard = module(HERE / 'bounded_receiver_resource34_r2.py', inputs['guard']['sha256'])
    require(ref(HERE / 'bounded_receiver_resource34_r2.py') == inputs['guard'], 'epoch_guard_path')
    guard.epoch_limits(inputs['limits'])
    state = ROOT / guard.STATE
    require(state.resolve() == state and state.is_dir()
            and state.stat().st_mode & 0o777 == 0o700, 'main_protected_state')
    snapshot = inputs['configuration']
    config = json.loads(guard.checked(ROOT, snapshot))
    event = json.loads(guard.checked(ROOT, inputs['epoch']['event']))
    guard.epoch_contract(inputs['epoch'], event)
    require(config['receiving_epoch'] == inputs['epoch']
            and config['release'] == inputs['source_manifest'], 'epoch_freeze_config')
    out = HERE.parent / 'freeze' / inputs['epoch']['epoch_id']
    require(snapshot['path'] == str((out / 'receiver-config.snapshot.json').relative_to(ROOT)),
            'epoch_snapshot_destination')
    require(inputs['receiver_config_preimage']['path'] ==
            str((out / 'active-config.preimage.json').relative_to(ROOT))
            and ref(ROOT / '09_configs/research_settlement_receiver.json')['sha256'] ==
                inputs['receiver_config_preimage']['sha256']
            and read(ROOT / '09_configs/research_settlement_receiver.json') ==
                guard.checked(ROOT, inputs['receiver_config_preimage'])
            and config['operating_resource_guard'] == inputs['guard'], 'epoch_current_config_preimage')
    original = guard.epoch_source(ROOT, inputs['source_manifest'])
    factory = guard.module(ROOT, guard.FACTORY_REF)
    selected = guard.main_upper_body(inputs, input_ref, inputs['guard'], ref(Path(__file__)))
    upper = json.loads(guard.checked(ROOT, inputs['upper_config']))
    require(inputs['upper_config']['sha256'] == guard.UPPER_SHA
            and inputs['owner_source'] == upper['authorization']['source'] == guard.OWNER_REF
            and upper['authorization']['mission'] == guard.MISSION
            and upper['authorization']['parallel'] == 1
            and upper['authorization']['automatic_paid_retries'] == 0
            and inputs['expires_at'] == upper['expires_at']
            and config['expires_at'] == inputs['expires_at']
            and config['max_events'] == selected['max_events'] == 4
            and config['authorization'] == dict(upper['authorization'],
                native_max_calls=inputs['limits']['global_total']), 'main_selected_original_permissions')
    created, expires = map(datetime.fromisoformat, (inputs['created_at'], inputs['expires_at']))
    now = datetime.now(timezone.utc)
    require(created.tzinfo is not None and expires.tzinfo is not None
            and created <= now < expires and created < expires, 'main_existing_absolute_window')
    guard.epoch_roles(inputs['epoch'], event, inputs['purposes'], upper)
    guard.checked(ROOT, inputs['owner_source'])
    guard.epoch_receipts(ROOT, selected, event, fresh=True)
    history = json.loads(guard.checked(ROOT, inputs['historical_intents']))
    require(len(history) == inputs['limits']['historical_debits']
            and len({r['path'] for r in history}) == len(history)
            and set(original['guard'].inventory(ROOT)) == {r['path'] for r in history},
            'main_fresh_exact_debits')
    require(not any(p for p in (ROOT / guard.STATE).glob('*/launch-intent.json')
                    if not (p.parent / 'completion.json').exists()), 'main_no_other_pending_receiver')
    request_ref = inputs['qualification_request']
    require(request_ref['path'] == str((out / 'qualification-request.txt').relative_to(ROOT)),
            'main_exact_qualification_request')
    request = guard.checked(ROOT, request_ref)
    require(0 < len(request) <= 65536 and b'\x00' not in request, 'main_bounded_qualification_request')
    binding = dict(source_manifest=inputs['source_manifest'], source_factory=guard.FACTORY_REF,
                   intake_helper=guard.INTAKE_REF, qualification_adapter=guard.ADAPTER_REF,
                   a1_qualification=inputs['a1_qualification'], policy_template=config['policy_template'])
    rows = {}
    references = [input_ref, inputs['guard'], snapshot, *binding.values(), inputs['owner_source'],
                  inputs['upper_config'], inputs['historical_intents'], inputs['receiver_config_preimage'],
                  inputs['epoch']['event'], event['policy'], *event['decisions'],
                  *inputs['runtime_inputs'], *config['pinned_inputs'],
                  *inputs['template_update'].values(), inputs['installation']['relay']['preimage']]
    references += inputs['additional_files']
    references += [inputs['historical_receipts'], request_ref]
    references += json.loads(guard.checked(ROOT, inputs['historical_receipts']))
    references += [ref(HERE / name) for name in ('freeze_receiver34_r2.py', 'deploy_receiver34_r2.py',
                  'qualify_receiver34_r2.py', 'consume_receiver34_r2.py', 'observe_receiver34_r2.py')]
    for r in references:
        data = guard.checked(ROOT, r)
        require(r['path'] not in rows or rows[r['path']]['sha256'] == r['sha256'], 'epoch_freeze_ref_conflict')
        rows[r['path']] = dict(r, bytes=len(data))
    require(len(rows) <= 128, 'epoch_freeze_file_bound')
    body = dict(created_at=inputs['created_at'], expires_at=inputs['expires_at'],
        owner_source=inputs['owner_source'], upper_config=inputs['upper_config'],
        source_manifest=inputs['source_manifest'], historical_intents=inputs['historical_intents'],
        purposes=inputs['purposes'], limits=inputs['limits'], configuration=snapshot,
        runtime_inputs=inputs['runtime_inputs'],
        quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
        economic_allocation=False, epoch=inputs['epoch'])
    manifest = dict(schema_version='qf_scoped_builder_delivery_v1', task_id=guard.MISSION,
        builder='OpenAI Codex', manifest_id=guard.MISSION + '/receiver-epoch/' + inputs['epoch']['epoch_id'],
        registry_role='CURRENT_FROZEN_DELIVERY', status='CURRENT_FROZEN',
        active_root_sha256=original['registry'].root_sha256(),
        candidate_deployed=False, resource_grant=False, new_allocation=False, economic_acceptance=False,
        receiver_operating_resource=body, receiver_operating_config=config,
        finite_receiver_source_binding_v2=binding, receiver_template_update=inputs['template_update'],
        receiver_runtime_installation=inputs['installation'],
        receiver_config_preimage=inputs['receiver_config_preimage'], main_freeze_input=input_ref,
        files=list(rows.values()))
    # No live event is created here. Check the original real settlement first.
    relay = guard.module(ROOT, config['relay'])
    require(relay.epoch_current_event(ROOT, event['policy']) == event, 'epoch_freeze_real_settlement')
    relay.settled_evidence(ROOT, event, original)
    guard.epoch_roles(inputs['epoch'], event, inputs['purposes'],
                      json.loads(guard.checked(ROOT, inputs['upper_config'])))
    # Immutable proposal outputs remain non-authoritative if full validation fails.
    manifest_path = out / 'manifest.json'
    revision_path = ROOT / guard.STATE / 'resource-revisions' / inputs['epoch']['epoch_id'] / 'revision.json'
    require(not manifest_path.exists() and not revision_path.exists(), 'epoch_unique_freeze_no_reentry')
    factory.recheck(ROOT, original['source'])
    guard.epoch_receipts(ROOT, selected, event, fresh=True)
    require(set(original['guard'].inventory(ROOT)) == {r['path'] for r in history}, 'main_debits_changed')
    revision_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(revision_path.parent.resolve() == revision_path.parent
            and revision_path.parent.stat().st_mode & 0o777 == 0o700, 'main_protected_resource_control')
    selected_ref = freeze(revision_path.parent / 'main-selected-upper.json', selected)
    body['main_selected_upper'] = selected_ref
    manifest['files'].append(dict(selected_ref, bytes=len(read(ROOT / selected_ref['path']))))
    require(len(manifest['files']) <= 128, 'epoch_freeze_file_bound')
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest_ref = freeze(manifest_path, manifest)
    revision_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    revision_ref = freeze(revision_path, dict(schema_version=guard.EPOCH_RESOURCE,
                                            manifest=manifest_ref, **body))
    try:
        context = guard.validate(ROOT, revision_ref)
        actual = guard.actual_config(context, revision_ref)
        actual_ref = freeze(out / 'receiver-config.proposed.json', actual)
        return dict(status='FROZEN_NOT_QUALIFIED_NOT_DEPLOYED', manifest=manifest_ref,
                    resource=revision_ref, proposed_config=actual_ref, paid_calls=0)
    except BaseException as exc:
        freeze(out / 'freeze-outcome.json', dict(status='INVALID_FREEZE_PRESERVED_NO_ACTIVATION',
               error=type(exc).__name__, no_retry=True, dispatch=False))
        raise


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--epoch-input', type=Path)
    parser.add_argument('--epoch-input-sha256')
    args = parser.parse_args()
    if args.epoch_input is None:
        print(json.dumps(dict(status='INERT_MAIN_FREEZE_INPUT_REQUIRED', production_writes=0)))
    else:
        require(args.epoch_input_sha256 is not None, 'explicit_input_pin')
        print(json.dumps(prepare_epoch(dict(path=str(args.epoch_input.relative_to(ROOT)),
                                           sha256=args.epoch_input_sha256))))
