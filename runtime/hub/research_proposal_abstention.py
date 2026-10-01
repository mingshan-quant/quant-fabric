"""Narrow governance-only interpretation of a failed null-contract abstention.

Caller MUST first verify canonical content hash, authenticated claim/task/input,
and runtime attestation against the frozen Worker identity. This pure function
does not authenticate its own producer. No success flags or history are changed;
the model's reasons remain unverified research claims, not data availability facts.
"""
import copy

from research_proposal_rejection import (
    COMPLETION, POLICY, PROFILE, _bound_input, _hash, _int, _json,
    _require, _same, _sha,
)

ERRORS = ['execution_contract_not_object']


def _classify(ev, expected):
    from research_development_supply import completion_requirement, verify_completion_proof
    from research_development_supply_contract import normalize_proposal

    profile, worker = expected['require_research_profile'], expected['require_research_worker_identity']
    _require(worker['version'] == '1.1.23.132')
    for key in ('source_hash', 'package_hash', 'manifest_identity_hash'):
        _hash(worker[key])
    _same(completion_requirement(profile, worker['version']), COMPLETION)
    _same(profile['policy'], POLICY)
    _require(profile['contract'] == PROFILE)
    _require(ev['node_id'] == 'local-01' and ev['task_type'] == 'deepseek_harness_real_research')
    _require(ev['task_id'] == expected['dedup_key'] and bool(ev['task_id']))
    _require(ev['official_repository'] == 'deepseek-ai/deepseek-harness')
    _require(ev['declared_release_tag'] == expected['expected_release_tag'])
    for flag in ('research_only', 'live_forbidden', 'trading_forbidden', 'no_exchange_data', 'no_trade_guard'):
        _require(expected[flag] is True and ev[flag] is True)
    _same(ev['input_artifact'], expected['input_artifact'])
    a, model, probe = ev['research_artifact'], ev['model_response'], ev['probe']
    run = a['run']
    proof, pre = run['profile_proof'], run['profile_preflight']
    _require(ev['helper_execution_valid'] is False)
    for flag in ('input_binding_valid', 'research_profile_guard_valid'):
        _require(ev[flag] is True)
    for obj in (ev, a):
        _require(obj['status_ok'] is False and obj['response_schema_valid'] is False)
        _same(obj['response_schema_errors'], ERRORS)
        _require(obj['failure_reason'] == 'real_research_contract_failed')
        for flag in ('challenge_nonce_match', 'non_fixture_guard', 'model_usage_observable', 'research_only', 'no_trade_guard'):
            _require(obj[flag] is True)
        _require(obj['stderr_present'] is False)
    _require(a['capability_proven'] is False and a['result_status'] == 'failed')
    for obj in (probe, run):
        _int(obj['returncode'], 0, 0)
        _require(obj['timeout'] is False)
    _require(probe['stderr'] == '' and run['stderr_tail'] == '')
    _int(run['stderr_chars'], 0, 0)
    _require(run['stderr_sha256'] == _sha(b''))
    for flag in ('model_input_binding_valid', 'profile_guard_valid', 'structured_output_complete', 'usage_guard_session_match'):
        _require(run[flag] is True)
    _require(run['structured_decode_error'] == '')
    _require(proof['completed'] is True and proof['structured_output_valid'] is True)
    for obj in (pre, proof):
        _require(obj['contract'] == PROFILE)
        _same(obj['policy'], POLICY)
        _same(obj['completion_policy'], COMPLETION)
        _require(obj['completion_policy_sha256'] == profile['completion_policy_sha256'])
        for key in ('failure', 'failure_code', 'error', 'errors', 'security_failure'):
            _require(not obj.get(key))
    _require(pre['status_ok'] is True and pre['actual_execution'] == 'MODEL_FREE_SOURCE_CHECK')
    _require(pre['target_behavior'] == 'NOT_RUN' and pre['credentials_read_or_copied'] is False)
    _require(pre['provider_config_changed'] is False)
    _int(pre['model_calls'], 0, 0)
    _require(proof['identity']['actual_execution'] == 'MODEL_FREE_SOURCE_CHECK')
    for key in ('guard_sha256', 'pins_sha256'):
        _require(pre[key] == proof['identity'][key] == _hash(profile[key]))
    _same(pre['reviewed_packages'], proof['identity']['reviewed_packages'])
    _require(bool(pre['reviewed_packages']))
    for key in ('model_requests', 'request_attempts', 'wire_requests', 'wire_effort_fields'):
        _int(proof[key], 1, 1)
    _int(proof['tool_schemas'], 0, 0)
    _int(proof['request_max_tokens'], 8192, 8192)
    _require(proof['adapter_reasoning_effort'] == 'off')
    _int(proof['output_tokens'], 1, 8192)
    size = _int(proof['output_bytes'], 1, POLICY['max_output_bytes'])
    _require(proof['response_text_bytes'] == proof['text_bytes'] == size)
    _require(proof['response_sha256'] == _hash(run['stdout_sha256']))

    # Revalidate the complete response shape independently, not just its error label.
    strings = ('mechanism_class', 'hypothesis', 'directional_bias', 'uncertainty', 'challenge_nonce', 'input_request_sha256')
    lists = ('evidence_used', 'falsifiers', 'data_limitations')
    _require(isinstance(model, dict) and set(model) == set(strings + lists + ('abstain', 'non_fixture_guard', 'freqtrade_followup')))
    _require(model['abstain'] is True and model['non_fixture_guard'] is True)
    for key in strings:
        _require(isinstance(model[key], str) and bool(model[key].strip()) and len(model[key]) <= 8000)
    for key in lists:
        _require(isinstance(model[key], list) and len(model[key]) <= 32)
        _require(all(isinstance(v, str) and bool(v.strip()) and len(v) <= 8000 for v in model[key]))
    _require(1 <= len(model['data_limitations']) <= 8)
    follow = model['freqtrade_followup']
    allowed = {'execution_contract', 'experiment_kind', 'fresh_reason', 'parent_lineage', 'information_source', 'mechanism_relation'}
    _require(isinstance(follow, dict) and set(follow) <= allowed and 'execution_contract' in follow)
    _require(follow['execution_contract'] is None)
    _require(all(
        isinstance(v, str) or (
            k == 'parent_lineage' and v is None
            and follow.get('experiment_kind') == 'MECHANISM'
        )
        for k, v in follow.items() if k != 'execution_contract'
    ))
    _same(a['parsed_response'], model)
    _require(ev['model_output_sha256'] == _sha(_json(model, sort_keys=True)))
    _require(ev['output_envelope_sha256'] == _sha(_json(a, sort_keys=True)))
    request_sha, prompt_sha, nonce_sha = _bound_input(expected, ev['task_id'])
    _require(ev['input_request_sha256'] == a['input_request_sha256'] == model['input_request_sha256'] == proof['input_sha256'] == request_sha)
    _require(model['challenge_nonce'] == expected['challenge_nonce'] and proof['nonce_sha256'] == nonce_sha)
    _require(a['prompt_sha256'] == a['transport_prompt_sha256'] == proof['prompt_sha256'] == prompt_sha)
    artifact_sha = _sha(_json(expected['input_artifact'], sort_keys=True, separators=(',', ':')))
    _require(ev['received_artifact_sha256'] == a['received_artifact_sha256'] == artifact_sha)
    _require(a['source_artifact_sha256'] == _hash(expected['input_artifact']['source_artifact_sha256']))
    _require(a['prompt_transport_contract'] == a['prompt_transport']['contract'] == 'reviewed_node_entry_direct_argv_no_shell_v1')
    _require(a['prompt_transport']['shell'] is False)
    _same(ev['usage'], a['usage'])
    usage = ev['usage']
    _require(usage['session_overlay_sha256'] == _hash(pre['overlay_sha256']))
    refs, artifacts = usage['usage_record_refs'], usage['session_artifacts']
    _require(isinstance(refs, list) and len(refs) == 1 and isinstance(artifacts, list) and len(artifacts) == 1)
    ref, artifact = refs[0], artifacts[0]
    _int(proof['assistant_event_seq'], 1, 10**9)
    _require(ref['type'] == 'assistant/message' and ref['seq'] == proof['assistant_event_seq'])
    _require(ref['relative_path'] == artifact['relative_path'])
    _require(ref['relative_path'].split('/')[-2:] == [proof['session_id'], 'session.jsonl'])
    _require(ref['file_sha256'] == _hash(artifact['sha256']) and artifact['decoder'] == 'raw-jsonl')

    # Call the existing completion verifier with the ORIGINAL failed evidence.
    # Never set helper_execution_valid/status_ok/schema_valid to fool its caller.
    completion = verify_completion_proof(ev, profile, proof)
    def no_dsl(_):
        raise ValueError('abstention_must_not_validate_executable')
    normalized = normalize_proposal(model, prior_keys=set(), validate_dsl=no_dsl)
    _require(normalized['abstain'] is True)
    return {'contract': 'verified_null_execution_abstention_v1', 'status': 'HONEST_ABSTAIN',
            'reopen_if': copy.deepcopy(normalized['reopen_if']), 'task_id': ev['task_id'],
            'completion_verification': completion, 'input_request_sha256': request_sha,
            'prompt_sha256': prompt_sha, 'model_output_sha256': ev['model_output_sha256'],
            'pinned_worker_identity': copy.deepcopy(worker),
            'scope': 'GOVERNANCE_ONLY;ORIGINAL_WORKER_FAILURE_RETAINED',
            'reason_authority': 'UNVERIFIED_MODEL_PRIOR_NOT_SOURCE_AVAILABILITY_FACT',
            'economic_evidence': False, 'positive_admission': False,
            'retry_authorized': False, 'refund_authorized': False}


def verified_null_execution_abstention(ev, expectedparams):
    """Return a strict negative disposition or False; never make a task successful."""
    try:
        return _classify(ev, expectedparams)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return False


def _classify_format_negative_v2(ev, expected):
    from research_development_supply import completion_requirement, verify_completion_proof
    from research_development_supply_contract import normalize_proposal

    profile, worker = expected['require_research_profile'], expected['require_research_worker_identity']
    _require(worker['version'] == '1.1.23.132')
    for key in ('source_hash', 'package_hash', 'manifest_identity_hash'):
        _hash(worker[key])
    _same(completion_requirement(profile, worker['version']), COMPLETION)
    _same(profile['policy'], POLICY)
    _require(profile['contract'] == PROFILE)
    _require(ev['node_id'] == 'local-01' and ev['task_type'] == 'deepseek_harness_real_research')
    _require(ev['task_id'] == expected['dedup_key'] and bool(ev['task_id']))
    _require(ev['official_repository'] == 'deepseek-ai/deepseek-harness')
    _require(ev['declared_release_tag'] == expected['expected_release_tag'])
    for flag in ('research_only', 'live_forbidden', 'trading_forbidden', 'no_exchange_data', 'no_trade_guard'):
        _require(expected[flag] is True and ev[flag] is True)
    _same(ev['input_artifact'], expected['input_artifact'])
    a, model, probe = ev['research_artifact'], ev['model_response'], ev['probe']
    run = a['run']
    proof, pre = run['profile_proof'], run['profile_preflight']
    _require(ev['helper_execution_valid'] is False)
    for flag in ('input_binding_valid', 'research_profile_guard_valid'):
        _require(ev[flag] is True)
    for obj in (ev, a):
        _require(obj['status_ok'] is False and obj['response_schema_valid'] is False)
        _same(obj['response_schema_errors'], ERRORS)
        _require(obj['failure_reason'] == 'real_research_contract_failed')
        for flag in ('challenge_nonce_match', 'non_fixture_guard', 'model_usage_observable', 'research_only', 'no_trade_guard'):
            _require(obj[flag] is True)
        _require(obj['stderr_present'] is False)
    _require(a['capability_proven'] is False and a['result_status'] == 'failed')
    for obj in (probe, run):
        _int(obj['returncode'], 0, 0)
        _require(obj['timeout'] is False)
    _require(probe['stderr'] == '' and run['stderr_tail'] == '')
    _int(run['stderr_chars'], 0, 0)
    _require(run['stderr_sha256'] == _sha(b''))
    for flag in ('model_input_binding_valid', 'profile_guard_valid', 'structured_output_complete', 'usage_guard_session_match'):
        _require(run[flag] is True)
    _require(run['structured_decode_error'] == '')
    _require(proof['completed'] is True and proof['structured_output_valid'] is True)
    for obj in (pre, proof):
        _require(obj['contract'] == PROFILE)
        _same(obj['policy'], POLICY)
        _same(obj['completion_policy'], COMPLETION)
        _require(obj['completion_policy_sha256'] == profile['completion_policy_sha256'])
        for key in ('failure', 'failure_code', 'error', 'errors', 'security_failure'):
            _require(not obj.get(key))
    _require(pre['status_ok'] is True and pre['actual_execution'] == 'MODEL_FREE_SOURCE_CHECK')
    _require(pre['target_behavior'] == 'NOT_RUN' and pre['credentials_read_or_copied'] is False)
    _require(pre['provider_config_changed'] is False)
    _int(pre['model_calls'], 0, 0)
    _require(proof['identity']['actual_execution'] == 'MODEL_FREE_SOURCE_CHECK')
    for key in ('guard_sha256', 'pins_sha256'):
        _require(pre[key] == proof['identity'][key] == _hash(profile[key]))
    _same(pre['reviewed_packages'], proof['identity']['reviewed_packages'])
    _require(bool(pre['reviewed_packages']))
    for key in ('model_requests', 'request_attempts', 'wire_requests', 'wire_effort_fields'):
        _int(proof[key], 1, 1)
    _int(proof['tool_schemas'], 0, 0)
    _int(proof['request_max_tokens'], 8192, 8192)
    _require(proof['adapter_reasoning_effort'] == 'off')
    _int(proof['output_tokens'], 1, 8192)
    size = _int(proof['output_bytes'], 1, POLICY['max_output_bytes'])
    _require(proof['response_text_bytes'] == proof['text_bytes'] == size)
    _require(proof['response_sha256'] == _hash(run['stdout_sha256']))

    # Revalidate the complete response shape independently, not just its error label.
    strings = ('mechanism_class', 'hypothesis', 'directional_bias', 'uncertainty', 'challenge_nonce', 'input_request_sha256')
    lists = ('evidence_used', 'falsifiers', 'data_limitations')
    _require(isinstance(model, dict) and set(model) == set(strings + lists + ('abstain', 'non_fixture_guard', 'freqtrade_followup', 'type')))
    _require(type(model['type']) is str and model['type'] == 'json_object')
    _require(model['abstain'] is True and model['non_fixture_guard'] is True)
    for key in strings:
        _require(isinstance(model[key], str) and bool(model[key].strip()) and len(model[key]) <= 8000)
    for key in lists:
        _require(isinstance(model[key], list) and len(model[key]) <= 32)
        _require(all(isinstance(v, str) and bool(v.strip()) and len(v) <= 8000 for v in model[key]))
    _require(1 <= len(model['data_limitations']) <= 8)
    follow = model['freqtrade_followup']
    allowed = {'execution_contract', 'experiment_kind', 'fresh_reason', 'parent_lineage', 'information_source', 'mechanism_relation'}
    _require(isinstance(follow, dict) and set(follow) <= allowed and 'execution_contract' in follow)
    _require(follow['execution_contract'] is None)
    _require(all(
        isinstance(v, str) or (
            k == 'parent_lineage' and v is None
            and follow.get('experiment_kind') == 'MECHANISM'
        )
        for k, v in follow.items() if k != 'execution_contract'
    ))
    _same(a['parsed_response'], model)
    _require(ev['model_output_sha256'] == _sha(_json(model, sort_keys=True)))
    _require(ev['output_envelope_sha256'] == _sha(_json(a, sort_keys=True)))
    request_sha, prompt_sha, nonce_sha = _bound_input(expected, ev['task_id'])
    _require(ev['input_request_sha256'] == a['input_request_sha256'] == model['input_request_sha256'] == proof['input_sha256'] == request_sha)
    _require(model['challenge_nonce'] == expected['challenge_nonce'] and proof['nonce_sha256'] == nonce_sha)
    _require(a['prompt_sha256'] == a['transport_prompt_sha256'] == proof['prompt_sha256'] == prompt_sha)
    artifact_sha = _sha(_json(expected['input_artifact'], sort_keys=True, separators=(',', ':')))
    _require(ev['received_artifact_sha256'] == a['received_artifact_sha256'] == artifact_sha)
    _require(a['source_artifact_sha256'] == _hash(expected['input_artifact']['source_artifact_sha256']))
    _require(a['prompt_transport_contract'] == a['prompt_transport']['contract'] == 'reviewed_node_entry_direct_argv_no_shell_v1')
    _require(a['prompt_transport']['shell'] is False)
    _same(ev['usage'], a['usage'])
    usage = ev['usage']
    _require(usage['session_overlay_sha256'] == _hash(pre['overlay_sha256']))
    refs, artifacts = usage['usage_record_refs'], usage['session_artifacts']
    _require(isinstance(refs, list) and len(refs) == 1 and isinstance(artifacts, list) and len(artifacts) == 1)
    ref, artifact = refs[0], artifacts[0]
    _int(proof['assistant_event_seq'], 1, 10**9)
    _require(ref['type'] == 'assistant/message' and ref['seq'] == proof['assistant_event_seq'])
    _require(ref['relative_path'] == artifact['relative_path'])
    _require(ref['relative_path'].split('/')[-2:] == [proof['session_id'], 'session.jsonl'])
    _require(ref['file_sha256'] == _hash(artifact['sha256']) and artifact['decoder'] == 'raw-jsonl')

    # Call the existing completion verifier with the ORIGINAL failed evidence.
    # Never set helper_execution_valid/status_ok/schema_valid to fool its caller.
    completion = verify_completion_proof(ev, profile, proof)
    # No normalization or removal of type: the original 13-key response stays invalid.
    def no_dsl(_):
        raise ValueError('abstention_must_not_validate_executable')
    # Replay the existing negative-only semantic checks against the FULL model.
    negative = normalize_proposal(model, prior_keys=set(), validate_dsl=no_dsl)
    _require(negative['abstain'] is True)
    return {'contract': 'verified_format_rejected_semantic_abstention_v2',
            'status': 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION',
            'original_format_valid': False, 'original_status': 'EXECUTION_FAILURE',
            'transport_marker': {'type': 'json_object'},
            'original_model_sha256': ev['model_output_sha256'],
            'reopen_if': copy.deepcopy(negative['reopen_if']), 'task_id': ev['task_id'],
            'completion_verification': completion, 'input_request_sha256': request_sha,
            'prompt_sha256': prompt_sha, 'model_output_sha256': ev['model_output_sha256'],
            'pinned_worker_identity': copy.deepcopy(worker),
            'scope': 'GOVERNANCE_ONLY;ORIGINAL_WORKER_FAILURE_RETAINED',
            'reason_authority': 'UNVERIFIED_MODEL_PRIOR_NOT_SOURCE_AVAILABILITY_FACT',
            'economic_evidence': False, 'positive_admission': False,
            'retry_authorized': False, 'refund_authorized': False}

def verified_format_rejected_semantic_abstention_v2(ev, expectedparams, scope, *, binding):
    """Caller supplies independently authenticated exact byte references.

    Binding is not producer authority: the supply caller must first resolve the
    signed current scope and authenticate canonical request/evidence custody.
    """
    try:
        _require(scope['schema_version'] == 'research_supply_consumer_migration_v3_prompt_capability')
        basis = scope['reopen_basis']
        from pathlib import PurePosixPath
        for key in ('policy', 'prior_request', 'prior_decision', 'prior_evidence'):
            ref = scope['policy'] if key == 'policy' else basis[key]
            _require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'})
            path = PurePosixPath(ref['path'])
            _require(not path.is_absolute() and '..' not in path.parts and bool(path.parts))
            _hash(ref['sha256'])
            _same(ref, binding[key])
        _require(binding['task_id'] == ev['task_id'] == expectedparams['dedup_key'])
        _require(binding['params_sha256'] == _sha(_json(expectedparams, sort_keys=True)))
        return _classify_format_negative_v2(ev, expectedparams)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return False
