"""Read-only production inputs; freeze a same-budget context candidate, no dispatch."""
import copy
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
OUT=HERE/'material-context-r1'
sys.path[:0]=[str(HERE/'10_scripts'),str(ROOT/'10_scripts')]
import research_development_supply as S
import research_development_material_reopen as M
import research_material_projection as P
import research_proposal_interface as I
from research_program_controller import program_runtime


def read(ref):return M.json_reference(ROOT,ref)


def ref(path):
    return {'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def save(name,value):
    path=OUT/name;path.parent.mkdir(parents=True,exist_ok=True)
    data=S.encoded(value)
    if path.exists() and path.read_bytes()!=data:raise ValueError('frozen_material_conflict:'+name)
    if not path.exists():path.write_bytes(data)
    return ref(path)


def main():
    reg=json.loads((ROOT/S.REGISTRY).read_bytes());pointer=reg['development_supply']
    policy_ref={k:pointer[k] for k in ('path','sha256')};policy=read(policy_ref)
    if policy['policy_id']!='economic-loop-c01-finite-governed-successor-09':raise ValueError('active_policy_changed')
    path=ROOT/Path(policy_ref['path']).parent/'requests/001/request.json'
    original=json.loads(path.read_bytes());old=json.loads(path.with_name('decision.json').read_bytes())
    history=S.canonical_request(ROOT,original['task']['task_id'],policy['canonical_floor'])
    S.authenticate_archival_request(policy,original,history)
    row=dict(directory=path.parent,request=original,decision=old,sequence=1)
    planning=S.planning_rounds(ROOT,policy,[row]);effective=planning[0]['decision']
    if effective['status']!='HONEST_ABSTAIN':raise ValueError('not_authenticated_abstention')
    oldmat=read(pointer['initial_material'])
    refs=[{k:r[k] for k in ('path','sha256')} for r in reg['programs']]
    program_ref=next(r for r in refs if read(r)['program_id']==original['context']['predecessor_program'])
    program=read(program_ref);trial=next(t for t in program['trials'] if t['trial_id']==original['context']['parent_trial'])
    delta_ref=save('observed-execution-delta.json',dict(schema_version='observed_execution_context_delta_v1',
        program=program_ref,trial_id=trial['trial_id'],original_context_sha256=original['context_sha256'],
        contract={'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']}))
    disposition=save('planning-abstention-disposition.json',{k:effective[k] for k in
        ('status','reason','reopen_if','planning_disposition')})
    limits=effective['reopen_if']
    specific=[x for x in limits if 'stoploss' in x.lower() or 'minimal_roi' in x.lower()]
    if len(specific)!=1:raise ValueError('missing_or_ambiguous_observed_spec_limitation')
    descriptor=dict(schema_version=M.CONTEXT_DELTA_SCHEMA,policy_reference=policy_ref,
        policy_sha256=S.digest(policy),authority_reference=policy['mission_source'],expires_at=policy['expires_at'],
        max_new_requests=1,source_sequence=1,target_sequence=2,prior_request=ref(path),
        prior_decision=ref(path.with_name('decision.json')),prior_abstention_disposition=disposition,
        prior_evidence_sha256=effective['source_reference']['sha256'],
        addressed_limitation_sha256=M.limitation_digest(specific[0]),
        relevance_basis='NEW_MODEL_VISIBLE_RESEARCH_CONTEXT',request_contract=M.REQUEST_CONTRACT,
        projection_reference=oldmat['projection_reference'],specification_reference=oldmat['specification_reference'],
        source_inputs=oldmat['source_inputs'],material_fingerprint=oldmat['material_fingerprint'],
        previous_material_fingerprint=oldmat['material_fingerprint'],observed_execution_context_reference=delta_ref)
    descriptor_ref=save('descriptor.json',descriptor)
    proof=M.resolve(ROOT,policy,descriptor_ref)
    S.verify_material_predecessor(ROOT,policy,proof)
    selection,evidence=program_runtime(program,ROOT)
    context=S.compact_context(program,selection,evidence,planning,ROOT)
    context.update(material_reopen=proof['context'],material_projection=proof['projection'],
                   observed_execution_context=proof['observed_execution_context'])
    if proof.get('feedback_correction') is not None:context['feedback_correction']=proof['feedback_correction']
    M.reconstruct(ROOT,policy,{'sequence':2,'context':context})
    template=read(policy['template'])
    import research_material_contract as C
    inputs=proof['descriptor']['source_inputs']
    material=C._summary(proof,read(inputs['manifest']),read(inputs['task']),policy['risk_limits'])
    task=P.build_material_request(policy,2,context,template['model_observations'],
        C.grammar(proof['projection']['feature_scope'],material,P.lossless_v2_enabled(policy,context)))
    transport=P.request_transport_proof(task)
    save('candidate-request.json',dict(task=task,context=context,context_sha256=S.digest(context),
        policy_sha256=S.digest(policy),sequence=2,status='PREFLIGHT_ONLY_NOT_RESERVED_NOT_DISPATCHED'))
    result=save('receipt.json',dict(status='SOURCE_BOUND_CONTEXT_AND_COMPLETE_TRANSPORT_PREFLIGHT_ONLY',
        original_request=ref(path),original_decision=ref(path.with_name('decision.json')),
        addressed_limitation=specific[0],other_limitations_not_claimed_resolved=[x for x in limits if x!=specific[0]],
        descriptor=descriptor_ref,transport=transport,budget_unchanged=policy['budget'],
        reused_market_material_not_new_data=True,no_model_call=True,no_execution=True,no_new_allocation=True))
    print(json.dumps(result))


if __name__=='__main__':main()
