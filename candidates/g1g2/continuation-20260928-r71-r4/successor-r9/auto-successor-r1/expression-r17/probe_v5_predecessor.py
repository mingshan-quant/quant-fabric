"""Read-only exact-task predecessor authentication; no reopening or dispatch."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent;ROOT=Path('/opt/quant-fabric')
sys.path[:0]=[str(HERE/'candidate/10_scripts'),str(ROOT/'10_scripts')]
import research_development_supply as S

def main():
    base=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10'
    policy=json.loads((base/'policy.json').read_bytes())
    request=json.loads((base/'requests/001/request.json').read_bytes())
    decision_raw=(base/'requests/001/decision.json').read_bytes();decision=json.loads(decision_raw)
    history=S.canonical_request(ROOT,request['task']['task_id'],policy['canonical_floor'])
    S.authenticate_archival_request(policy,request,history)
    proof={'prior_request':request,'prior_decision':decision,
           'descriptor':{'schema_version':'research_supply_material_reopen_v5_expression_capability',
                         'prior_decision':{'sha256':hashlib.sha256(decision_raw).hexdigest()}}}
    S.verify_material_predecessor(ROOT,policy,proof)
    tests=[]
    for field in ('context','nonce','input','cost','envelope'):
        bad=copy.deepcopy(request)
        if field=='context':
            bad['context']['independent_positive_claim']=True
            bad['context_sha256']=S.digest(bad['context'])
        elif field=='nonce':bad['task']['params']['challenge_nonce']='0'*32
        elif field=='input':bad['task']['params']['input_artifact']={}
        elif field=='cost':bad['task']['params']['fabricated_cost_override']=0
        else:bad['task']['target_node']='local-02'
        try:S.authenticate_archival_request(policy,bad,history)
        except ValueError as exc:tests.append({'mutation':field,'rejected':True,'error':str(exc)})
        else:raise ValueError('mutation_not_rejected:'+field)
    record=dict(at_utc=datetime.now(timezone.utc).isoformat(),
        task_id=request['task']['task_id'],prior_status=decision['status'],task_rows=len(history['tasks']),
        evidence_index_rows=len(history['evidence_index']),archival_full_identity=True,
        current_v5_direct_genuine_abstention_verified=True,negative_probes=tests,
        explanation='v2/v4 convert an original EXECUTION_FAILURE via a signed null-execution disposition; v5 requires a direct original HONEST_ABSTAIN and must not enter that correction branch.',
        native_or_paid_calls=0,economic_delta=0,production_write=False)
    out=HERE/'evidence'/('v5-predecessor-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    out.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'path':str(out),'record':record},ensure_ascii=False))
if __name__=='__main__':main()
