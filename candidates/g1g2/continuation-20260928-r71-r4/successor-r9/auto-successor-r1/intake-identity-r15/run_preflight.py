"""Capture the live failure and a bounded candidate preparation; no allocation."""
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
import sys
import traceback

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'intake-identity-r15'
sys.path.insert(0,str(BASE/'receiver-operation-r14'))
import operating_entry as E
import prepare_operation as P


def main():
    runner,_=E.retained()
    config=json.loads(P.raw(ROOT/'09_configs/research_settlement_receiver.json'))
    old=runner['module'](ROOT,config['intake_helper'],'qualified_old_intake')
    F,_=old.installed(ROOT,ROOT/config['release']['path'],config['release']['sha256'])
    policy_ref={k:F.legacy.decode(F.read_registry(ROOT))['development_supply'][k] for k in ('path','sha256')}
    policy=F.object_ref(ROOT,policy_ref)
    event='3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'
    partial=BASE/'events'/event/'intake'
    descriptors={k:P.ref(partial/(k+'.json')) for k in ('proposal_interface','material_contract','consumer_version')}
    C=__import__('research_material_contract')
    failure=None
    try:C.verify_binding(ROOT,{**policy,**descriptors})
    except Exception as exc:failure=dict(type=type(exc).__name__,error=str(exc))
    if failure is None or failure['error']!='consumer_migration:current_policy_identity':
        raise ValueError('actual_failure_not_reproduced')
    if F.object_ref(ROOT,policy_ref)!=policy:
        raise ValueError('predecessor_policy_mutated')
    path=HERE/'prepare_native_intake22.py'
    spec=importlib.util.spec_from_file_location('candidate_intake22',path)
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    result=helper.prepare(ROOT,HERE/'prepared-live-input-r2',ROOT/config['release']['path'],
        config['release']['sha256'],ROOT/config['evidence_index']['path'])
    record=dict(schema_version='live_provisional_intake_identity_preflight_v1',
        at_utc=datetime.now(timezone.utc).isoformat(),original_failure=failure,
        original_policy=policy_ref,old_helper=config['intake_helper'],new_helper=P.ref(path),
        original_completion=P.ref(ROOT/'09_configs/research_settlement_receiver_state'/event/'completion.json'),
        live_new_identity_static_verification=True,prepared=result,original_policy_unchanged=True,
        new_allocation_granted=False,paid_calls=0,production_deployed=False,independent_acceptance=False)
    candidate=json.loads(P.raw(ROOT/result['intake']['path']))['skeletons']['policy']
    if candidate['policy_id'] is not None or candidate['enabled'] is not None or any(v is not None for v in candidate['budget'].values()):
        raise ValueError('provisional_candidate_must_not_be_authority')
    C.verify_binding(ROOT,candidate)
    P.freeze(HERE/'live-preflight-r2.json',record)
    print(json.dumps(dict(preflight=P.ref(HERE/'live-preflight-r2.json'),prepared=result,
        original_policy_unchanged=True,paid_calls=0),ensure_ascii=False))


if __name__=='__main__':main()
