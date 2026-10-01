"""Unadopted, pure settlement resolver. No filesystem, DB, API or ledger I/O.

Inputs are a complete, bounded, physically checked snapshot, not arbitrary
assertions. verify_layout must reuse the existing signed migration resolution
and authenticated/trace rules; terminal_status must reuse program_runtime.
No default verifier is provided. See REVIEW.md for the unfulfilled adapter gate.
"""
import copy
import hashlib
import json
from datetime import datetime
from pathlib import PurePosixPath

TERMINAL = {'BUDGET_COMPLETE', 'PROGRAM_COMPLETE', 'PROGRAM_EXPIRED'}
DECISIONS = {'PROGRAM_PUBLISHED', 'HONEST_ABSTAIN', 'PROPOSAL_REJECTED',
             'EXECUTION_FAILURE', 'PROPOSAL_VALIDATED_NO_EXECUTION'}
REGISTRY = '09_configs/research_programs_v1.json'


def require(ok, reason):
    if not ok:
        raise ValueError('settlement_effective:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False,
                       allow_nan=False, indent=2) + '\n').encode()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False,
                          allow_nan=False, separators=(',', ':')).encode())


def decode(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, 'duplicate_json_key')
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def resolve(policy_ref, documents, request_refs, registry_ref, at, *,
            verify_layout=None, terminal_status=None, received_event_ids=(),
            frozen_event=None):
    """Return legacy-shaped event plus separate hash-pinned decision lineage.

    Pure callbacks: verify_layout(policy, registry, ref, spec) returns the exact
    authenticated trace or raises; terminal_status(program_ref) returns the
    original runtime status or raises. Caller owns snapshot/authority freshness.
    Never invoke publish_transaction, project_rounds(prepare=True), or reconcile.
    """
    documents = dict(documents)
    require(len(documents) <= 128, 'snapshot_bound')

    def raw(path):
        p = PurePosixPath(path)
        require(not p.is_absolute() and '..' not in p.parts and str(p) == path,
                'path_scope')
        value = documents.get(path)
        require(type(value) is bytes and len(value) <= 2097152, 'missing_or_unbounded:' + path)
        return value

    def ref(path):
        return {'path': path, 'sha256': sha(raw(path))}

    def checked(reference):
        require(set(reference) == {'path', 'sha256'}, 'reference_fields')
        value = raw(reference['path'])
        require(sha(value) == reference['sha256'], 'hash:' + reference['path'])
        return decode(value)

    require(registry_ref['path'] == REGISTRY, 'registry_path')
    registry = checked(registry_ref)
    pointer = registry.get('development_supply') or {}
    require(pointer.get('enabled') is True and
            {k: pointer.get(k) for k in ('path', 'sha256')} == policy_ref, 'current_policy')
    policy = checked(policy_ref)
    base = '11_packages/research_supply/' + policy['policy_id']
    require(policy_ref['path'] == base + '/policy.json', 'policy_path')
    projected = decode(raw('14_ledgers/research_development_supply_state.json'))
    require(projected.get('policy_id') == policy['policy_id'] and
            projected.get('status') == 'WAIT_BOUNDED_ALLOCATION_REVIEW', 'supply_not_settled')
    allocation = policy.get('finite_allocation', {})
    require(set(allocation) == {'schema_version', 'decision_id', 'resource_id'} and
            allocation['schema_version'] == 'research_finite_allocation_v1', 'finite_allocation')
    stable = {'schema_version': 'research_settlement_event_v1', 'policy': policy_ref,
              'allocation': allocation, 'kind': 'FINITE_ALLOCATION_SETTLED'}
    event_id = sha(encoded(stable))
    require(event_id not in received_event_ids, 'replay')
    require(frozen_event is None, 'frozen_event_preserved_use_existing_recovery')
    require(isinstance(at, datetime) and at.tzinfo is not None, 'timezone')
    expires = datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00'))
    require(expires.tzinfo is not None, 'expiry_timezone')
    require(type(request_refs) in (list, tuple) and
            len(request_refs) <= policy['budget']['max_proposals'], 'round_bound')
    requests = [checked(r) for r in request_refs]
    sequences = [r['sequence'] for r in requests]
    require(all(type(s) is int for s in sequences) and
            sorted(sequences) == list(range(1, len(requests) + 1)), 'duplicate_or_missing_sequence')
    layout_ref = pointer.get('proposal_layout_resume')
    spec = checked(layout_ref) if layout_ref else None
    if spec:
        require(spec.get('schema_version') == 'proposal_layout_resume_v1' and
                spec['policy'] == policy_ref and spec['expires_at'] == policy['expires_at'], 'layout_identity')
        require(callable(verify_layout), 'signed_accepted_layout_verifier_required')
        trace = verify_layout(copy.deepcopy(policy), copy.deepcopy(registry),
                              copy.deepcopy(layout_ref), copy.deepcopy(spec))
        require(isinstance(trace, dict) and trace.get('qualification_reference') == layout_ref and
                trace.get('original_decision') == spec['original_decision'] and
                trace.get('original_request') == spec['request'] and
                trace.get('source') == spec['source'] and
                trace.get('economic_evidence') is False, 'authenticated_trace_identity')
    decisions, lineage, programs = [], [], []
    used_layout = False
    for request_ref, request in sorted(zip(request_refs, requests), key=lambda pair: pair[1]['sequence']):
        directory = base + '/requests/' + str(request['sequence']).zfill(3)
        require(request_ref['path'] == directory + '/request.json' and
                request['policy_sha256'] == digest(policy), 'request_identity')
        original_ref = ref(directory + '/decision.json')
        original = checked(original_ref)
        selected_directory, selected_ref = directory, original_ref
        row = {'sequence': request['sequence'], 'request': request_ref,
               'original_decision': original_ref, 'effective_decision': original_ref}
        if spec and spec['request'] == request_ref:
            used_layout = True
            require(spec['original_decision'] == original_ref and
                    original.get('status') == 'PROPOSAL_REJECTED', 'original_rejection_identity')
            require(not any(directory + '/' + n in documents for n in
                            ('publication.json', 'publication-intent.json')), 'competing_publication')
            selected_directory = directory + '/corrections/layout-v1/' + layout_ref['sha256']
            require(raw(selected_directory + '/request.json') == raw(request_ref['path']), 'proxy_request_bytes')
            derivation_ref = ref(selected_directory + '/derivation.json')
            require(checked(derivation_ref) == trace and
                    trace.get('same_proposal_sequence') == request['sequence'] and
                    trace.get('task_id') == request['task']['task_id'], 'proxy_custody')
            selected_ref = ref(selected_directory + '/decision.json')
            row.update(effective_decision=selected_ref, qualification=layout_ref,
                       derivation=derivation_ref)
        decision = checked(selected_ref)
        require(decision.get('status') in DECISIONS, 'nonterminal_decision')
        if selected_ref != original_ref:
            source = decision.get('source_reference', {})
            require(source.get('layout_derivation') == row['derivation'] and
                    source.get('sha256') == spec['source']['sha256'] and
                    source.get('task_id') == request['task']['task_id'], 'effective_source_identity')
        if decision['status'] == 'PROGRAM_PUBLISHED':
            receipt_ref = ref(selected_directory + '/publication.json')
            receipt = checked(receipt_ref)
            require(decision.get('program') == receipt and receipt.get('status') == 'PUBLISHED' and
                    receipt.get('schema_version') == 'development_supply_publication_v1' and
                    receipt.get('request_task_id') == request['task']['task_id'] and
                    receipt.get('policy_sha256') == request['policy_sha256'] and
                    receipt.get('economic_acceptance') is False and receipt.get('task_write') is False,
                    'publication_binding')
            program_ref = receipt['program']
            require(program_ref['path'] not in [p['path'] for p in programs], 'duplicate_program')
            program = checked(program_ref)
            require(program.get('supply_request_task_id') == request['task']['task_id'] and
                    program.get('enabled') is True and program.get('registered') is True, 'program_identity')
            require(registry.get('schema_version') == 'governed_research_program_registry_v1', 'registry_schema')
            matches = [p for p in registry.get('programs', []) if p.get('path') == program_ref['path']]
            require(len(matches) == 1 and matches[0].get('sha256') == program_ref['sha256'], 'registered_publication')
            # Current-only CAS verification is intentionally conservative: later
            # supersessions need the original recovery verifier, not a fallback.
            before_path = selected_directory + '/program-registry.preimage.json'
            after_path = selected_directory + '/program-registry.successor.json'
            intent_ref = ref(selected_directory + '/publication-intent.json')
            intent = checked(intent_ref)
            expected = {k: receipt[k] for k in ('schema_version', 'program', 'request_task_id',
                        'policy_sha256', 'registry_before_sha256', 'registry_after_sha256',
                        'task_owner', 'economic_acceptance', 'task_write')}
            require(intent == expected and intent['task_owner'] == 'observer_candidate_bridge' and
                    sha(raw(before_path)) == receipt['registry_before_sha256'] and
                    sha(raw(after_path)) == receipt['registry_after_sha256'] == registry_ref['sha256'], 'publication_cas')
            before = decode(raw(before_path))
            require(before.get('schema_version') == registry['schema_version'] and
                    [p for p in before['programs'] if p.get('enabled')] == [request['predecessor_program']] and
                    not any(p['path'] == program_ref['path'] for p in before['programs']), 'previous_owner')
            for p in before['programs']:
                if p.get('enabled'):
                    p.update(enabled=False, historical_economic_result_preserved=True,
                             completed_followed_by=program_ref)
            before['programs'].append(dict(program_ref, enabled=True))
            require(encoded(before) == raw(after_path) == raw(REGISTRY), 'successor_registry')
            proof_ref = ref(selected_directory + '/prepublication-validation.json')
            proof = checked(proof_ref)
            require(proof.get('program') == program_ref and proof.get('validated_before_cas') is True and
                    proof.get('package_manifest_sha256') == program.get('package_manifest_sha256') and
                    proof.get('registry_after_sha256') == receipt['registry_after_sha256'] and
                    proof.get('admission_preview', {}).get('semantic_admission') == 'PASS', 'prepublication_proof')
            require(callable(terminal_status) and terminal_status(copy.deepcopy(program_ref)) in TERMINAL,
                    'published_program_not_terminal')
            programs.append(program_ref)
            row.update(publication=receipt_ref, program=program_ref,
                       publication_intent=intent_ref, prepublication_validation=proof_ref)
        else:
            require(selected_directory + '/publication.json' not in documents, 'publication_decision_conflict')
        decisions.append(selected_ref)
        lineage.append(row)
    require(not spec or used_layout, 'layout_sequence_missing')
    cap = policy['budget']['max_economic_executions']
    require(len(programs) <= cap, 'economic_cap')
    require((decisions or at >= expires) and (at >= expires or
            len(decisions) == policy['budget']['max_proposals'] or (cap > 0 and len(programs) == cap)), 'not_settled')
    projected_programs = decode(raw('14_ledgers/research_program_state.json')).get('programs', [])
    require(isinstance(projected_programs, list) and len(projected_programs) <= 64 and
            all(p.get('status') in TERMINAL for p in projected_programs), 'program_in_flight')
    return copy.deepcopy({'event': dict(stable, decisions=decisions, event_id=event_id),
                          'lineage': lineage, 'published_programs': programs})


def supplement(frozen_event_raw, frozen_event_ref, resolved, source_qualification,
               verify_source_qualification, *, received_event_ids=(), prior_supplement_ids=(),
               prior_supplements=()):
    """Append-only correction proposal, NEVER a replacement event or launch.

    verify_source_qualification(payload, qualification) must verify a signed,
    canonically accepted scope authorizing exactly this supplement payload.
    Consumer migration acceptance alone is NOT settlement supplement authority.
    """
    require(type(frozen_event_raw) is bytes and
            set(frozen_event_ref) == {'path', 'sha256'} and
            sha(frozen_event_raw) == frozen_event_ref['sha256'], 'frozen_event_hash')
    old = decode(frozen_event_raw)
    effective = resolved['event']
    stable_keys = ('schema_version', 'policy', 'allocation', 'kind')
    stable = {k: old[k] for k in stable_keys}
    logical_id = sha(encoded(stable))
    require(old.get('event_id') == effective.get('event_id') == logical_id and
            stable == {k: effective[k] for k in stable_keys}, 'logical_identity')
    require(frozen_event_ref['path'] ==
            '09_configs/research_settlement_receiver_state/' + logical_id + '/event.json', 'event_custody')
    require(logical_id in received_event_ids, 'original_receipt_required')
    require(old['decisions'] == [r['original_decision'] for r in resolved['lineage']] and
            effective['decisions'] == [r['effective_decision'] for r in resolved['lineage']], 'old_event_lineage')
    require(old['decisions'] != effective['decisions'], 'no_effective_correction')
    payload = {'schema_version': 'research_settlement_effective_decisions_supplement_v1',
               'version': 1, 'logical_event_id': logical_id, 'original_event': frozen_event_ref,
               'original_decisions': old['decisions'], 'effective_decisions': effective['decisions'],
               'decision_lineage': resolved['lineage'], 'published_programs': resolved['published_programs'],
               'effects': {'original_event_unchanged': True, 'original_evidence_history_unchanged': True,
                           'new_event': False, 'new_model_calls': 0, 'resource_reset': False,
                           'economic_result_change': False}}
    require(callable(verify_source_qualification), 'signed_source_qualification_required')
    require(verify_source_qualification(copy.deepcopy(payload), copy.deepcopy(source_qualification)) is True,
            'supplement_scope_not_signed_accepted')
    supplement_id = sha(encoded(payload))
    require(supplement_id not in prior_supplement_ids, 'supplement_replay')
    require(not any(p.get('logical_event_id') == logical_id and p.get('version') == 1
                    for p in prior_supplements), 'supplement_version_conflict_or_replay')
    return copy.deepcopy(dict(payload, supplement_id=supplement_id,
                              source_qualification=source_qualification))
