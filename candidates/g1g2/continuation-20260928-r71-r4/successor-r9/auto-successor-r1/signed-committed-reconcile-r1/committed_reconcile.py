"""Read-only committed state discovery; never register or recover native provenance."""
from pathlib import Path

STATE = '09_configs/research_settlement_receiver_state'
STATUS = 'COMMITTED_SIDE_EFFECT_RECONCILED'
ERROR = 'ValueError:settlement_receiver:native_failure_preserved'
FAILURES = {'FAILURE_PRESERVED_NO_MODEL_RETRY', 'EXISTING_NATIVE_CUSTODY_PENDING'}

def require(ok, reason):
    if not ok:
        raise ValueError('committed_reconcile:' + reason)

def eligible(failure):
    return (failure.get('status') in FAILURES
            and failure.get('error') in {ERROR, 'RecoveryPending:' + ERROR})

def discover(R, adapter, root, directory, adapter_ref):
    """Return a deterministic replay receipt. All evidence must already exist.

    Main freezes a request under original event control custody. Signature and
    committed state are authority; unattested native stdout is never consulted.
    """
    root, directory = Path(root), Path(directory)
    state = R.physical(root, STATE)
    require(R.STATE == STATE and directory.parent == state
            and directory.resolve() == directory and state.stat().st_mode & 0o777 == 0o700
            and directory.stat().st_mode & 0o077 == 0, 'protected_event_directory')
    files = {}

    def read(path, limit=2097152):
        path = Path(path)
        require(path.is_relative_to(root) and '..' not in path.parts, 'evidence_scope')
        raw = R.raw(path, limit)
        ref = dict(path=str(path.relative_to(root)), sha256=R.sha(raw), bytes=len(raw))
        require(files.setdefault(ref['path'], ref) == ref, 'evidence_changed')
        return raw

    def referenced(ref):
        require(set(ref) == {'path', 'sha256'}, 'reference_fields')
        raw = read(R.physical(root, ref['path']))
        require(R.sha(raw) == ref['sha256'], 'reference_hash')
        return raw

    request_path = directory / 'committed-reconciliation-request.json'
    request = R.decode(read(request_path))
    require(set(request) == {'schema_version', 'event', 'attempt', 'manifest', 'signature',
                            'registry_event_id', 'failure', 'registered_receipt'}
            and request['schema_version'] == 'committed_side_effect_request_v1', 'request_fields')
    require(request['event']['path'] == str((directory / 'event.json').relative_to(root)), 'exact_original_event')
    event = R.decode(referenced(request['event']))
    require(event['event_id'] == directory.name, 'event_identity')
    attempt = R.physical(root, request['attempt'])
    require(attempt.is_relative_to(directory) and attempt.parts[-2:] == ('native-attempts', 'acceptor'),
            'exact_protected_acceptor_attempt')
    control = attempt.parent.parent
    require(control == directory or (control.parent == directory / 'repairs'), 'attempt_lineage')
    failure_path = R.physical(root, request['failure']['path'])
    require(failure_path.parent == control or failure_path.parent == attempt, 'failure_attempt_scope')
    failure = R.decode(referenced(request['failure']))
    require(eligible(failure), 'only_terminal_native_failure_reconcilable')
    config_raw = read(control / 'config.json')
    config = R.decode(config_raw)
    received = R.decode(read(control / 'received.json'))
    require(received['config_sha256'] == R.sha(config_raw)
            and config['qualification_adapter'] == adapter_ref
            and adapter_ref in config['pinned_inputs'], 'original_attempt_adapter_config')
    referenced(adapter_ref)
    invocation = R.decode(read(attempt / 'invocation.json'))
    intent = R.decode(read(attempt / 'launch-intent.json'))
    args = invocation['args']
    require(isinstance(args, list) and all(isinstance(a, str) for a in args)
            and args.count('--') == 1, 'invocation_shape')

    def flag(name):
        require(args.count(name) == 1 and args.index(name) + 1 < len(args), 'invocation_flag')
        return args[args.index(name) + 1]

    manifest_path = R.physical(root, request['manifest']['path'])
    out = Path(flag('--query-file')).parent
    require(out.resolve() == out and out.is_relative_to(root / '04_reports')
            and manifest_path == out.parent / 'qualification/manifest.json', 'exact_attempt_manifest_path')
    manifest_raw = referenced(request['manifest'])
    manifest = R.decode(manifest_raw)
    authorization = 'manifest-sha256:' + R.sha(manifest_raw)
    require(flag('--authorization-ref') == intent['authorization_ref'] == authorization
            and args.index('--authorization-ref') < args.index('--')
            and intent['unit'] == 'qf-native-' + flag('--run-id')
            and args.count('--unit=' + intent['unit']) == 1
            and intent['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'protected_manifest_authorization')
    signature_path = R.physical(root, request['signature']['path'])
    referenced(request['signature'])
    h, _, F, registry, _ = adapter._runtime(root)
    accepted = adapter._accepted(h, registry, root, manifest_path, signature_path, request['registry_event_id'])
    require(accepted[0] == request['signature'], 'exact_original_signature')
    reg = manifest_path.parent / 'registration'
    require(request['registered_receipt']['path'] == str((reg / 'registered-receipt.json').relative_to(root)),
            'exact_registered_receipt_path')
    registered_raw = referenced(request['registered_receipt'])
    registered = R.decode(registered_raw)
    registration = R.decode(read(reg / 'registration-attempt.json'))
    require(registration['manifest'] == request['manifest'] and registration['signature'] == request['signature']
            and registration['event_id'] == request['registry_event_id'], 'original_registration_identity')
    bindings = registration['bindings']
    scope = manifest['qualification_bindings']
    require(set(bindings) == {'decision', 'receiving', 'qualification'}
            and bindings['decision'] == scope['decision'] and bindings['receiving'] == scope['receiving']
            and bindings['qualification']['path'] == str((reg / 'registration-qualification.json').relative_to(root)),
            'same_signed_decision_and_receiving')
    q = R.decode(referenced(bindings['qualification']))
    require(all(q.get(k) == v for k, v in scope.items()), 'signed_qualification_scope')
    referenced(bindings['decision'])
    referenced(bindings['receiving'])
    native = F.read_decision(root, bindings)
    require(native['predecessor_policy'] == event['policy'], 'same_original_settlement_predecessor')
    resource = F.resource(root, native)
    referenced(native['resource_evidence'])
    policy = native['policy']
    base = root / F.directory(policy)
    plan = R.decode(read(base / 'registration-intent.json', 16777216))
    require(plan['bindings'] == bindings and plan['policy'] == policy
            and q['policy_id'] == policy['policy_id'], 'same_committed_plan')
    referenced(plan['policy_reference'])
    referenced(plan['initial_material_reference'])
    publication_raw = read(base / 'publication.json')
    publication = R.decode(publication_raw)
    require(registered == publication == F.receipt_for(plan)
            and registered['status'] == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE', 'already_registered_and_published')
    current_raw = read(root / '09_configs/research_programs_v1.json')
    current = R.decode(current_raw)
    pointer = current.get('development_supply') or {}
    require(pointer.get('enabled') is True
            and {k:pointer.get(k) for k in ('path', 'sha256')} == plan['policy_reference']
            and pointer.get('initial_material') == plan['initial_material_reference'], 'same_current_09_policy')
    require(policy['finite_allocation']['decision_id'] == native['decision_id'] == resource['decision_id']
            and policy['finite_allocation']['resource_id'] == resource['resource_id'], 'same_decision_resource')
    claim_paths = F.claims(native, resource)
    require(len(claim_paths) == 2 and len(set(claim_paths)) == 2, 'two_distinct_consumed_claims')
    for rel in claim_paths:
        require(read(root / rel) == F.encoded(F.claim_value(plan)), 'unchanged_durable_consumed_claim')
    # Original read-only verifier checks publication, plan, signed qualification
    # and durable claims without reviving expiry/admission or registering anything.
    F.verify_policy(root, policy, current, for_admission=False)
    require(adapter._accepted(h, registry, root, manifest_path, signature_path, request['registry_event_id'])
            == accepted, 'accepted_event_changed')
    for ref in list(files.values()):
        raw = R.raw(root / ref['path'], 16777216)
        require(len(raw) == ref['bytes'] and R.sha(raw) == ref['sha256'], 'state_changed_during_reconciliation')
    return dict(schema_version='committed_side_effect_replay_v1', status=STATUS,
                event_id=event['event_id'], native_status='FAILURE_PRESERVED_NO_MODEL_RETRY',
                original_failure=request['failure'], native_provenance_repaired=False,
                historic_native_session_attested=False, committed_signed_effect_exists=True,
                new_allocation=False, registered_new_allocation=False, no_paid_retry=True,
                manifest=request['manifest'], signature=request['signature'],
                registry_event_id=request['registry_event_id'], registry_event_sha256=R.sha(accepted[1]),
                registered_receipt=request['registered_receipt'], policy=plan['policy_reference'],
                decision_id=native['decision_id'], resource_id=resource['resource_id'],
                evidence=sorted(files.values(), key=lambda ref:ref['path']))

def append(R, adapter, root, directory, adapter_ref):
    """Only permitted write: append an immutable protected successor receipt."""
    receipt = discover(R, adapter, root, directory, adapter_ref)
    path = Path(directory) / 'committed-reconciliation.json'
    R.freeze(path, receipt)
    require(discover(R, adapter, root, directory, adapter_ref) == receipt, 'readback_state_changed')
    require(R.decode(R.raw(path)) == receipt, 'protected_receipt_readback')
    return receipt
