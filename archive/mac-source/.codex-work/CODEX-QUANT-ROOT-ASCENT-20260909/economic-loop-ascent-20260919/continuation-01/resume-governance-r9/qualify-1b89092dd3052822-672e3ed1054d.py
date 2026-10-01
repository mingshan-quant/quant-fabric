"""Real-source, model-free Builder regression; no production effects."""
import copy
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

N = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
CANDIDATE = Path(sys.argv[1])
sys.path[:0] = [str(CANDIDATE), str(R / '10_scripts')]
from research_development_supply import load, checked, compact_context, REGISTRY
from research_development_supply_contract import model_request, digest, encoded, sha
from research_development_governance import (
    ref_at, envelope, make_child, bind_context, validate_context, verify_child,
)
from research_program_controller import program_runtime
from research_material_projection import request_transport_proof

checks = []
def check(name, fn):
    fn(); checks.append(name)

def reject(name, fn):
    try: fn()
    except (ValueError, KeyError, TypeError): checks.append(name)
    else: raise AssertionError(name + ': accepted invalid input')

eref = ref_at(R, N / 'delegation-envelope.json')
value, base = envelope(R, eref, datetime.now(timezone.utc))
policy = make_child(value, base, eref, 1, value['history_policies'])
reg = load(R / REGISTRY)
active = [r for r in reg['programs'] if r.get('enabled')]
assert len(active) == 1
program = load(checked(R, active[0])); selection, evidence = program_runtime(program, R)
ctx = bind_context(R, policy, compact_context(program, selection, evidence, [], R))
obs = load(checked(R, base['template']))['model_observations']
task = model_request(policy, 1, ctx, obs)
request = {'context': ctx, 'task': task, 'sequence': 1}
reg['development_governance'] = dict(eref, enabled=True)
validate_context(R, policy, request, reg)
checks.append('real_sources_and_six_old_decisions_bind_before_new_request')
assert len(ctx['previous_proposals']) == 6
assert 'signals_missing' in task['params']['research_request']
assert 'no_nonmissing_value_can_satisfy' in task['params']['research_request']
assert 'Only summary statistics' in task['params']['research_request']
checks.append('actual_rejection_and_abstain_reasons_visible_not_only_archived')
projection = task['params']['input_artifact']['observations'][-1]['projection']
assert projection['ohlcv']['rows'] == ctx['material_projection']['ohlcv']['rows'][-96:]
assert projection['transport_view']['omitted_earlier_rows'] == 145
assert projection['ohlcv']['full_member_rows'] == 9984
assert len(ctx['material_projection']['ohlcv']['rows']) == 241
checks.append('explicit_outcome_blind_view_exact_rows_full_executor_window_unchanged')
assert model_request(policy, 1, ctx, obs) == task
checks.append('restart_reconstruction_byte_identical')
changed = copy.deepcopy(request); changed['context']['previous_proposals'][3]['reason'] = 'rewritten'
reject('feedback_mutation_rejected', lambda: validate_context(R, policy, changed, reg))
changed = copy.deepcopy(request); changed['context']['material_projection']['ohlcv']['rows'][-1][4] += 1
reject('source_value_mutation_rejected', lambda: validate_context(R, policy, changed, reg))
revoked = copy.deepcopy(reg); revoked['development_governance']['enabled'] = False
reject('revoked_delegation_rejected', lambda: validate_context(R, policy, request, revoked))
validate_context(R, policy, request, revoked, False)
checks.append('revocation_does_not_erase_executed_history')
for name, mutate in (
    ('child_budget', lambda p: p['budget'].update(max_proposals=3)),
    ('child_expiry', lambda p: p.update(expires_at='2027-01-01T00:00:00Z')),
    ('child_parent', lambda p: p['delegated_allocation'].update(prior_policies=[])),
    ('child_profile', lambda p: p['research_profile']['policy'].update(retries=1)),
):
    changed = copy.deepcopy(policy); mutate(changed)
    reject(name + '_mutation_rejected', lambda: verify_child(R, changed))
reject('envelope_expiry_rejected', lambda: envelope(R, eref, datetime(2027, 1, 1, tzinfo=timezone.utc)))
legacy_path = R / '11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/requests/002/request.json'
legacy = load(legacy_path)
assert model_request(base, 2, legacy['context'], obs) == legacy['task']
checks.append('accepted_R7_request_reconstructs_exact_original_bytes')
before = sha(legacy_path.read_bytes())
preimage = N/'deployment/preimage'
if not preimage.is_dir(): preimage = R/'10_scripts'
spec = importlib.util.spec_from_file_location('restored_supply_contract', preimage/'research_development_supply_contract.py')
restored = importlib.util.module_from_spec(spec); spec.loader.exec_module(restored)
projection_spec = importlib.util.spec_from_file_location('restored_material_projection', preimage/'research_material_projection.py')
restored_projection = importlib.util.module_from_spec(projection_spec); projection_spec.loader.exec_module(restored_projection)
from unittest.mock import patch
with patch.dict(sys.modules, {'research_material_projection': restored_projection}):
    assert restored.model_request(base, 2, legacy['context'], obs) == legacy['task']
assert sha(legacy_path.read_bytes()) == before
checks.append('isolated_preimage_behavior_restored_not_just_compiled')
assert all(policy[k] == base[k] for k in ('research_profile', 'worker_identity', 'template', 'risk_limits'))
checks.append('cost_data_risk_worker_profile_unchanged')
out = {'at': datetime.now(timezone.utc).isoformat(), 'status': 'BUILDER_PASS',
       'checks': checks, 'transport': request_transport_proof(json.loads(encoded(task))),
       'source_hashes': {name: sha((CANDIDATE/name).read_bytes()) for name in (
           'research_development_governance.py','research_development_supply.py','research_development_supply_contract.py',
           'research_material_projection.py','research_proposal_guidance.py')},
       'model_calls': 0, 'economic_executions': 0, 'no_production_write': True,
       'acceptance': False}
print(json.dumps(out))
