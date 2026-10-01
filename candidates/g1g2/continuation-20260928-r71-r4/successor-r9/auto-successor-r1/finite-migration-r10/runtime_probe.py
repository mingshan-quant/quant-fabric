"""Read-only behavior probe under the same verified production owner loader."""
import json
from pathlib import Path
import research_development_supply as S
import research_development_material_reopen as M
from research_material_projection import request_transport_proof

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent


def main():
    registry=S.load(ROOT/S.REGISTRY);pointer=registry['development_supply']
    policy=S.load(S.checked(ROOT,{k:pointer[k] for k in ('path','sha256')}))
    if policy['policy_id']!='economic-loop-c01-finite-governed-successor-09':
        raise ValueError('probe_active_policy_changed')
    path=ROOT/Path(pointer['path']).parent/'requests/001/request.json'
    original=S.load(path);old=S.load(path.with_name('decision.json'))
    S.validate_request(original['task'],ROOT,for_admission=False,allow_resolved=True)
    row=dict(directory=path.parent,sequence=1,request=original,decision=old)
    planning=S.planning_rounds(ROOT,policy,[row])
    if planning[0]['decision']['status']!='HONEST_ABSTAIN':raise ValueError('probe_no_effective_terminal')
    descriptor_ref=pointer['material_reopen']
    proof=M.resolve(ROOT,policy,descriptor_ref)
    S.verify_material_predecessor(ROOT,policy,proof)
    proposed=S.load(HERE/'material-context-r1/candidate-request.json')
    context=proposed['context'];M.reconstruct(ROOT,policy,{'sequence':2,'context':context})
    template=S.load(S.checked(ROOT,policy['template']))
    task=S._proposal_interface(policy,ROOT).build_request(ROOT,policy,2,context,template['model_observations'])
    if task != proposed['task']:
        raise ValueError('probe_prepared_task_not_live_consumer_parity')
    transport=request_transport_proof(task)
    if task['task_id']!=policy['policy_id']+'-idea-02':raise ValueError('probe_task_identity')
    print(json.dumps({'status':'REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED',
        'task_reserved':False,'model_called':False,'economic_execution':False,
        'original_worker_terminal':old['status'],'effective_terminal':planning[0]['decision']['status'],
        'policy_sha256':S.digest(policy),'source_context_rebuilt':True,
        'transport':transport,'task_id':task['task_id']}))


if __name__=='__main__':main()
