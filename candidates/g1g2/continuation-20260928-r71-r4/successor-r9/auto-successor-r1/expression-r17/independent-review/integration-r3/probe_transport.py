"""Snapshot-backed offline build-path/transport probe; no authority bypass claims."""
import copy
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT/'candidate/10_scripts'), str(ROOT/'source/10_scripts')]
import research_material_contract as material
import research_material_projection as projection
import research_proposal_interface as interface
import research_supply_migration as migration
import research_development_supply as supply
import research_development_material_reopen as reopen

SNAPSHOT = ROOT/'evidence/context-20260930T090951Z.json'
snap = json.loads(SNAPSHOT.read_bytes())
files = {f['path']: f for f in snap['files']}
def get(suffix):
    rows = [f['value'] for p,f in files.items() if p.endswith(suffix)]
    assert len(rows) == 1, suffix
    return copy.deepcopy(rows[0])
policy = get('/policy.json')
request = get('/requests/001/request.json')
decision = get('/requests/001/decision.json')
initial = get('/initial-material.json')
template = files[policy['template']['path']]['value']
scope = request['context']['material_projection']['feature_scope']
raw = request['task']['params']['research_request'].split('Verified material summary: ',1)[1]
summary, _ = json.JSONDecoder().raw_decode(raw)
old_context = copy.deepcopy(request['context'])

def ref(path):
    return {'path': path, 'sha256': '1'*64}
migration_ref = ref('04_reports/independent-synthetic-expression-migration.json')
expression_scope = {'schema_version': migration.EXPRESSION_SCHEMA,
    'expression_capability': migration.EXPRESSION_CAPABILITY,
    'renderer_revision': {'original_template': policy['template'],
        'historical_renderer': template['materializer']['dsl_source'],
        'current_renderer': ref('10_scripts/deterministic_hypothesis_dsl.py')},
    'unit_fixture_not_acceptance': True}
binding = {'schema_version': 'supply_material_reopen_context_v1',
    'request_contract': projection.PROMPT_CONTRACT,
    'descriptor_reference': ref('04_reports/independent-synthetic-reopen.json'),
    'projection_reference': initial['projection_reference'],
    'authority_reference': policy['mission_source'], 'material_fingerprint': initial['material_fingerprint'],
    'prior_decision_sha256': files[next(p for p in files if p.endswith('/requests/001/decision.json'))]['sha256'],
    'source_sequence': 1, 'target_sequence': 2, 'expression_migration_reference': migration_ref}
new_context = copy.deepcopy(old_context)
new_context.pop('material_initial')
new_context['material_reopen'] = binding
new_context['expression_capability'] = migration.expression_context(expression_scope)
new_context['expression_previous_abstention'] = {
    'schema_version': 'expression_previous_abstention_v1',
    'task_id': request['task']['task_id'],
    'prior_decision_sha256': binding['prior_decision_sha256'],
    'source_evidence_sha256': decision['source_reference']['sha256'],
    'limitations': copy.deepcopy(decision['reopen_if']),
    'addressed_limitation_sha256': reopen.limitation_digest(decision['reopen_if'][0]),
    'role': 'HISTORICAL_PLANNING_LIMITATIONS_NOT_ECONOMIC_REJECTION'}
new_context['previous_proposals'] = [supply.compact_proposal_feedback({
    'status': decision['status'], 'reason': decision.get('reason'),
    'hypothesis': decision.get('hypothesis'), 'execution_key': decision.get('execution_key'),
    'rejection_detail': decision.get('rejection_detail')})]

def build(context, sequence):
    value = copy.deepcopy(summary)
    value['schema_version'] = material.SCHEMA if 'expression_capability' in context else material.LEGACY_SCHEMA
    # Full archive/acceptance verification cannot be reconstructed from this small
    # snapshot. Only those upstream proofs are stubbed; actual composition/guard runs.
    with patch.object(material, 'verified_material', return_value=value), \
            patch.object(interface, 'validator_inputs', return_value=(None,None,None,None)), \
            patch.object(interface, 'strict_validate'):
        return material.build_request(ROOT, policy, sequence, context, template['model_observations'])

def main():
    before = copy.deepcopy(policy)
    old = build(old_context,1)
    result = {'snapshot_sha256': supply.sha(SNAPSHOT.read_bytes()),
        'upstream_proofs_stubbed': ['verified_material', 'validator_inputs', 'strict_validate'],
        'real_functions': ['material.build_request','material.grammar','projection.build_material_request',
            'projection.compose_material_request','projection.request_transport_proof'],
        'old_task_exact': old == request['task'], 'old_transport': projection.request_transport_proof(old)}
    try:
        guard = projection.request_transport_proof
        def recording_guard(task):
            result['new_schema_advertised_before_guard'] = 'deterministic_hypothesis_dsl_v3' in task['params']['research_request']
            result['new_dedup_key'] = task['params']['dedup_key']
            result['expression_v5_selects_lossless_v2'] = projection.lossless_v2_enabled(policy,new_context)
            result['expression_v5_selects_expression_lossless'] = projection.expression_lossless_enabled(policy,new_context)
            return guard(task)
        with patch.object(projection,'request_transport_proof',side_effect=recording_guard):
            new = build(new_context,2)
        result['new_transport'] = projection.request_transport_proof(new)
        result['new_schema_advertised'] = 'deterministic_hypothesis_dsl_v3' in new['params']['research_request']
    except Exception as exc:
        result['new_error'] = {'type':type(exc).__name__, 'message':str(exc)}
    result['policy_unchanged'] = policy == before
    result['paid_or_sign_or_production_execution'] = False
    (HERE/'transport_probe.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))

if __name__ == '__main__':
    main()
