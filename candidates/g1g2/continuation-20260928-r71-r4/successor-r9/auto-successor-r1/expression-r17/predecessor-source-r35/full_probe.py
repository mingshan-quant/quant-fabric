"""Original paid proposal, exact template, full offline materialization; no dispatch."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent;BASE=HERE.parent
sys.path.insert(0,str(ROOT/'10_scripts'))

def main():
    if sys.platform != 'linux' or not HERE.is_relative_to(ROOT):
        raise ValueError('actual_root_only_no_Mac_execution')
    scope=json.loads((BASE/'descriptor-repair-r27/review/consumer_migration_scope.json').read_bytes())
    boot=importlib.util.spec_from_file_location('_r29_probe_bootstrap',ROOT/'10_scripts/research_consumer_bootstrap.py')
    B=importlib.util.module_from_spec(boot);boot.loader.exec_module(B)
    if 'research_development_supply' not in sys.modules:
        B.install(ROOT,scope['replacement_source_pins'])
    import research_development_supply as S
    import research_proposal_layout_resume as L
    import deterministic_hypothesis_dsl as D
    import research_development_materializer as Z
    from research_development_supply_contract import normalize_proposal
    policy=S.load(S.checked(ROOT,scope['policy']))
    plan=S.load(S.checked(ROOT,scope['proposal_layout_resume']))
    request,old,received,derived,trace,original=L.authenticated(ROOT,policy,plan)
    proxy=original/'corrections/layout-v1'/scope['proposal_layout_resume']['sha256']
    template={k:{**v,'path':str(S.checked(ROOT,v))}for k,v in S.load(proxy/'materializer-template.json').items()}
    model=copy.deepcopy(received['model']);model['freqtrade_followup']['execution_contract']=derived
    proposal=normalize_proposal(model,prior_keys=set(),validate_dsl=D.validate_execution_contract,
        feature_scope=request['context']['material_projection']['feature_scope'])
    before=[(p,hashlib.sha256(p.read_bytes()).hexdigest())for p in
        (original/'request.json',original/'decision.json',proxy/'request.json')]
    source=BASE/'parent-origin-r29-v2/research_development_publication.py'
    spec=importlib.util.spec_from_file_location('_offline_r29_publisher',source)
    P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
    parent=P.parent_context(ROOT,request,proposal,template)
    parent['evidence_refs'].append({'path':str(Path(received['reference']['path']).relative_to(ROOT)),
        'sha256':received['reference']['sha256']})
    allocation=proxy/'allocation.json'
    material_policy={**policy,'created_at':request['created_at'],
        'program_id':policy['policy_id']+'-run-'+str(request['sequence']).zfill(2),
        'research_root':str(ROOT),'owner_allocation':{'path':str(allocation.relative_to(ROOT)),
            'sha256':hashlib.sha256(allocation.read_bytes()).hexdigest()}}
    output=HERE/'offline-package'
    package=Z.build_proposal_package(proposal,template,material_policy,parent,output)
    replay=Z.build_proposal_package(proposal,template,material_policy,parent,output)
    if package!=replay:raise ValueError('offline_replay_not_identical')
    if any(hashlib.sha256(p.read_bytes()).hexdigest()!=h for p,h in before):raise ValueError('old_input_changed')
    task=next(p for p in output.rglob('*.task.json'))
    params=json.loads(task.read_bytes())['params']
    if params['parent_lineage']!=parent['parent_lineage'] or params['independent_mechanism_increment'] is not False:
        raise ValueError('materialized_parent_or_independence')
    result={'status':'R29_ORIGINAL_PROPOSAL_FULL_OFFLINE_MATERIALIZATION_PASS','replay_same':True,
        'request':{'path':str((original/'request.json').relative_to(ROOT)),'sha256':before[0][1]},
        'source':{k:received['reference'][k]for k in('path','sha256','task_id','claim_id','commit_seq')},'original_rejection_retained':old['status'],
        'parent_lineage':parent['parent_lineage'],'package_manifest_sha256':package['manifest_sha256'],
        'task_sha256':hashlib.sha256(task.read_bytes()).hexdigest(),
        'independent_mechanism_increment':False,'sample_class':params['sample_class'],
        'full_package_written_only_to_inert_review_directory':True,'production_registry_write':False,
        'dispatch':False,'model_calls':0,'economic_result':None,
        'cost_inputs':{k:params.get(k)for k in('cashflow_evidence_contract','stake_amount','leverage','timerange')}}
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
