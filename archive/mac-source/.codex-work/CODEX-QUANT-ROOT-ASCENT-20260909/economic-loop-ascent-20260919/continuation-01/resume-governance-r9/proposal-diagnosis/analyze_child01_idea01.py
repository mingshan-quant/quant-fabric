"""Read-only snapshot audit; writes only its generated receipt beside this file."""
import copy
import importlib.util
import json
from collections import Counter
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from audit_history import HERE, C, FRESH, canonical, encoded, sha, write

MAIN = HERE.parent
SNAPSHOT = MAIN / 'observations/20260920T045937617123Z.json'
CANDIDATE = MAIN / 'candidate-ee3e008482f6d9bc'
OUTPUT = 'CHILD01_IDEA01_CHECKS.json'


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


def main():
    checks, pins = [], {}

    def require(value, name):
        if not value:
            raise ValueError(name)
        checks.append(name)

    def read(path):
        path = Path(path)
        raw = path.read_bytes()
        pins[str(path)] = sha(raw)
        return raw

    before = {str(p): sha(p.read_bytes()) for p in HERE.rglob('*')
              if p.is_file() and p.name != OUTPUT}
    read(Path(__file__))
    read(HERE / 'audit_history.py')
    snapshot = json.loads(read(SNAPSHOT))
    frozen = json.loads(read(MAIN / 'frozen/delivery-manifest.json'))
    request_ref = snapshot['children'][0]['rounds'][0]['request']
    policy_ref = snapshot['children'][0]['policy']
    raw_ref = snapshot['raw'][0]
    request, policy, raw = request_ref['value'], policy_ref['value'], raw_ref['value']
    context, task = request['context'], request['task']
    params, artifact, model = task['params'], raw['research_artifact'], raw['model_response']
    original_model = canonical(model)
    require(sha(encoded(request)) == request_ref['sha256'], 'exact_request_file_hash')
    require(sha(encoded(policy)) == policy_ref['sha256'], 'exact_policy_file_hash')
    require(sha(canonical(policy)) == request['policy_sha256'] == params['supply_policy_sha256'], 'policy_semantic_binding')
    require(sha(canonical(context)) == request['context_sha256'], 'full_context_hash')
    require(model == artifact['parsed_response'], 'raw_model_equals_parsed_response')
    output_sha = sha(json.dumps(model, ensure_ascii=False, sort_keys=True).encode())
    require(output_sha == raw['model_output_sha256'], 'model_output_object_hash')
    require(params['challenge_nonce'] == model['challenge_nonce'] and raw['challenge_nonce_match'], 'nonce_exact')
    require(raw['input_artifact'] == params['input_artifact'], 'actual_input_artifact_exact')

    sys.path[:0] = [str(FRESH / '10_scripts'), str(C / 'grammar-r6/preimage')]
    paths = {
        'projection': CANDIDATE / 'research_material_projection.py',
        'supply': CANDIDATE / 'research_development_supply_contract.py',
        'dsl': FRESH / '10_scripts/deterministic_hypothesis_dsl.py',
        'feasibility': FRESH / '10_scripts/research_proposal_feasibility.py',
        'materializer': FRESH / '10_scripts/research_development_materializer.py',
        'guide': CANDIDATE / 'research_proposal_guidance.py',
    }
    for path in paths.values():
        read(path)
    read(C / 'grammar-r6/preimage/artifact_rebind_template.py')
    for key in ('projection', 'supply', 'guide'):
        binding = next(x for x in frozen['deployed_runtime'] if Path(x['path']).name == paths[key].name)
        require(pins[str(paths[key])] == binding['sha256'], 'frozen_deployed_pin_' + key)
    require(read(HERE / 'proposal_guidance.py') == read(paths['guide']), 'final_guide_byte_identical')
    projection = module(paths['projection'], 'r9_child_material_projection')
    supply = module(paths['supply'], 'r9_child_supply_contract')
    dsl = module(paths['dsl'], 'r9_child_dsl')
    feasibility = module(paths['feasibility'], 'research_proposal_feasibility')
    materializer = module(paths['materializer'], 'r9_child_materializer')
    transport = projection.request_transport_proof(task)
    require(transport['input_sha256'] == raw['input_request_sha256'] == artifact['input_request_sha256']
            == model['input_request_sha256'], 'windows_crlf_input_hash_reproduced')
    require(transport['prompt_sha256'] == artifact['prompt_sha256'] == artifact['transport_prompt_sha256'], 'actual_prompt_hash_reproduced')
    require(raw['status_ok'] and raw['input_binding_valid'] and not raw['response_schema_errors'], 'captured_worker_success_not_economic_success')

    marker = 'Do not assert advantage from the slice; abstain if material is still insufficient. '
    require(params['research_request'].count(marker) == 1, 'unambiguous_feedback_suffix')
    visible = json.loads(params['research_request'].split(marker, 1)[1])
    require(len(visible['previous_proposals']) == len(context['previous_proposals']) == 6, 'six_decisions_visible')
    for i, (full, shown) in enumerate(zip(context['previous_proposals'], visible['previous_proposals'])):
        expected = {k: v for k, v in full.items() if k not in {'decision_reference', 'request_reference'}}
        expected['custody_pointer'] = '/previous_proposals/' + str(i)
        require(shown == expected, 'all_stored_feedback_fields_visible_' + str(i))
        old = json.loads(read(HERE / 'fixtures' / (full['task_id'] + '.json')))
        require(sha(encoded(old['request'])) == full['request_reference']['sha256'], 'old_request_custody_' + str(i))
    counts = dict(Counter(x['status'] for x in visible['previous_proposals']))
    require(counts == {'EXECUTION_FAILURE': 3, 'PROPOSAL_REJECTED': 2, 'HONEST_ABSTAIN': 1}, 'actual_feedback_status_counts')
    require(visible['material_feedback_projection']['full_context_sha256'] == request['context_sha256'], 'relocated_custody_hash_bound')
    latest_archive = json.loads(read(C / 'material-chain/20260920T032608111089Z.json'))
    latest_decision = latest_archive['decision']['value']
    require(context['previous_proposals'][-1]['reason'] == latest_decision['reason'], 'latest_reason_exact_stored_500_chars')
    require(len(context['previous_proposals'][4]['reopen_if']) == 7, 'all_seven_abstain_reopen_reasons_visible')

    full = context['material_projection']
    obs = next(x for x in params['input_artifact']['observations'] if x['kind'] == 'frozen_material_projection')
    view = obs['projection']
    require(sha(encoded(full)) == obs['projection_reference']['sha256'], 'frozen_241_projection_hash')
    require(view['ohlcv']['rows'] == full['ohlcv']['rows'][-96:], 'fixed_last_96_exact_not_outcome_selected')
    require(view['transport_view']['source_rows'] == len(full['ohlcv']['rows']) == 241
            and view['transport_view']['shown_rows'] == 96
            and view['transport_view']['omitted_earlier_rows'] == 145, 'view_scope_counts')
    require(view['ohlcv']['full_member_rows'] == 9984 and view['transport_view']['executor_unchanged']
            and not view['transport_view']['selection_uses_outcomes'], 'unchanged_executor_scope_claim')
    require(view['ohlcv']['rows_sha256'] == projection.digest(projection.normalized_numbers(view['ohlcv']['rows'])), 'visible_rows_hash')

    contract = model['freqtrade_followup']['execution_contract']
    normalized = supply.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
    require(canonical(normalized['execution_contract']) == canonical(contract), 'normalization_does_not_rewrite_ast')
    require(normalized['parent_lineage'] == context['parent_lineage'], 'parent_lineage_exact')
    require(not normalized['independent_mechanism_increment'], 'no_independent_mechanism_credit')
    proof = feasibility.analyze_validated_contract(normalized['execution_contract'])
    require(proof['status'] == 'NOT_PROVEN_IMPOSSIBLE' and not proof['reject'], 'outcome_blind_r8_check_not_proof_of_hits')
    fixture_path = C / 'supply-materializer/fixture_inputs.py'
    read(fixture_path)
    fixtures = module(fixture_path, 'retained_child_template_inputs')
    _, template, _, _ = fixtures.inputs()
    template_task = json.loads(read(template['task']['path']))
    manifest = json.loads(read(template['artifact_manifest']['path']))
    require(pins[template['artifact_manifest']['path']] == full['custody']['manifest_sha256'], 'strict_template_manifest_matches_material_custody')
    strict = materializer._validate_dsl(contract, dsl, template_task['params'], manifest, policy['risk_limits'])
    require(canonical(strict) == canonical(contract), 'strict_materializer_passes_without_ast_rewrite')
    synthetic = copy.deepcopy(model)
    synthetic['hypothesis'] = 'Synthetic test-only contradictory prose: no permitted AST conversion.'
    synthetic['falsifiers'] = ['Synthetic prose cannot change executable parameters.']
    probe = supply.normalize_proposal(synthetic, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
    require(probe['execution_key'] == normalized['execution_key'] and probe['execution_contract'] == contract, 'prose_change_cannot_silently_change_ast')
    require(canonical(model) == original_model, 'original_model_unchanged_in_memory')

    events = snapshot['canonical']
    require(all(x['value']['task_id'] == task['task_id'] for x in events), 'canonical_task_identity')
    lifecycle = [x for x in events if x['ledger'].endswith('/tasks.jsonl')]
    require([x['value']['status'] for x in lifecycle] == ['pending', 'claimed', 'running', 'completed'], 'research_lifecycle_exact')
    ev = next(x for x in events if x['ledger'].endswith('/evidence_index.jsonl'))
    evidence = ev['value']
    attestation = evidence['producer_attestation']
    require(evidence['content_sha256'] == raw_ref['sha256'] == attestation['artifact_binding']['artifact_sha256']
            and evidence['stored_as'] == Path(raw_ref['path']).name, 'hub_declared_raw_identity_chain')
    require(attestation['lineage']['task_id'] == task['task_id']
            and attestation['lineage']['evidence_id'] == evidence['evidence_id']
            and attestation['lineage']['claim_id'] == lifecycle[-1]['value']['claim_id'], 'claim_and_evidence_lineage')
    require(attestation['attestation_status'] == 'VERIFIED' and attestation['artifact_binding']['bound']
            and attestation['artifact_binding']['hub_computed'], 'captured_hub_node_attestation')

    publication_path = FRESH / '10_scripts/research_development_publication.py'
    read(publication_path)
    observer = read(MAIN / 'observe.py').decode()
    program = policy['policy_id'] + '-run-' + str(request['sequence']).zfill(2)
    expected_task = program + '-trial-001'
    require(program.startswith('economic-loop-c01-governed') or 'supply' in program, 'expected_economic_program_passes_collector_name_filter')
    require('decision.json' not in snapshot['children'][0]['rounds'][0]
            and 'publication.json' not in snapshot['children'][0]['rounds'][0]
            and program not in [x['program']['program_id'] for x in snapshot['programs']], 'no_new_program_publication_captured_at_cutoff')
    require("item.get('evidence_type')=='deepseek_harness_real_research'" in observer, 'collector_raw_scope_is_research_only')
    require(all(sha(Path(p).read_bytes()) == h for p, h in pins.items()), 'all_read_inputs_unchanged')
    require(all(sha(Path(p).read_bytes()) == h for p, h in before.items()), 'all_preexisting_sidecar_files_unchanged')
    result = {
        'classification': 'BUILDER_READ_ONLY_NATURAL_PROPOSAL_AUDIT_NOT_ACCEPTANCE',
        'snapshot_at': snapshot['at'], 'canonical_head': snapshot['canonical_head'],
        'checks_passed': len(checks), 'checks': checks,
        'input_pins': [{'path': p, 'sha256': h} for p, h in sorted(pins.items())],
        'request_reference': {k: v for k, v in request_ref.items() if k != 'value'},
        'raw_reference': {k: v for k, v in raw_ref.items() if k != 'value'},
        'raw_extraction_canonical_sha256': sha(canonical(raw)),
        'raw_hash_scope': 'original byte hash collector-declared and canonically linked; local extraction hash distinct',
        'model_output_sha256': output_sha, 'parsed_compact_json_characters': len(original_model),
        'transport': transport, 'worker_actual_argv_utf16_units': artifact['prompt_transport']['argv_utf16_units'],
        'feedback_status_counts': counts, 'latest_stored_reason_characters': len(latest_decision['reason']),
        'feedback_limit': 'Complete stored projected fields, not all prior raw prompts/stdout. Failure reasons are null; latest reason pre-truncated to 500 chars.',
        'dsl_sha256': sha(canonical(contract)), 'execution_key_local': normalized['execution_key'],
        'prior_execution_duplicate_check': 'Not performed against live registry; local normalization used empty prior_keys.',
        'composed_lookback_bars': {'px_proxy': 1, 'px_mean': 91, 'px_z': 91},
        'feasibility': proof, 'research_evidence_id': evidence['evidence_id'],
        'canonical_events': [{'commit_seq': x['commit_seq'], 'ledger': x['ledger'],
            'status': x['value'].get('status'), 'event': x['value'].get('event')} for x in events],
        'model_identity_scope': {'model': attestation['model'], 'provider': attestation['provider']},
        'publication_observed': False, 'economic_result_observed_for_this_proposal': False,
        'expected_if_existing_supply_publishes': {'program_id': program, 'trial_id': 'trial',
            'candidate_id': program + '-trial', 'task_id': expected_task,
            'program_path': '11_packages/research_programs/' + program + '/program.json'},
        'collector_gaps': ['raw[] only loads research evidence, not freqtrade_min_backtest',
            'active registry programs only; snapshot can miss superseded economic programs',
            'task lifecycle and evidence index queried; task_results ledger not collected'],
        'scope': {'network_calls': 0, 'model_calls': 0, 'economic_executions': 0,
            'protected_outcomes': 0, 'production_edits': 0, 'acceptance': False},
        'files_changed': [str(HERE / name) for name in
            ('analyze_child01_idea01.py', OUTPUT, 'CHILD01_IDEA01_ANALYSIS.md')],
        'frozen_guide_sha256': pins[str(HERE / 'proposal_guidance.py')],
    }
    write(OUTPUT, result)
    print(json.dumps({'checks_passed': len(checks), 'receipt_sha256': sha((HERE / OUTPUT).read_bytes()),
                      'execution_key_local': normalized['execution_key'], 'transport': transport,
                      'expected_economic_program': program}, indent=2))


if __name__ == '__main__':
    main()
