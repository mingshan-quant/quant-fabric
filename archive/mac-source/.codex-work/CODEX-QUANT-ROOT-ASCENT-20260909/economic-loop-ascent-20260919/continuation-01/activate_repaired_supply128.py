"""Prepared only: evidence-gated same-allocation repair, never automatic on import."""

REMOTE_CODE = r'''
import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'));sys.path.insert(0,str(B))
from repair_allocation128 import (POLICY_SHA256,ROOT_SHA256,TASK_ID,WORKER,require,
    preflight_index,successor,verified_repair_proof)
from research_development_supply import canonical_request,rounds_at
from research_development_supply_contract import digest,validate_policy
from worker_dispatch_gate import evaluate_worker_dispatch
s=importlib.util.spec_from_file_location('prior_cas',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
reg=R/'09_configs/research_programs_v1.json';outdir=B/'same-allocation-repair1-v128'
require(io.sha((R/'00_root_seed/current_root_package.json').read_bytes())==ROOT_SHA256,'root_identity')
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
 before=reg.read_bytes();registry=json.loads(before);ref=registry['development_supply']
 oldpath=R/'11_packages/research_supply/economic-loop-supply-c01-20260919/policy.json'
 oldraw=oldpath.read_bytes();old=json.loads(oldraw)
 require(ref=={'enabled':True,'path':str(oldpath.relative_to(R)),'sha256':io.sha(oldraw)},'registry_supply_cas_precondition')
 require(io.sha(oldraw)==POLICY_SHA256,'predecessor_policy_bytes')
 rounds=rounds_at(R,old)
 for row in rounds:
  p=row['directory']/'request.json';row['request_reference']={'path':str(p),'sha256':io.sha(p.read_bytes())}
 gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,task_risk_class='PACKAGE_ATTESTATION',task_type='worker_package_attestation')
 require(gate['dispatch_eligible'] is True,'worker_not_dispatch_eligible')
 manifest_raw=(R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes()
 node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
 require(str(node.get('worker_version','')).lstrip('Vv')==WORKER['version']
  and node.get('runtime_source_hash')==WORKER['source_hash']
  and all(node.get(k)==WORKER[k] for k in ('package_hash','manifest_identity_hash')),'current_worker_identity')
 history=canonical_request(R,TASK_ID,old['canonical_floor'])
 index=preflight_index(history);raw=(R/'03_evidence/inbox'/index['stored_as']).read_bytes()
 repair_proof=verified_repair_proof(old,history,raw,manifest_raw)
 new=successor(old,rounds,WORKER,repair_proof)
 validate_policy(new,datetime.datetime.now(datetime.timezone.utc))
 # All identity, live proof, budget and expiry checks precede the first write.
 newraw=io.encoded(new);path=R/'11_packages/research_supply'/new['policy_id']/'policy.json'
 io.frozen(path,newraw);io.frozen(outdir/'registry.preimage.json',before)
 registry['development_supply']={'enabled':True,'path':str(path.relative_to(R)),'sha256':io.sha(newraw)}
 after=io.encoded(registry);io.frozen(outdir/'registry.successor.json',after);io.replace_checked(reg,before,after)
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'SAME_ALLOCATION_REPAIR_ACTIVE',
  'old_policy':ref,'new_policy':registry['development_supply'],'new_policy_identity':digest(new),
  'registry_before':io.sha(before),'registry_after':io.sha(after),'preflight':repair_proof,
  'budget_old':old['budget'],'budget_remaining':new['budget'],'reservation_refunded':False,
  'expiry_unchanged':new['expires_at'],'old_request_and_decision_preserved':True,
  'dispatch_owner':'existing observer_candidate_bridge','direct_task_write':False,'economic_acceptance':False}
 io.frozen(outdir/'receipt.json',io.encoded(receipt))
print(json.dumps(receipt))
'''


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true', help='Main-owned explicit execution only')
    args = parser.parse_args()
    if not args.execute:
        parser.error('prepared successor only; no staging or remote execution without --execute')
    from context import B, REMOTE, run, save, stage_files
    paths = [B/'repair_allocation128.py', B/'test_repair_allocation128.py', B/'runtime-pin-review/REVIEW.json']
    if not (B/'repair-allocation128-stage.json').exists():
        save('repair-allocation128-stage.json', stage_files(paths))
    else:
        import hashlib
        staged = json.loads((B/'repair-allocation128-stage.json').read_bytes())
        bound = {r['path']: r['sha256'] for r in staged['files']}
        if any(bound.get(REMOTE+'/'+str(p.relative_to(B))) != hashlib.sha256(p.read_bytes()).hexdigest() for p in paths):
            raise ValueError('prepared_identity_changed')
    out = run('BASE=' + repr(REMOTE) + '\n' + REMOTE_CODE, 90)
    save('same-allocation-repair1-v128.json', out)
    print(json.dumps(out))


if __name__ == '__main__':
    main()
