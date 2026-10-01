"""Reconstruct policy10 proposal2 through REAL planning/material/context, no reservation."""
import argparse
import copy
import hashlib
import importlib
import json
from pathlib import Path

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent

def require(ok,reason):
    if not ok:raise ValueError('r18_runtime_probe:'+reason)

def material_pointer(pointer,descriptor_ref):
    enabled=pointer.get('material_reopen_admission_enabled')
    require((enabled is False and 'material_reopen' not in pointer)
        or (enabled is True and pointer.get('material_reopen')==descriptor_ref),'explicit_material_hold_or_enable')
    return enabled

def task_binding(S,policy,context,task):
    require(task['params']['challenge_nonce']==S.digest(
        {'policy':S.digest(policy),'sequence':2,'context':context})[:32],'exact_context_input_nonce')

def main():
    p=argparse.ArgumentParser();p.add_argument('--material-revision',required=True,type=Path)
    p.add_argument('--material-revision-sha256',required=True);a=p.parse_args()
    import research_development_supply as S
    import research_development_material_reopen as M
    import research_supply_migration as migration
    from research_program_controller import program_runtime
    from research_material_projection import request_transport_proof
    scope=S.load(HERE/'review/consumer_migration_scope.json')
    manifest=S.load(HERE/'review/manifest.json')
    registry=S.load(ROOT/S.REGISTRY);pointer=registry['development_supply']
    policy=S.load(S.checked(ROOT,{k:pointer[k] for k in ('path','sha256')}))
    require(policy['policy_id']=='economic-loop-c01-finite-governed-successor-10'
            and {k:pointer[k] for k in ('path','sha256')}==scope['policy'],'same_original_policy10')
    require(migration.resolve(ROOT,policy)==scope,'THIS_accepted_live_scope')
    for name,pin in scope['replacement_source_pins'].items():
        mod=importlib.import_module(name[:-3]);path=ROOT/'10_scripts'/name
        require(Path(mod.__file__)==path and getattr(mod,'_QF_VERIFIED_SOURCE_SHA',None)==pin
                and hashlib.sha256(path.read_bytes()).hexdigest()==pin,'all_loaded_source_pins:'+name)
    for rel,pin in manifest['history_unchanged'].items():
        require(hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==pin,'frozen_history:'+rel)
    path=ROOT/Path(pointer['path']).parent/'requests/001/request.json'
    original=S.load(path);old=S.load(path.with_name('decision.json'))
    require(old['status']=='HONEST_ABSTAIN' and len(old['reopen_if'])==8,'direct_original_abstain')
    require(not (path.parent.parent/'002').exists(),'proposal2_unreserved')
    S.validate_request(original['task'],ROOT,for_admission=False,allow_resolved=True)
    rounds=S.rounds_at(ROOT,policy);require(len(rounds)==1,'one_original_round')
    planning=S.planning_rounds(ROOT,policy,rounds)
    require(planning[0]['decision']['status']=='HONEST_ABSTAIN'
            and planning[0]['decision']['reopen_if']==old['reopen_if'],'all_eight_original_reasons')
    descriptor_ref=dict(path=str(a.material_revision.relative_to(ROOT)),sha256=a.material_revision_sha256)
    enabled=material_pointer(pointer,descriptor_ref)
    proof=M.resolve(ROOT,policy,descriptor_ref);S.verify_material_predecessor(ROOT,policy,proof)
    descriptor=proof['descriptor'];initial=S.load(S.checked(ROOT,pointer['initial_material']))
    require(descriptor['source_inputs']==initial['source_inputs']
        and descriptor['addressed_limitation_sha256']==S.sha(old['reopen_if'][0].encode()),'actual_first_limitation_same_sources')
    require(descriptor['schema_version']=='research_supply_material_reopen_v5_expression_capability'
            and descriptor['target_sequence']==2,'v5_proposal2_only')
    active=[r for r in registry['programs'] if r.get('enabled')]
    require(len(active)==1,'one_original_program')
    program=S.load(S.checked(ROOT,active[0]));selection,evidence=program_runtime(program,ROOT)
    context=S.compact_context(program,selection,evidence,planning,ROOT)
    if 'delegated_allocation' in policy:
        from research_development_governance import bind_context
        context=bind_context(ROOT,policy,context)
    context['material_reopen']=proof['context'];context['material_projection']=proof['projection']
    for key in ('observed_execution_context','expression_capability','expression_previous_abstention','feedback_correction'):
        if proof.get(key) is not None:context[key]=copy.deepcopy(proof[key])
    if 'governed_material' in context:
        for key in ('projection_reference','authority_reference','material_fingerprint'):
            context['governed_material'][key]=copy.deepcopy(proof['context'][key])
    reconstructed=M.reconstruct(ROOT,policy,{'sequence':2,'context':context})
    require(reconstructed==proof,'material_context_reconstruction')
    template=S.load(S.checked(ROOT,policy['template']))
    interface=S._proposal_interface(policy,ROOT)
    task=interface.build_request(ROOT,policy,2,context,template['model_observations'])
    rebuilt=interface.build_request(ROOT,policy,2,copy.deepcopy(context),copy.deepcopy(template['model_observations']))
    require(task==rebuilt and task['task_id']==policy['policy_id']+'-idea-02','real_task2_reconstruction')
    task_binding(S,policy,context,task)
    transport=request_transport_proof(task)
    print(json.dumps(dict(status='REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED',
        task_reserved=False,model_called=False,economic_execution=False,policy_sha256=S.digest(policy),
        material_reopen_admission_enabled=enabled,material_reopen_pointer_present='material_reopen' in pointer,
        task_id=task['task_id'],task_sha256=S.digest(task),context_sha256=S.digest(context),
        original_worker_terminal=old['status'],effective_terminal=planning[0]['decision']['status'],
        original_reason_count=8,all_source_inputs=descriptor['source_inputs'],source_context_rebuilt=True,
        real_compact_context=True,transport=transport)))

if __name__=='__main__':main()
