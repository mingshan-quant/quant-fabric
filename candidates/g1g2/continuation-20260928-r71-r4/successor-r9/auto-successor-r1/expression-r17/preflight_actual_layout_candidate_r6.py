"""Read-only actual proposal preflight; no publication, budget or queue writes."""
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
BASE = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
sys.path[:0] = [str(Path(__file__).resolve().parent), str(BASE/'layout-r2'), str(ROOT/'10_scripts')]
pointer = json.loads((ROOT/'09_configs/research_programs_v1.json').read_bytes())['development_supply']
migration_ref = pointer['consumer_migration']
migration_raw = (ROOT/migration_ref['path']).read_bytes()
if hashlib.sha256(migration_raw).hexdigest() != migration_ref['sha256']:
    raise ValueError('probe:migration_reference_changed')
scope_pins = json.loads(migration_raw)['scope']['replacement_source_pins']
bootstrap_path = ROOT/'10_scripts/research_consumer_bootstrap.py'
if hashlib.sha256(bootstrap_path.read_bytes()).hexdigest() != scope_pins[bootstrap_path.name]:
    raise ValueError('probe:bootstrap_identity_changed')
spec = importlib.util.spec_from_file_location('_layout_probe_bootstrap',bootstrap_path)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)
bootstrap.install(ROOT,scope_pins)
from proposal_layout_candidate import derive, digest
import deterministic_hypothesis_dsl as D
import research_development_supply as S
import research_development_materializer as M
from fresh_behavior_identity_candidate import behavior_dsl
from research_development_supply_contract import normalize_proposal, validate_policy

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    directory = ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10/requests/002'
    request_path = directory/'request.json'
    decision_path = directory/'decision.json'
    policy_path = directory.parent.parent/'policy.json'
    required = {
        request_path: '4c1b71f126f2ec896b7254f0f3a8a5f48daf47244b06f938a5aa97f2852b8524',
        decision_path: 'a8378f9abc48ff1f86ee81c52554a67d0db83edf82ee9150cc094ac0ae3fa1ba',
        policy_path: 'a2c919de3ed8390c94072455100b07141fc844a49240f5139cc2b2489f3d802a',
    }
    for path, pin in required.items():
        if sha(path) != pin:
            raise ValueError('original_identity_changed:'+str(path))
    request = S.load(request_path)
    policy = S.load(policy_path)
    registry = S.load(ROOT/S.REGISTRY)
    now = datetime.now(timezone.utc)
    validate_policy(policy, now)
    history = S.canonical_request(ROOT, request['task']['task_id'], policy['canonical_floor'])
    S.authenticate_archival_request(policy, request, history)
    received = S.received_proposal(ROOT, request, history)
    if received['status'] != 'RECEIVED':
        raise ValueError('authenticated_original_result_unavailable')
    model = copy.deepcopy(received['model'])
    derived, derivation = derive(model['freqtrade_followup']['execution_contract'])
    model['freqtrade_followup']['execution_contract'] = derived
    rounds = S.rounds_at(ROOT, policy)
    keys = {r['decision']['execution_key'] for r in rounds if r.get('decision',{}).get('execution_key')}
    keys.update(S.observed_execution_keys(ROOT, registry))
    from fresh_behavior_identity import behavior_dsl as legacy_behavior
    observed = S.observed_execution_keys(ROOT, registry, identity=legacy_behavior)
    output = {'at': now.isoformat(), 'schema_version':'actual_layout_readiness_probe_v1',
        'request': {'path':str(request_path), 'sha256':sha(request_path)},
        'original_decision': {'path':str(decision_path), 'sha256':sha(decision_path)},
        'policy': {'path':str(policy_path), 'sha256':sha(policy_path)},
        'authenticated_source': received['reference'], 'derivation':derivation,
        'observed_semantic_keys':len(keys), 'observed_legacy_behavior_keys':len(observed),
        'candidate_behavior_identity': 'fresh_admission_behavior_v2_arithmetic',
        'cross_version_behavior_equivalence': 'NOT_ASSERTED',
        'new_model_calls':0, 'economic_executions':0, 'dispatch':False,
        'qualification':False, 'correction':False, 'root_mutation':False,
        'fee_statement':'Original model usage retained; unused economic cap is not replay authorization'}
    try:
        proposal = normalize_proposal(model, prior_keys=keys,
            validate_dsl=D.validate_execution_contract,
            feature_scope=request['context']['material_projection']['feature_scope'])
        # Recompute observed contracts using the candidate instead of comparing
        # different identity namespaces or assuming no shared behaviors.
        observed = S.observed_execution_keys(ROOT, registry, identity=behavior_dsl)
        output['observed_candidate_behavior_keys'] = len(observed)
        if digest(behavior_dsl(proposal['execution_contract'])) in observed:
            raise ValueError('duplicate_observed_behavior_requires_separate_governed_replication')
        output.update(dedup='PASS_ACTUAL_OBSERVED_KEYS', execution_key=proposal['execution_key'])
        from research_development_material_reopen import verify_material_context
        material = verify_material_context(ROOT,policy,request['context'])
        source_task = S.load(S.checked(ROOT,material['descriptor']['source_inputs']['task']))
        # The real publisher uses this pinned source task for parentless proposals.
        # No compatibility copies, registry snapshots or publication files here.
        if request['context']['parent_trial'] is None:
            task = source_task
        else:
            previous = S.load(S.checked(ROOT,request['predecessor_program']))
            matches = [t for t in previous['trials'] if t['trial_id']==request['context']['parent_trial']]
            if len(matches)!=1:
                raise ValueError('actual_parent_trial_missing_or_ambiguous')
            trial = matches[0]
            task = S.load(S.checked(ROOT,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}))
        output['template_selection'] = 'EXACT_EXISTING_PUBLISHER_PARENT_TRIAL_RULE'
        source_artifact = task['params']['research_input_artifact']
        manifest_path = ROOT/'11_packages/research_artifacts'/source_artifact['manifest_url'].rsplit('/',1)[1]
        if manifest_path.stat().st_size > 1048576 or sha(manifest_path)!=source_artifact['manifest_sha256']:
            raise ValueError('actual_manifest_identity_mismatch')
        manifest = S.load(manifest_path)
        if digest(manifest['research_identity']) != digest(source_artifact['research_identity']):
            raise ValueError('actual_material_research_identity_mismatch')
        checked = M._validate_dsl(proposal['execution_contract'], D, task['params'], manifest, policy['risk_limits'])
        output.update(template_dsl_semantics_validation='PASS', full_publication_validation='NOT_EXECUTED',
            validated_contract_digest=digest(checked),
            policy_economic_cap=policy['budget']['max_economic_executions'],
            programs_published=sum(r.get('decision',{}).get('status')=='PROGRAM_PUBLISHED' for r in rounds),
            proposals_consumed=len(rounds), cost_inputs={k:task['params'].get(k) for k in
                ('cost_model','stake_amount','leverage','timerange')},
            adapter_correction='Prior KeyError task was misuse of a source-only wrapper; actual publisher selects the pinned material task. Missing load-time identity was a probe entrypoint error; checked production loader now used')
    except Exception as exc:
        output.update(preflight_failure={'type':type(exc).__name__, 'reason':str(exc)[:600]})
    for path, pin in required.items():
        if sha(path) != pin:
            raise ValueError('original_changed_during_probe')
    output['originals_unchanged'] = True
    target = BASE/'layout-actual-candidate-r2'/'readiness-preflight-candidate-r6.json'
    raw = json.dumps(output,ensure_ascii=False,indent=2)+'\n'
    if target.exists() and target.read_text()!=raw:
        raise ValueError('immutable_probe_exists')
    target.write_text(raw)
    print(json.dumps(output,ensure_ascii=False))

if __name__ == '__main__':
    main()
