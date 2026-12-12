"""Verified material-change edge for the existing supply owner.

No reservations, scheduler, model calls or file writes. The existing immutable
request is the sole attempt reservation. Main controls the registry opt-in.
"""
import copy
from decimal import Decimal
import io
import json
from pathlib import Path
import re
import zipfile

from research_development_supply_contract import SAMPLE, digest, encoded, sha, timestamp

SCHEMA = 'research_supply_material_reopen_v1'
CORRECTED_SCHEMA = 'research_supply_material_reopen_v2_abstention_successor'
CONTEXT_DELTA_SCHEMA = 'research_supply_material_reopen_v4_observed_execution_context'
EXPRESSION_SCHEMA = 'research_supply_material_reopen_v5_expression_capability'
METADATA_SCHEMA = 'research_supply_material_reopen_v3_metadata_predecessor'
INITIAL_SCHEMA = 'research_supply_initial_material_v1'
CONTEXT = 'supply_material_reopen_context_v1'
REQUEST_CONTRACT = 'typed_material_guidance_v3'


def require(ok, reason):
    if not ok:
        raise ValueError('material_reopen:'+reason)


def read_reference(root, ref):
    require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'}, 'reference_fields')
    rel = Path(ref['path'])
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_path')
    path = root/rel
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16777216, 'reference_file')
    raw = path.read_bytes()
    require(sha(raw) == ref['sha256'], 'reference_hash')
    return raw


def json_reference(root, ref):
    value = json.loads(read_reference(root, ref))
    require(isinstance(value, dict), 'reference_object')
    return value


def limitation_digest(text):
    require(isinstance(text, str) and bool(text.strip()), 'limitation_text')
    return sha(text.encode('utf-8'))


def admission_authority(registry, selected):
    ref = registry.get('development_supply') or {}
    enabled = ref.get('material_reopen_admission_enabled', True)
    revoked = ref.get('material_reopen_revoked', [])
    require(type(enabled) is bool and isinstance(revoked, list)
            and all(isinstance(x, str) and re.fullmatch('[0-9a-f]{64}', x) for x in revoked),
            'admission_authority_shape')
    require(enabled and selected['descriptor_reference']['sha256'] not in revoked,
            'current_material_admission_revoked')


def feedback_correction(root, policy, descriptor):
    ref = descriptor.get('feedback_correction_reference')
    if ref is None:
        return None
    correction = json_reference(root, ref)
    template = json_reference(root, policy['template'])
    require(correction.get('schema_version') == 'development_feedback_correction_v1'
            and correction.get('template_reference') == policy['template']
            and correction.get('original_observations_sha256') == digest(template['model_observations'])
            and correction.get('sample_class') == SAMPLE
            and correction.get('independent_economic_evidence') is False,
            'feedback_correction_identity')
    sources = correction.get('source_references')
    require(isinstance(sources, list) and bool(sources), 'feedback_correction_sources')
    for source in sources:
        read_reference(root, source)
    require(isinstance(correction.get('reason'), str) and bool(correction['reason'])
            and isinstance(correction.get('recomputation'), dict), 'feedback_correction_basis')
    observations = correction.get('corrected_observations')
    require(isinstance(observations, list) and len(observations) == len(template['model_observations'])
            and all(isinstance(x, dict) and x.get('kind') == old.get('kind')
                    for x, old in zip(observations, template['model_observations'])), 'feedback_correction_shape')
    for old, new in zip(template['model_observations'], observations):
        if old['kind'] == 'frozen_development_market_coverage':
            require(old == new, 'feedback_correction_cannot_change_market')
    # A correction hash proves bytes, not arithmetic or source identity.
    from research_development_supply import canonical_request
    identity = correction.get('canonical_source')
    require(isinstance(identity, dict) and all(isinstance(identity.get(k), str) and identity[k]
            for k in ('task_id', 'claim_id', 'evidence_id')) and type(identity.get('commit_seq')) is int,
            'feedback_correction_canonical_identity')
    history = canonical_request(root, identity['task_id'], 0)
    rows = [r for r in history['evidence_index']
            if r.get('evidence_type') == 'freqtrade_native_execution_sources'
            and r.get('evidence_id') == identity['evidence_id']
            and r.get('kernel_commit_seq', r.get('_v8_commit_seq')) == identity['commit_seq']]
    require(len(rows) == 1, 'feedback_correction_canonical_source')
    row = rows[0]; attestation = row.get('producer_attestation') or {}
    require(attestation.get('attestation_status') == 'VERIFIED'
            and attestation.get('runtime_identity_match') is True
            and attestation.get('authenticated_scope') == 'node_bound'
            and not attestation.get('conflicts')
            and (attestation.get('lineage') or {}).get('task_id') == identity['task_id']
            and (attestation.get('lineage') or {}).get('claim_id') == identity['claim_id']
            and any(t.get('claim_id') == identity['claim_id'] for t in history['tasks']),
            'feedback_correction_authentication')
    capsule = {'path': '03_evidence/inbox/'+row['stored_as'], 'sha256': row['content_sha256']}
    require(capsule in sources, 'feedback_correction_capsule')
    with zipfile.ZipFile(io.BytesIO(read_reference(root, capsule))) as archive:
        require(archive.getinfo('stats.json').file_size <= 16777216, 'feedback_stats_resource_bound')
        raw = archive.read('stats.json')
    stats = json.loads(raw, parse_float=Decimal)
    require(len(stats['strategy']) == 1, 'feedback_stats_strategy')
    strategy = next(iter(stats['strategy'].values())); trades = strategy['trades']
    require(0 < len(trades) <= 20000, 'feedback_stats_trade_bound')
    zero = Decimal(0)
    native = sum((t['profit_abs'] for t in trades), zero)
    funding = sum((t['funding_fees'] for t in trades), zero)
    fees = sum((t['amount']*(t['open_rate']*t['fee_open']+t['close_rate']*t['fee_close']) for t in trades), zero)
    notional = sum((t['amount']*(t['open_rate']+t['close_rate']) for t in trades), zero)
    require(native == strategy['profit_total_abs'], 'feedback_native_summary')
    params = history['tasks'][-1]['params']; cost = params['cashflow_evidence_contract']
    require(all(t['fee_open'] == t['fee_close'] == Decimal(cost['fee_rate_per_leg']) for t in trades), 'feedback_fee_identity')
    slip = cost['slippage']; stress_cost = cost['preregistered_stress']
    require(slip['open_rate'] == slip['close_rate'] and stress_cost['open_slippage_rate'] == stress_cost['close_slippage_rate']
            and Decimal(stress_cost['additional_fee_rate']) == Decimal(stress_cost['adverse_funding_rate_once']) == 0,
            'feedback_cost_shape')
    baseline = native-notional*Decimal(slip['open_rate'])
    stress = native-notional*Decimal(stress_cost['open_slippage_rate'])
    price = native+fees-funding
    recomputed = {k: str(v) for k, v in dict(native=native, fees=fees, funding=funding,
        pure_price_pnl=price, leg_notional=notional, net=baseline, stress=stress).items()}
    calc = correction['recomputation']
    require(calc['totals'] == recomputed and calc['stats_sha256'] == sha(raw) and calc['trades'] == len(trades)
            and calc['formal_consumption'] is False and calc['native_includes_fees_and_signed_funding'] is True
            and Decimal(calc['slippage_per_leg']) == Decimal(slip['open_rate'])
            and Decimal(calc['alternative_stress_per_leg']) == Decimal(stress_cost['open_slippage_rate']),
            'feedback_arithmetic')
    expected = copy.deepcopy(template['model_observations'])
    records = next(x['records'] for x in expected if x['kind'] == 'frozen_development_trial_outcome_records_v1')
    targets = [x for x in records if x.get('id') == correction['target_record_id']]
    require(len(targets) == 1 and targets[0]['trades'] == len(trades), 'feedback_target_record')
    targets[0].update(native=str(native), fees=str(fees), funding=str(funding), net=str(baseline),
                     stress=str(stress), pure_price_pnl=str(price), source_sha256=row['content_sha256'], consumed=False)
    findings = next(x['findings'] for x in expected if x['kind'] == 'frozen_development_cost_and_gate_findings_v1')
    findings[0] = (correction['target_record_id']+' raw only: price '+str(price)+' + funding '+str(funding)+
        ' - fees '+str(fees)+' = native '+str(native)+'; subtract '+str(Decimal(slip['open_rate'])*10000)+
        'bp/side slippage for '+str(baseline)+', or '+str(Decimal(stress_cost['open_slippage_rate'])*10000)+
        'bp/side alternative stress for '+str(stress)+'. Not evidence that all mechanisms fail.')
    require(observations == expected, 'feedback_corrected_observations_recompute')
    return {'reference': copy.deepcopy(ref), 'original_observations_sha256': digest(template['model_observations']),
            'reason': correction['reason'], 'corrected_observations': copy.deepcopy(observations),
            'independent_economic_evidence': False}


def observed_execution_context(root, prior, ref):
    delta=json_reference(root,ref)
    require(set(delta)=={'schema_version','program','trial_id','contract','original_context_sha256'}
            and delta['schema_version']=='observed_execution_context_delta_v1'
            and delta['original_context_sha256']==prior['context_sha256'], 'execution_context_delta_identity')
    registry=json_reference(root, {'path':'09_configs/research_programs_v1.json',
        'sha256':sha((root/'09_configs/research_programs_v1.json').read_bytes())})
    require(any({k:r[k] for k in ('path','sha256')}==delta['program']
                for r in registry.get('programs',[])), 'execution_context_registered_program')
    program=json_reference(root,delta['program'])
    require(program.get('sample_class')==SAMPLE
            and program['program_id']==prior['context']['predecessor_program']
            and delta['trial_id']==prior['context']['parent_trial'], 'execution_context_exposed_parent_only')
    matches=[t for t in program['trials'] if t['trial_id']==delta['trial_id']]
    require(len(matches)==1, 'execution_context_unique_trial')
    trial=matches[0]
    require(delta['contract']=={'path':trial['strategy_contract_path'],
                              'sha256':trial['strategy_contract_sha256']}, 'execution_context_frozen_contract')
    from research_program_controller import observed_program_evidence
    observed=observed_program_evidence(program,root)
    evidence=observed.get(delta['trial_id'])
    require(evidence and any(x.get('trial')==delta['trial_id'] and
                x.get('evidence_sha256')==evidence.get('sha256')
                for x in prior['context']['development_results']), 'execution_context_consumed_evidence')
    contract=json_reference(root,delta['contract'])
    dsl=contract.get('execution_contract')
    require(isinstance(dsl,dict) and dsl.get('research_only') is True,
            'execution_context_research_contract')
    # A real omitted specification is new model-visible context, not new market
    # data, an independent result, or a reason to repeat an identical request.
    require(not any(x.get('observed_input',{}).get('execution_contract')==dsl
                    for x in prior['context']['development_results']), 'execution_context_already_visible')
    from research_development_supply_contract import semantic_dsl
    value={'schema_version':'observed_execution_context_v1','reference':ref,
        'contract_reference':delta['contract'],'execution_contract':dsl,
        'semantic_execution_sha256':digest(semantic_dsl(dsl)),
        'sample_class':SAMPLE,'information_role':'PREVIOUSLY_OMITTED_OBSERVED_DEVELOPMENT_SPECIFICATION',
        'independent_economic_evidence':False,'economic_promotion':False}
    require(len(encoded(value))<=8192, 'execution_context_capacity')
    return value


def capability_material_fingerprint(material, context=None):
    """Keep market identity intact; describe only a changed visible capability."""
    from research_supply_migration import prompt_capability_fingerprint
    require(isinstance(material, str) and re.fullmatch('[0-9a-f]{64}', material),
            'capability_material_identity')
    return digest({'schema_version': 'material_prompt_capability_fingerprint_v1',
        'material_fingerprint': material,
        'prompt_capability_sha256': prompt_capability_fingerprint(context)})


def same_prompt_capability(previous, current):
    if current is None:
        return previous is None
    if 'prompt_capability_sha256' not in current:
        return previous == current
    from research_supply_migration import prompt_capability_fingerprint
    return prompt_capability_fingerprint(previous) == prompt_capability_fingerprint(current)


def governance_format_negative(root, policy, descriptor, prior, decision):
    """Consume a prospective parent verifier, never reclassify a raw model here."""
    from research_supply_migration import resolve as migration_scope, PROMPT_CAPABILITY_SCHEMA
    scope = migration_scope(root, policy)  # Signed scope + current pointer + loader pins first.
    ref = descriptor['prior_governance_negative_interpretation']
    require(scope is not None and scope['schema_version'] == PROMPT_CAPABILITY_SCHEMA
            and scope['reopen_basis'].get('negative_interpretation_reference') == ref,
            'negative_independent_scope')
    # Reauthenticate original custody; a saved negative proof alone is not enough.
    from research_development_supply import verify_governance_format_negative
    proof = verify_governance_format_negative(root, policy, prior, decision)
    saved = json_reference(root, ref)
    fields = {'schema_version', 'status', 'authority_scope', 'prior_request', 'prior_decision',
        'original_evidence_sha256', 'original_model_sha256', 'source_reference', 'limitations',
        'original_status', 'original_format_valid', 'transport_marker', 'history_unchanged',
        'charge_retained', 'refund', 'refill', 'positive_admission', 'economic_promotion',
        'automatic_retry'}
    require(isinstance(proof, dict) and set(proof) == fields and saved == proof
            and proof['schema_version'] == 'research_original_format_negative_interpretation_v2'
            and proof['status'] == 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'
            and proof['authority_scope'] == 'GOVERNANCE_ONLY'
            and proof['prior_request'] == descriptor['prior_request']
            and proof['prior_decision'] == descriptor['prior_decision']
            and proof['original_status'] == decision['status'] == 'EXECUTION_FAILURE'
            and proof['original_format_valid'] is False
            and proof['source_reference'] == decision['source_reference']
            and proof['original_evidence_sha256'] == decision['source_reference']['sha256']
            and re.fullmatch('[0-9a-f]{64}', str(proof['original_model_sha256']))
            and proof['transport_marker'] == {'type': 'json_object'}
            and proof['history_unchanged'] is True and proof['charge_retained'] is True
            and all(proof[k] is False for k in ('refund', 'refill', 'positive_admission',
                                               'economic_promotion', 'automatic_retry')),
            'governance_negative_identity')
    require(isinstance(proof['limitations'], list) and bool(proof['limitations'])
            and all(isinstance(x, str) and x.strip() for x in proof['limitations']),
            'governance_negative_limitations')
    return proof


def resolve(root, policy, descriptor_reference):
    """Rebuild source-bound material; safe for both initial use and reconstruction."""
    root = Path(root).resolve()
    descriptor = json_reference(root, descriptor_reference)
    if descriptor.get('schema_version') == INITIAL_SCHEMA:
        return initial_material(root, policy, descriptor_reference)
    require(descriptor.get('schema_version') in {SCHEMA, CORRECTED_SCHEMA, METADATA_SCHEMA, CONTEXT_DELTA_SCHEMA, EXPRESSION_SCHEMA}, 'descriptor_schema')
    expression = descriptor['schema_version'] == EXPRESSION_SCHEMA
    require(expression == ('expression_migration_reference' in descriptor), 'explicit_expression_schema')
    corrected = (descriptor['schema_version'] in {CORRECTED_SCHEMA,CONTEXT_DELTA_SCHEMA}
                 or (expression and 'prior_abstention_disposition' in descriptor))
    context_delta = descriptor['schema_version']==CONTEXT_DELTA_SCHEMA
    require(context_delta==('observed_execution_context_reference' in descriptor), 'explicit_context_delta_schema')
    require(corrected == ('prior_abstention_disposition' in descriptor), 'explicit_successor_schema')
    governance_negative = 'prior_governance_negative_interpretation' in descriptor
    require(not governance_negative or (expression and not corrected), 'explicit_negative_expression_only')
    require(descriptor.get('policy_sha256') == digest(policy), 'immutable_policy_binding')
    policy_ref = descriptor.get('policy_reference')
    require(policy_ref and policy_ref['path'] == f"11_packages/research_supply/{policy['policy_id']}/policy.json",
            'policy_path')
    require(json_reference(root, policy_ref) == policy, 'policy_bytes')
    require(descriptor.get('authority_reference') == policy['mission_source'], 'existing_authority_only')
    read_reference(root, descriptor['authority_reference'])
    require(descriptor.get('expires_at') == policy['expires_at']
            and descriptor.get('max_new_requests') == 1
            and type(descriptor.get('max_new_requests')) is int, 'authority_bounds')
    source, target = descriptor.get('source_sequence'), descriptor.get('target_sequence')
    require(type(source) is int and type(target) is int and source >= 1 and target == source+1
            and target <= policy['budget']['max_proposals'], 'sequence_bounds')
    directory = f"11_packages/research_supply/{policy['policy_id']}/requests/{source:03d}"
    prior_ref, decision_ref = descriptor['prior_request'], descriptor['prior_decision']
    require(prior_ref['path'] == directory+'/request.json'
            and decision_ref['path'] == directory+'/decision.json', 'predecessor_paths')
    prior = json_reference(root, prior_ref); decision = json_reference(root, decision_ref)
    original_decision=copy.deepcopy(decision)
    task_id = policy['policy_id']+'-idea-'+str(source).zfill(2)
    require(prior.get('policy_sha256') == digest(policy) and prior.get('sequence') == source
            and prior.get('task', {}).get('task_id') == task_id
            and prior.get('context_sha256') == digest(prior.get('context')), 'predecessor_identity')
    if corrected:
        require(decision.get('status') == 'EXECUTION_FAILURE', 'successor_original_failure')
        disposition_ref = descriptor['prior_abstention_disposition']
        require((context_delta and str(disposition_ref.get('path','')).startswith('04_reports/'))
                or disposition_ref.get('path') == directory+'/planning-abstention-disposition.json', 'successor_path')
        saved = json_reference(root, disposition_ref)
        from research_development_supply import planning_rounds
        row = {'directory': root/directory, 'request': prior, 'decision': decision, 'sequence': source}
        effective = planning_rounds(root, policy, [row])[-1]['decision']
        require(effective.get('status') == 'HONEST_ABSTAIN' and
                effective.get('planning_disposition', {}).get('version') == 'verified_null_execution_abstention_v1',
                'successor_authenticated_abstention')
        require(saved == {k: effective[k] for k in ('status', 'reason', 'reopen_if', 'planning_disposition')}
                and saved['planning_disposition']['original_decision_sha256'] == decision_ref['sha256'],
                'successor_binding')
        decision = effective
    negative = (governance_format_negative(root, policy, descriptor, prior, decision)
                if governance_negative else None)
    reference = decision.get('source_reference') or {}
    require((decision.get('status') == 'HONEST_ABSTAIN' or negative is not None)
            and reference.get('task_id') == task_id
            and reference.get('sha256') == descriptor.get('prior_evidence_sha256')
            and reference.get('economic_evidence') is False, 'durable_abstain_required')
    limitations = negative['limitations'] if negative is not None else decision.get('reopen_if')
    require(isinstance(limitations, list) and bool(limitations), 'stored_limitations')
    relevant = descriptor.get('addressed_limitation_sha256')
    require(relevant in [limitation_digest(x) for x in limitations], 'stored_limitation_binding')
    relevance = ('NEW_INDEPENDENTLY_ACCEPTED_EXPRESSION_CAPABILITY' if expression else
                 'NEW_MODEL_VISIBLE_RESEARCH_CONTEXT' if corrected
                 else 'NEW_MODEL_VISIBLE_PER_BAR_OHLCV')
    require(descriptor.get('relevance_basis') == relevance, 'relevance_basis')
    require(descriptor.get('request_contract') == REQUEST_CONTRACT, 'request_contract')
    projection_ref = descriptor['projection_reference']
    projection = json_reference(root, projection_ref)
    specification = json_reference(root, descriptor['specification_reference'])
    require(specification.get('authority_reference') == descriptor['authority_reference'], 'projection_authority')
    refs = descriptor['source_inputs']
    require(set(refs) == {'bundle', 'manifest', 'task'}, 'projection_source_set')
    template = json_reference(root, policy['template'])
    require(refs['bundle'] == template['market_input'] and template['sample_class'] == SAMPLE,
            'existing_research_input_scope')
    from research_material_projection import verify_material_projection, material_fingerprint
    verified = verify_material_projection(projection, read_reference(root, refs['bundle']),
        read_reference(root, refs['manifest']), read_reference(root, refs['task']), specification)
    require(verified == projection, 'projection_rebuild_result')
    require(verified.get('sample_class') == SAMPLE and verified['market']['pair'] == policy['asset']
            and verified['market']['timeframe'] == '1h'
            and verified['ohlcv']['columns'] == ['timestamp_ms', 'open', 'high', 'low', 'close', 'volume']
            and len(verified['ohlcv']['rows']) >= 1, 'genuine_visible_ohlcv_required')
    fingerprint = material_fingerprint(verified)
    require(fingerprint == descriptor.get('material_fingerprint'), 'semantic_material_fingerprint')
    previous_projection = prior.get('context', {}).get('material_projection')
    delta_value=(observed_execution_context(root,prior,descriptor['observed_execution_context_reference'])
                 if context_delta else None)
    expression_value = None
    expression_feedback = None
    prompt_projection = False
    if expression:
        from research_supply_migration import (resolve as migration_scope, expression_context,
            EXPRESSION_SCHEMA as MIGRATION_SCHEMA, PROMPT_CAPABILITY_SCHEMA)
        pointer = json_reference(root, {'path': '09_configs/research_programs_v1.json',
            'sha256': sha((root/'09_configs/research_programs_v1.json').read_bytes())})['development_supply']
        if pointer.get('consumer_migration') == descriptor['expression_migration_reference']:
            accepted = migration_scope(root, policy)
        else:
            from research_supply_migration import retained_expression_scope
            accepted = retained_expression_scope(root,policy,descriptor['expression_migration_reference'])
        require(accepted is not None and accepted['schema_version'] in {MIGRATION_SCHEMA, PROMPT_CAPABILITY_SCHEMA},
                'expression_independent_acceptance')
        prompt_projection = accepted['schema_version'] == PROMPT_CAPABILITY_SCHEMA
        require(not corrected or prompt_projection, 'expression_corrected_baseline_v2_only')
        if prompt_projection:
            require('request_grammar_projection' not in prior.get('context', {}), 'prompt_already_visible')
            require(pointer.get('consumer_migration') == descriptor['expression_migration_reference'],
                    'prompt_projection_current_pointer')
            expected_basis = {'prior_request': prior_ref, 'prior_decision': decision_ref,
                'prior_evidence': {'path': str(Path(original_decision['source_reference']['path']).relative_to(root)),
                                   'sha256': descriptor['prior_evidence_sha256']},
                'addressed_limitation_sha256': relevant}
            if negative is not None:
                expected_basis['negative_interpretation_reference'] = descriptor['prior_governance_negative_interpretation']
            require(accepted['reopen_basis'] == expected_basis, 'prompt_projection_signed_relevance')
            require(previous_projection is not None and material_fingerprint(previous_projection) == fingerprint
                    and descriptor.get('feedback_correction_reference') is None,
                    'capability_only_material_unchanged')
            if corrected:
                require(decision['planning_disposition'].get('history_unchanged') is True
                        and decision['planning_disposition'].get('reservation_refunded') is False,
                        'prompt_projection_original_charge_retained')
        expression_value = expression_context(accepted)
        require(not same_prompt_capability(prior.get('context', {}).get('expression_capability'), expression_value),
                'expression_already_visible')
        expression_feedback = {'schema_version':'expression_previous_abstention_v1',
            'task_id':task_id,'prior_decision_sha256':decision_ref['sha256'],
            'source_evidence_sha256':descriptor['prior_evidence_sha256'],
            'limitations':copy.deepcopy(limitations),'addressed_limitation_sha256':relevant,
            'role':'HISTORICAL_PLANNING_LIMITATIONS_NOT_ECONOMIC_REJECTION'}
        if prompt_projection:
            previous_capability = capability_material_fingerprint(fingerprint,
                prior.get('context', {}).get('expression_capability'))
            current_capability = capability_material_fingerprint(fingerprint, expression_value)
            require(previous_capability == descriptor.get('previous_capability_fingerprint')
                    and current_capability == descriptor.get('capability_fingerprint')
                    and previous_capability != current_capability, 'capability_only_fingerprint_delta')
            expression_feedback.update(previous_capability_fingerprint=previous_capability,
                capability_fingerprint=current_capability,
                addressed_role='SIGNED_PROMPT_CAPABILITY_LIMITATION_ONLY_OTHER_LIMITATIONS_RETAINED',
                renderer_math_changed=False, new_market_information=False)
            if negative is not None:
                expression_feedback.update(original_status='EXECUTION_FAILURE', original_format_valid=False,
                    negative_interpretation='ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION',
                    authority_scope='GOVERNANCE_ONLY', original_model_sha256=negative['original_model_sha256'])
    if previous_projection is not None:
        previous = material_fingerprint(previous_projection)
        require(previous != fingerprint or delta_value is not None or expression_value is not None, 'material_unchanged')
    else:
        # Legacy packets supplied coverage/stats, not a per-bar material view.
        observations = prior['task']['params']['input_artifact']['observations']
        allowed = ({'frozen_development_market_coverage',
                    'frozen_development_trial_outcome_records_v1',
                    'frozen_development_cost_and_gate_findings_v1'}
                   if descriptor['schema_version'] == METADATA_SCHEMA
                   else {'frozen_development_market_coverage'})
        require(isinstance(observations, list) and observations
                and all(isinstance(x, dict) and x.get('kind') in allowed for x in observations)
                and any(x.get('kind') == 'frozen_development_market_coverage'
                        and type(x.get('ohlcv_rows')) is int for x in observations), 'legacy_visibility_unreviewed')
        previous = digest({'schema_version': 'legacy_model_visible_observations_v1', 'observations': observations})
    require(previous == descriptor.get('previous_material_fingerprint') and
            (previous != fingerprint or delta_value is not None or expression_value is not None),
            'previous_material_binding')
    context = {'schema_version': CONTEXT, 'request_contract': REQUEST_CONTRACT,
        'descriptor_reference': copy.deepcopy(descriptor_reference),
        'projection_reference': copy.deepcopy(projection_ref),
        'authority_reference': copy.deepcopy(descriptor['authority_reference']),
        'material_fingerprint': fingerprint, 'prior_decision_sha256': decision_ref['sha256'],
        'source_sequence': source, 'target_sequence': target}
    if corrected:
        context['prior_abstention_disposition_reference'] = copy.deepcopy(descriptor['prior_abstention_disposition'])
    if context_delta:
        context['observed_execution_context_reference']=copy.deepcopy(descriptor['observed_execution_context_reference'])
    if expression:
        context['expression_migration_reference'] = copy.deepcopy(descriptor['expression_migration_reference'])
    result = {'descriptor': descriptor, 'context': context, 'projection': verified,
            'observed_execution_context':delta_value,
            'expression_capability': expression_value,
            'expression_previous_abstention': expression_feedback,
            'feedback_correction': feedback_correction(root, policy, descriptor),
            'prior_request': prior, 'prior_decision': original_decision,
            'planning_decision':decision}
    if prompt_projection:
        # Existing supply verifies this effective view against original canonical
        # custody; raw failure/usage stay available and their bytes stay frozen.
        result['original_prior_decision'] = original_decision
        result['prior_decision'] = decision
        result['capability_fingerprint'] = current_capability
        result['previous_capability_fingerprint'] = previous_capability
        if negative is not None:
            result['governance_negative'] = negative
        grammar_context = {'material_projection': verified, 'material_reopen': context,
                           'expression_capability': expression_value}
        result['request_grammar_projection'] = prospective_request_grammar(root, policy, grammar_context, result)
        require(result['request_grammar_projection'] is not None, 'prompt_projection_metadata_required')
    return result


def initial_material(root, policy, descriptor_reference):
    """Frozen material is an input, not a privilege earned by a paid abstention."""
    d = json_reference(root, descriptor_reference)
    require(d.get('schema_version') == INITIAL_SCHEMA, 'initial_schema')
    require(d.get('feedback_correction_reference') is None, 'initial_correction_requires_explicit_contract')
    require(d.get('policy_sha256') == digest(policy)
            and json_reference(root, d['policy_reference']) == policy, 'initial_policy_binding')
    require(d['policy_reference']['path'] ==
            f"11_packages/research_supply/{policy['policy_id']}/policy.json", 'initial_policy_path')
    require(d.get('authority_reference') == policy['mission_source']
            and d.get('expires_at') == policy['expires_at'], 'initial_authority')
    read_reference(root, d['authority_reference'])
    require(d.get('material_role') == 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION',
            'initial_material_role')
    refs = d['source_inputs']
    require(set(refs) == {'bundle', 'manifest', 'task'}, 'initial_source_set')
    template = json_reference(root, policy['template'])
    require(refs['bundle'] == template['market_input'] and template['sample_class'] == SAMPLE,
            'initial_template_source')
    spec = json_reference(root, d['specification_reference'])
    projection = json_reference(root, d['projection_reference'])
    require(spec.get('authority_reference') == d['authority_reference'], 'initial_spec_authority')
    from research_material_projection import verify_material_projection, material_fingerprint
    verified = verify_material_projection(projection,
        *(read_reference(root, refs[k]) for k in ('bundle', 'manifest', 'task')), spec)
    require(verified['market']['pair'] == policy['asset'] and verified['sample_class'] == SAMPLE
            and verified['ohlcv']['rows'], 'initial_scope')
    require(material_fingerprint(verified) == d.get('material_fingerprint'), 'initial_fingerprint')
    binding = {'schema_version': INITIAL_SCHEMA,
        'descriptor_reference': copy.deepcopy(descriptor_reference),
        'projection_reference': copy.deepcopy(d['projection_reference']),
        'authority_reference': copy.deepcopy(d['authority_reference']),
        'material_fingerprint': d['material_fingerprint'],
        'material_role': d['material_role']}
    return {'descriptor': d, 'context': binding, 'projection': verified}


def prospective_request_grammar(root, policy, context, material_proof):
    """Derive only at a new-context boundary, never augment a frozen context."""
    if 'proposal_interface' not in policy:
        return None
    from research_supply_migration import descriptor, renderer_reference, REQUEST_GRAMMAR
    spec = descriptor(root, policy, 'proposal_interface')
    if 'request_grammar' not in spec:
        return None
    require(spec['request_grammar'] == REQUEST_GRAMMAR, 'request_grammar_metadata')
    from research_supply_versions import verify_current
    verify_current(root, policy)
    from research_proposal_interface import verify_interface, request_expression_v3
    require(verify_interface(root, policy) == spec, 'request_grammar_descriptor')
    renderer = renderer_reference(root, policy, context)
    read_reference(root, renderer)
    # Use the already reconstructed material proof. Calling validator_inputs here
    # would recurse through verify_material_context and this marker verifier.
    binding = context.get('material_initial') if 'material_initial' in context else context.get('material_reopen')
    require(binding == material_proof['context'] and context.get('material_projection') == material_proof['projection'],
            'request_grammar_material_binding')
    refs = material_proof['descriptor']['source_inputs']
    task = json_reference(root, refs['task'])
    manifest = json_reference(root, refs['manifest'])
    from research_development_materializer import _dsl_module
    renderer_module = _dsl_module({**renderer, 'path': str(Path(root)/renderer['path'])})
    inputs = (renderer_module, task['params'], manifest, policy['risk_limits'])
    require(request_expression_v3(context['material_projection']['feature_scope'], inputs),
            'request_grammar_renderer_behavior')
    return {'schema_version': REQUEST_GRAMMAR['schema_version'],
            'execution_schema': 'deterministic_hypothesis_dsl_v3', 'renderer': copy.deepcopy(renderer)}


def verify_initial_context(root, policy, context, *, for_admission=False):
    require(context.get('feedback_correction') is None, 'initial_correction_requires_explicit_contract')
    binding = context.get('material_initial')
    require(isinstance(binding, dict), 'initial_context_missing')
    proof = initial_material(root, policy, binding['descriptor_reference'])
    require(binding == proof['context'] and context.get('material_projection') == proof['projection'],
            'initial_context_changed')
    if 'request_grammar_projection' in context or for_admission:
        expected = prospective_request_grammar(root, policy, context, proof)
        require(('request_grammar_projection' not in context and expected is None)
                or (expected is not None and context.get('request_grammar_projection') == expected),
                'initial_request_grammar_binding')
    return proof


def verify_material_context(root, policy, context):
    """Select one explicit, reconstructed material edge; never invent a binding."""
    initial, reopened = 'material_initial' in context, 'material_reopen' in context
    require(initial != reopened, 'exactly_one_material_context')
    if initial:
        return verify_initial_context(root, policy, context)
    binding = context['material_reopen']
    require(isinstance(binding, dict) and type(binding.get('target_sequence')) is int,
            'reopen_target_sequence')
    return reconstruct(root, policy, {'context': context, 'sequence': binding['target_sequence']})


def eligible(root, policy, registry, rounds, choose, now):
    """Only refine the existing ABSTAIN wait; never bypass other decision gates."""
    if choose.get('status') != 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE':
        return None
    ref = (registry.get('development_supply') or {}).get('material_reopen')
    if ref is None:
        return None
    require(timestamp(policy['not_before']) <= now < timestamp(policy['expires_at']), 'expired')
    require(rounds and all(row.get('decision') for row in rounds), 'pending_request')
    # Budget gates normally precede this edge, and remain defensively enforced.
    economic_cap = policy['budget']['max_economic_executions']
    published = sum(row['decision'].get('status') == 'PROGRAM_PUBLISHED' for row in rounds)
    finite = policy.get('finite_allocation')
    finite_zero = (economic_cap == 0 and published == 0
                   and isinstance(finite, dict)
                   and set(finite) == {'schema_version', 'decision_id', 'resource_id'}
                   and finite['schema_version'] == 'research_finite_allocation_v1'
                   and not ({'delegated_allocation', 'operational_allocation', 'same_contract_repair'} & set(policy)))
    require(len(rounds) < policy['budget']['max_proposals']
            and (finite_zero or published < economic_cap), 'budget_consumed')
    proof = resolve(root, policy, ref)
    require(rounds[-1]['decision'].get('status') == 'HONEST_ABSTAIN'
            or (proof.get('governance_negative') is not None
                and rounds[-1]['decision'].get('status') == 'EXECUTION_FAILURE'), 'latest_not_abstain')
    admission_authority(registry, proof['context'])
    descriptor = proof['descriptor']
    if descriptor['source_sequence'] != len(rounds) or descriptor['target_sequence'] != len(rounds)+1:
        return None  # This immutable edge is consumed or no longer applicable.
    decision = proof['prior_decision']
    if proof['descriptor'].get('schema_version') in {CORRECTED_SCHEMA,CONTEXT_DELTA_SCHEMA}:
        from research_development_supply import planning_rounds
        original = {'directory': rounds[-1]['directory'], 'request': proof['prior_request'],
                    'decision': decision, 'sequence': descriptor['source_sequence']}
        decision = planning_rounds(root, policy, [original])[-1]['decision']
        require(decision.get('status') == 'HONEST_ABSTAIN'
                and decision.get('planning_disposition', {}).get('version') ==
                'verified_null_execution_abstention_v1', 'current_verified_abstention')
    require(rounds[-1]['request'] == proof['prior_request']
            and rounds[-1]['decision'] == decision, 'current_predecessor_changed')
    fingerprint = proof['context']['material_fingerprint']
    knowledge=(proof.get('observed_execution_context') or {}).get('semantic_execution_sha256')
    expression = proof.get('expression_capability')
    require(not any(row['request'].get('context', {}).get('material_reopen',{}).get('material_fingerprint')==fingerprint
                    and (knowledge is None or row['request'].get('context',{}).get('observed_execution_context',{}).get('semantic_execution_sha256')==knowledge)
                    and (expression is None or same_prompt_capability(
                        row['request'].get('context',{}).get('expression_capability'), expression))
                    for row in rounds), 'material_already_reserved')
    return proof


def reconstruct(root, policy, request):
    context = request.get('context') or {}
    selected = context.get('material_reopen')
    require(isinstance(selected, dict) and selected.get('schema_version') == CONTEXT, 'context_schema')
    proof = resolve(root, policy, selected['descriptor_reference'])
    require(selected == proof['context'] and context.get('material_projection') == proof['projection']
            and request['sequence'] == proof['descriptor']['target_sequence'], 'frozen_request_context_changed')
    require(context.get('feedback_correction') == proof.get('feedback_correction'), 'feedback_correction_binding')
    require(context.get('observed_execution_context')==proof.get('observed_execution_context'),
            'observed_execution_context_binding')
    require(context.get('expression_capability')==proof.get('expression_capability'), 'expression_capability_binding')
    require(context.get('expression_previous_abstention')==proof.get('expression_previous_abstention'),
            'expression_abstention_feedback_binding')
    require(context.get('request_grammar_projection') == proof.get('request_grammar_projection'),
            'request_grammar_reopen_binding')
    return proof
