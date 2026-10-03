"""Bounded deployment predicates; no acceptance or production effects."""
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
BASE_REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17')
EXPECTED = ROOT / BASE_REL / 'successor-intake-r34/grammar-propagation-r4/deployment'
PRIOR_SHA = 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'
POLICY_SHA = '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863'
REQUEST_SHA = 'b62d76ebb243ed502ff43d1841d4a2129285218cc47c8a7cb6837aaa8c684b99'
DECISION_SHA = '3619a904a97e330acebf6de16fe862899f7f7573e36373a5857e66146ac5f1d4'
EVIDENCE_SHA = '282a9e852bb00a714dd94d8d7dcb0d0b614b79d4155054bedf663ccf0329dd87'
SCHEMA = 'research_supply_consumer_migration_v3_prompt_capability'
NAMES = frozenset({'research_proposal_interface.py', 'research_material_contract.py',
    'research_supply_migration.py', 'research_development_material_reopen.py',
    'research_development_supply.py', 'research_proposal_abstention.py'})
KEYS = ('consumer_version', 'proposal_interface', 'material_contract')
GRAMMAR = {'schema_version': 'research_request_grammar_projection_v1',
    'capability_source': 'authenticated_validator_inputs_renderer_behavior',
    'v3_operators': ['add', 'subtract', 'divide'],
    'historical_renderer': 'retain_exact_v2_grammar',
    'prospective_context_field': 'request_grammar_projection', 'changes_old_requests': False}
MAX_REFS = 96
FLOOR = 4294967296


def require(ok, reason):
    if not ok:
        raise ValueError('grammar_deployment:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def source_delta(before, after):
    require(len(before) == 24 and set(before) == set(after), 'same_current24')
    require({n for n in before if before[n] != after[n]} == NAMES, 'exact_six_source_delta')
    for name in before:
        require(Path(name).name == name and name.endswith('.py') and name[:-3].isidentifier(), 'source_name')
    require(before['deterministic_hypothesis_dsl.py'] == after['deterministic_hypothesis_dsl.py'] ==
        '7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300', 'unchanged_renderer')


def descriptor_delta(value, before, after, key):
    require(key in KEYS and isinstance(value.get('sources'), list), 'descriptor_shape')
    result = copy.deepcopy(value)
    paths = [r['path'] for r in result['sources']]
    require(len(paths) == len(set(paths)), 'descriptor_duplicate')
    for row in result['sources']:
        name = Path(row['path']).name
        require(row['path'] == '10_scripts/' + name and row['sha256'] == before[name], 'baseline_descriptor_pin')
        row['sha256'] = after[name]
    if key != 'consumer_version':
        require(value['schema_version'] == ('research_proposal_interface_v2' if key == 'proposal_interface'
                else 'research_material_contract_v2') and 'request_grammar' not in value, 'baseline_v2')
        result['request_grammar'] = copy.deepcopy(GRAMMAR)
    return result


def held_registry(before, scope, migration_ref):
    registry = json.loads(before)
    pointer = registry['development_supply']
    require(pointer.get('enabled') is True and {k: pointer[k] for k in ('path', 'sha256')} == scope['policy'], 'current_policy11')
    require('consumer_migration' not in pointer, 'not_old_policy10_migration')
    require('material_reopen' not in pointer, 'no_unfenced_existing_reopen')
    pointer['consumer_migration'] = migration_ref
    pointer['material_reopen_admission_enabled'] = False
    return encoded(registry)


def prompt_effects(effects):
    require(effects.get('historical_negative_interpretation') ==
        'verified_null_execution_abstention_v1', 'baseline_negative_effect')
    result = copy.deepcopy(effects)
    result['historical_negative_interpretation'] = 'verified_format_rejected_semantic_abstention_v2'
    return result


def validate_scope(scope, policy, before, after, effects):
    require(set(scope) == {'schema_version', 'policy', 'policy_id', 'original_descriptors',
        'replacement_descriptors', 'original_source_pins', 'replacement_source_pins', 'effects',
        'expression_capability', 'renderer_projection', 'reopen_basis'}, 'scope_fields')
    require(scope['schema_version'] == SCHEMA and scope['policy_id'] == policy['policy_id'] ==
        'economic-loop-c01-finite-governed-successor-11' and scope['policy']['sha256'] == POLICY_SHA, 'same_policy11')
    require(scope['original_source_pins'] == before and scope['replacement_source_pins'] == after, 'scope_current24')
    source_delta(before, after)
    require(scope['original_descriptors'] == {k: policy[k] for k in KEYS} and
            set(scope['replacement_descriptors']) == set(KEYS) and
            encoded(scope['effects']) == encoded(prompt_effects(effects)), 'authority_unchanged')
    basis = scope['reopen_basis']
    require(set(basis) == {'prior_request', 'prior_decision', 'prior_evidence',
        'addressed_limitation_sha256', 'negative_interpretation_reference'}, 'exact_negative_basis')
    for key, pin in (('prior_request', REQUEST_SHA), ('prior_decision', DECISION_SHA), ('prior_evidence', EVIDENCE_SHA)):
        require(basis[key]['sha256'] == pin, 'original_failure:' + key)
    require(policy['budget']['max_proposals'] == 2 and policy['budget']['max_economic_executions'] == 1, 'original_budget')


def transition_probe_inputs(value, scope):
    require(value.get('schema_version') == 'grammar_transition_r4_offline_probe_inputs_v1'
        and value.get('status') == 'FROZEN_BUILDER_INPUTS_NOT_ACCEPTED_NOT_LAUNCHED'
        and value.get('deployment_authorization') == 'NONE', 'Pasteur_probe_schema')
    require(value.get('source_delta_count') == 6 and value.get('transition_source_count') == 4,
        'Pasteur_six_source_probe')
    for key, pin in (('request001', REQUEST_SHA), ('decision001', DECISION_SHA), ('full_evidence', EVIDENCE_SHA)):
        require(value['local_inputs'][key]['sha256'] == pin, 'Pasteur_original:' + key)
    expected = value['expected']
    require(expected['original_status'] == 'EXECUTION_FAILURE' and expected['original_model_keys'] == 13
        and expected['projected_negative_status'] == 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'
        and expected['authority_scope'] == 'GOVERNANCE_ONLY'
        and expected['proposal_cap'] == 2 and expected['economic_cap'] == 1
        and expected['source_sequence'] == 1 and expected['target_sequence'] == 2
        and expected['request_grammar_projection']['renderer'] == scope['renderer_projection']['renderer'],
        'Pasteur_probe_expectations')
    return copy.deepcopy(value)


def unique_refs(rows):
    refs = {}
    for row in rows:
        require(row['path'] not in refs or refs[row['path']] == row, 'reference_conflict')
        refs[row['path']] = row
    require(0 < len(refs) <= MAX_REFS, 'minimal_reference_bound')
    return list(refs.values())


def launcher_replacement(body, before_pin, old_prefix, new_prefix):
    require(sha(body) == before_pin and old_prefix != new_prefix and body.count(old_prefix.encode()) == 1, 'launcher_CAS')
    return body.replace(old_prefix.encode(), new_prefix.encode(), 1)
