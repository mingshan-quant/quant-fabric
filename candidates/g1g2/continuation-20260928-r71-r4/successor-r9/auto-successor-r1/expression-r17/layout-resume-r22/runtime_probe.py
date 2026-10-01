"""Actual qualified closure and original proposal; no proxy or dispatch writes."""
import copy
import hashlib
import importlib
import json
from pathlib import Path

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent

def require(ok,reason):
    if not ok:raise ValueError('r21_runtime:'+reason)

def main():
    import research_development_supply as S
    import research_supply_migration as M
    import research_proposal_layout_resume as L
    import deterministic_hypothesis_dsl as D
    import research_development_materializer as Z
    from research_development_supply_contract import normalize_proposal
    from fresh_behavior_identity import behavior_dsl
    manifest=S.load(HERE/'review/manifest.json');scope=manifest['consumer_migration_scope']
    registry=S.load(ROOT/S.REGISTRY);pointer=registry['development_supply']
    policy=S.load(S.checked(ROOT,scope['policy']))
    require(M.resolve(ROOT,policy)==scope,'qualified_current_scope')
    require(pointer.get('proposal_layout_resume')in(None,scope['proposal_layout_resume']),'explicit_hold_or_enable')
    for name,pin in scope['replacement_source_pins'].items():
        value=importlib.import_module(name[:-3]);path=ROOT/'10_scripts'/name
        require(Path(value.__file__)==path and getattr(value,'_QF_VERIFIED_SOURCE_SHA',None)==pin
            and hashlib.sha256(path.read_bytes()).hexdigest()==pin,'loaded_identity:'+name)
    for path,pin in manifest['history_unchanged'].items():
        require(hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==pin,'original_history:'+path)
    plan=M.reference(ROOT,scope['proposal_layout_resume'])
    request,decision,received,derived,trace,original=L.authenticated(ROOT,policy,plan)
    context=M.expression_context(scope)
    require(M.retained_expression_scope(ROOT,policy,scope['historical_expression_migration'])['policy']==scope['policy'],
        'historical_paid_request_qualification')
    model=copy.deepcopy(received['model']);model['freqtrade_followup']['execution_contract']=derived
    rounds=S.rounds_at(ROOT,policy)
    require(L.project_rounds(ROOT,policy,rounds)==rounds,'held_correction_no_proxy')
    keys={r['decision']['execution_key']for r in rounds if r.get('decision',{}).get('execution_key')}
    keys.update(S.observed_execution_keys(ROOT,registry))
    proposal=normalize_proposal(model,prior_keys=keys,validate_dsl=D.validate_execution_contract,
        feature_scope=request['context']['material_projection']['feature_scope'])
    observed=S.observed_execution_keys(ROOT,registry,identity=behavior_dsl)
    require(S.digest(behavior_dsl(proposal['execution_contract']))not in observed,'actual_observed_behavior_dedup')
    from research_development_material_reopen import verify_material_context
    material=verify_material_context(ROOT,policy,request['context'])
    if request['context']['parent_trial']is None:
        task=S.load(S.checked(ROOT,material['descriptor']['source_inputs']['task']))
    else:
        previous=S.load(S.checked(ROOT,request['predecessor_program']))
        trials=[t for t in previous['trials']if t['trial_id']==request['context']['parent_trial']]
        require(len(trials)==1,'exact_publisher_parent')
        task=S.load(S.checked(ROOT,{'path':trials[0]['task_payload_path'],'sha256':trials[0]['task_payload_sha256']}))
    artifact=task['params']['research_input_artifact']
    asset=ROOT/'11_packages/research_artifacts'/artifact['manifest_url'].rsplit('/',1)[1]
    require(hashlib.sha256(asset.read_bytes()).hexdigest()==artifact['manifest_sha256'],'actual_artifact')
    checked=Z._validate_dsl(proposal['execution_contract'],D,task['params'],S.load(asset),policy['risk_limits'])
    require(not (original/'corrections/layout-v1'/scope['proposal_layout_resume']['sha256']).exists(),'held_proxy_absent')
    print(json.dumps({'status':'R21_ACTUAL_HELD_CONSUMER_PREFLIGHT_PASS',
        'source_count':len(scope['replacement_source_pins']),'history_unchanged':True,
        'authenticated_original_source':received['reference'],'derivation':trace,
        'execution_key':proposal['execution_key'],'observed_behavior_keys':len(observed),
        'validated_contract_digest':S.digest(checked),'historical_context_compatible':True,
        'layout_resume_enabled':False,'new_model_calls':0,'economic_executions':0,'dispatch':False,
        'full_publication':'NOT_EXECUTED','cost_inputs':{k:task['params'].get(k)for k in
            ('cost_model','stake_amount','leverage','timerange')}}))

if __name__=='__main__':main()
