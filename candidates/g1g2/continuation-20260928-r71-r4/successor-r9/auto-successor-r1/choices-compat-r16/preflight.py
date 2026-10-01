"""No-model semantic preflight. Fixtures never register or enter economic ledgers."""
import copy
from datetime import datetime,timedelta,timezone
import hashlib
import importlib
import json
from pathlib import Path
import time
import operating_entry as E


def reference(path):
    return dict(path=str(path.relative_to(E.ROOT)),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def save(path,value):
    raw=(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
    with path.open('xb') as stream:stream.write(raw)
    return reference(path)


def main():
    runner,_=E.bound();R=runner['R'];root=E.ROOT
    config=R.decode(R.raw(root/'09_configs/research_settlement_receiver.json'))
    helper=runner['module'](root,config['intake_helper'],'accepted_r15_helper_preflight')
    adapter=runner['module'](root,config['qualification_adapter'],'accepted_r15_adapter_preflight')
    runtime=adapter._runtime(root);h,_,F,registry,pins=runtime
    adapter._accepted(h,registry,root,root/h.INTAKE_REPAIR_MANIFEST_PATH)
    out=E.HERE/('isolated-prepaid-'+str(time.time_ns()));out.mkdir()
    helper.prepare(root,out/'intake',root/config['release']['path'],config['release']['sha256'],
        root/config['evidence_index']['path'])
    intake=helper.decode(helper.raw(out/'intake/intake.json'))
    helper.current(root,F,intake)
    C=runner['C'];schema=C.contract(intake);request=C.prompt(intake)
    now=datetime.now(timezone.utc)-timedelta(seconds=1)
    choices=dict(allocate=True,exclusive_new_reservation=True,
        policy_id='economic-loop-c01-finite-ISOLATED-R16-NO-ALLOCATION',
        decision_id='ISOLATED-R16-NOT-A-GOVERNANCE-DECISION',resource_id='ISOLATED-R16-NO-RESOURCE',
        at_utc=now.isoformat(),not_before=now.isoformat(),expires_at=(now+timedelta(hours=1)).isoformat(),
        resource_source_ids=[schema['properties']['resource_source_ids']['items']['enum'][0]],
        caps={k:v['minimum'] for k,v in schema['properties']['caps']['properties'].items()})
    C.validate(intake,choices)
    values=helper.fill(F,intake,choices)
    resource=save(out/'resource.fixture.json',values['resource'])
    values['decision']['resource_evidence']=resource
    decision=save(out/'decision.fixture.json',values['decision'])
    receiving=save(out/'receiving.fixture.json',dict(schema_version='hermes_versioned_finite_receiving_v1',
        mission=F.MISSION,batch=F.BATCH,decision=decision,status='RECEIVED_NOT_ACCEPTANCE'))
    native=F.read_decision(root,dict(decision=decision,receiving=receiving,qualification=None))
    F.resource(root,native);F.material(root,native)
    importlib.import_module('research_supply_versions').verify_current(root,values['policy'])
    importlib.import_module('research_material_contract').verify_binding(root,values['policy'])
    negative=[]
    for label,change in [('wrong_pin',None),('bool_caps',True),('extra_field','extra'),('bad_window','window')]:
        ii=copy.deepcopy(intake);cc=copy.deepcopy(choices)
        if label=='wrong_pin':ii['source_pins']['research_development_finite_allocation.py']='0'*64
        elif label=='bool_caps':cc['caps']['max_proposals']=True
        elif label=='extra_field':cc['unknown']=1
        else:cc['expires_at']=cc['not_before']
        try:C.validate(ii,cc)
        except ValueError as exc:negative.append(dict(case=label,rejected=str(exc)))
        else:raise ValueError('negative_failed:'+label)
    result=dict(schema_version='prepaid_semantic_pipeline_r16_v1',at_utc=datetime.now(timezone.utc).isoformat(),
        full_prepaid_pipeline_verified=True,paid_calls=0,new_allocation_granted=False,
        synthetic_fixtures_not_authority=True,economic_ledger_writes=False,
        steps=['accepted_runtime_source_identity','accepted_helper_and_adapter_identity','prepare','current',
            'choices_contract','choices_prompt','choices_validate','fill','F.read_decision','F.resource',
            'F.material','versions.verify_current','material.verify_binding'],
        excluded_steps=['native_call','native_capture','packing_custody','independent_signing','F.register'],
        intake=reference(out/'intake/intake.json'),fixture_directory=str(out),
        choices_contract=reference(E.HERE/'choices_contract22.py'),
        finite_source_pin=pins['research_development_finite_allocation.py'],
        prompt_bytes=len(request.encode()),negative=negative)
    save(E.HERE/'pipeline-preflight-r2.json',result)
    print(json.dumps(result))


if __name__=='__main__':main()
