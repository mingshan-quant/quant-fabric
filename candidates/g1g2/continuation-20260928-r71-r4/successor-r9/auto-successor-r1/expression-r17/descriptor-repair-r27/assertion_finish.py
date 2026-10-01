"""One independent Actor commit from its preserved actual runtime observations."""
import argparse
import copy
import importlib.util
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent/'assertion-finish';BASE=HERE.parent.parent
sys.path[:0]=[str(BASE/'rollout-r18'),str(BASE)]
spec=importlib.util.spec_from_file_location('_factory_commit_parent_r27',BASE/'descriptor-repair-r27/assertion_fix.py')
P=importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R=P.R;C=P.C
RESOURCE=HERE/'resource.json';RUN='expression-r27-assertion-completion-qual'
CONTROL=ROOT/'09_configs/research_settlement_receiver_state/scoped-assertion-completion-r27'/RUN
INTENT=CONTROL/'native-attempts/acceptor/launch-intent.json'
LIMITS={'historical_calls':34,'additional_calls':1,'global_total':35,'parallel':1,
    'max_turns':8,'run_budget_seconds':240,'timeout_seconds':270,'paid_retries':0}

def prepare():
    entry,guard,parent,inventory=P.validate()
    R.require(len(inventory)==34,'all31_consumed')
    rows=list(json.loads(R.checked(parent['history'])))
    captures=list((P.HERE/'native/capture').glob('*/*/receipt.json'))
    R.require(len(captures)==1,'one_actual_actor_commit28_capture')
    rows.append({'intent':R.ref(P.INTENT),'receipt':R.ref(captures[0])})
    R.require(len(rows)==33 and len({r['intent']['path']for r in rows})==33
        and len({r['receipt']['path']for r in rows})==33,'all30_unique_captures_plus_prelaunch24')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    R.freeze(HERE/'history26.json',rows)
    native=copy.deepcopy(json.loads(R.raw(P.HERE/'native-invocation.json')))
    for flag,value in(('--run-budget','240'),('--timeout','270')):
        native['args'][native['args'].index(flag)+1]=value
    native['purpose']='ACTOR_OWN_ALREADY_COMPLETE_P0_P1_P2_COMMIT_ONLY'
    R.freeze(HERE/'native-invocation.json',native)
    actor_raw=ROOT/'15_hub_acceptance/r24-runtime-review/acceptance-runtime/raw-verification-2026-09-30T150346Z.json'
    R.freeze(RESOURCE,{'schema_version':'bounded_actor_runtime_commit_v1','parent':R.ref(P.RESOURCE),
        'history':R.ref(HERE/'history26.json'),'pre_submission_failure':parent['pre_submission_failure'],
        'original_config':parent['original_config'],'source':parent['source'],
        'qualified_live_manifest':parent['qualified_live_manifest'],
        'runtime_manifest':parent['runtime_manifest'],'actor_raw':R.ref(actor_raw),
        'runtime':R.ref(Path(__file__).resolve()),'created_at':datetime.now(timezone.utc).isoformat(),
        'expires_at':parent['expires_at'],'limits':LIMITS,'old_failed_calls_consumed':True,
        'quantity_basis':'CONTINUING_OWNER_DELEGATION_MAIN_BOUNDED_ACTOR_COMMIT',
        'automatic_paid_retry':False,'economic_quota':False,'refund':False,'provider_changed':False})
    print(json.dumps({'resource':R.ref(RESOURCE),'new_call':1,'old_reservations_kept':34}))

def validate():
    entry,guard=R.retained();v=json.loads(R.raw(RESOURCE))
    R.require(v['limits']==LIMITS and v['runtime']==R.ref(Path(__file__).resolve()),'this_bounded_commit')
    R.require(datetime.now(timezone.utc)<datetime.fromisoformat(v['expires_at']),'existing_window')
    parent=json.loads(R.checked(v['parent']))
    R.require(v['expires_at']==parent['expires_at'],'no_window_extension')
    for key in('source','original_config','qualified_live_manifest','runtime_manifest','actor_raw'):R.checked(v[key])
    rows=json.loads(R.checked(v['history']));R.require(len(rows)==33
        and len({r['intent']['path']for r in rows})==33 and len({r['receipt']['path']for r in rows})==33,'actual30_captures')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    failure=json.loads(R.checked(v['pre_submission_failure']))
    for key in('intent','config','received','outcome','invocation'):R.checked(failure[key])
    known={r['intent']['path']for r in rows}|{failure['intent']['path']};inventory=guard.inventory(ROOT)
    allowed=str(INTENT.relative_to(ROOT))
    R.require(known<=set(inventory) and set(inventory)-known<={allowed} and len(inventory)<=35,'finite_inventory')
    if allowed in inventory:R.require(inventory[allowed]['resource_revision']==R.ref(RESOURCE),'exact_new_reservation')
    return entry,guard,v,inventory

def run():
    entry,guard,v,inventory=validate();R.require(len(inventory)==34 and not INTENT.exists(),'one_new_commit_only')
    runner,_=R.retained_after_migration(entry,v['qualified_live_manifest'])
    config=json.loads(R.checked(v['original_config']));config['expires_at']=v['expires_at']
    config['authorization']['native_max_calls']=35;config['operating_resource_revision']=R.ref(RESOURCE)
    original=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(CONTROL.parent.parent/'.native-call-reservations.lock'):
            _,g,current,inv=validate()
            R.require(len(inv)==34 and folder==CONTROL and path==INTENT
                and value['unit']=='qf-native-'+RUN and value['authorization_ref']=='resource-sha256:'+R.ref(RESOURCE)['sha256'],
                'exact_actor_commit')
            if path.exists():return False
            g.quiet(ROOT,{'run_id':RUN,'control':str(CONTROL.relative_to(ROOT))})
            args=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in(('--max-turns','8'),('--run-budget','240'),('--timeout','270')):
                R.require(args.count(flag)==1 and args[args.index(flag)+1]==wanted,'actual_bounds')
            R.require('--property=ProtectSystem=strict'in args and '--property=ProtectHome=yes'in args,'original_permissions')
            runner['R'].freeze(path,{**value,'resource_revision':R.ref(RESOURCE)});return True
    def window(folder):original(folder);validate()
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(CONTROL.parent.parent/'.lock'):
        runner['protected'](ROOT,CONTROL);runner['R'].freeze(CONTROL/'config.json',R.enc(config))
        runner['R'].freeze(CONTROL/'received.json',{'resource':R.ref(RESOURCE),'config_sha256':R.sha(R.enc(config)),
            'purpose':'Actor own preserved observations commit, not fresh test or model proposal'})
        try:
            receipt,text=runner['native'](ROOT,HERE/'native',R.ref(HERE/'native-invocation.json'),
                R.raw(HERE/'request.txt').decode(),'resource-sha256:'+R.ref(RESOURCE)['sha256'],RUN,
                max_turns=8,control_dir=CONTROL)
            value={'status':'NATIVE_CAPTURE_NOT_ACCEPTANCE','receipt':R.ref(receipt),'native_final':text}
        except Exception as exc:value={'status':getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),'error':str(exc),'automatic_retry':False}
        R.freeze(HERE/'outcome.json',value);print(json.dumps(value,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');a=p.parse_args();prepare()if a.prepare else run()





