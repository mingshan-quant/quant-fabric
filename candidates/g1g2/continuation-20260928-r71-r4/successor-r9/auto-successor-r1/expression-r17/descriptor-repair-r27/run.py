"""One independent Actor commit from its preserved actual runtime observations."""
import argparse
import copy
import importlib.util
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent;BASE=HERE.parent
sys.path[:0]=[str(BASE/'rollout-r18'),str(BASE)]
spec=importlib.util.spec_from_file_location('_descriptor_repair_parent_r30',BASE/'descriptor-repair-r26/finish.py')
P=importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R=P.R;C=P.C
RESOURCE=HERE/'resource.json';RUN='expression-r27-factory-descriptor-qual'
CONTROL=ROOT/'09_configs/research_settlement_receiver_state/scoped-factory-descriptor-r27'/RUN
INTENT=CONTROL/'native-attempts/acceptor/launch-intent.json'
LIMITS={'historical_calls':30,'additional_calls':1,'global_total':31,'parallel':1,
    'max_turns':10,'run_budget_seconds':120,'timeout_seconds':150,'paid_retries':0}

def prepare():
    entry,guard=R.retained();parent=json.loads(R.raw(P.RESOURCE));inventory=guard.inventory(ROOT)
    R.require(len(inventory)==30,'all30_consumed')
    R.checked(parent['original_config'])
    R.require(parent['runtime']==R.ref(BASE/'descriptor-repair-r26/finish.py'),'parent_source_unchanged')
    rows=list(json.loads(R.checked(parent['history'])))
    captures=list((P.HERE/'native/capture').glob('*/*/receipt.json'))
    R.require(len(captures)==1,'one_actual_actor_commit28_capture')
    rows.append({'intent':R.ref(P.INTENT),'receipt':R.ref(captures[0])})
    R.require(len(rows)==29 and len({r['intent']['path']for r in rows})==29
        and len({r['receipt']['path']for r in rows})==29,'all29_unique_captures_plus_prelaunch24')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    R.freeze(HERE/'history26.json',rows)
    native=copy.deepcopy(json.loads(R.raw(P.HERE/'native-invocation.json')))
    for flag,value in(('--run-budget','120'),('--timeout','150')):
        native['args'][native['args'].index(flag)+1]=value
    native['purpose']='SCOPED_INDEPENDENT_DESCRIPTOR_REPAIR_QUALIFICATION_NOT_ECONOMIC_RETRY'
    R.freeze(HERE/'native-invocation.json',native)
    actor_raw=ROOT/'15_hub_acceptance/r24-runtime-review/acceptance-runtime/raw-verification-2026-09-30T150346Z.json'
    now=datetime.now(timezone.utc)
    from datetime import timedelta
    upper=json.loads(R.checked(parent['original_config']))
    expiry=min(now+timedelta(minutes=60),datetime.fromisoformat(upper['expires_at'].replace('Z','+00:00')))
    R.require(now<expiry,'genuine_upper_resource_unexpired')
    R.freeze(RESOURCE,{'schema_version':'bounded_actor_runtime_commit_v1','parent':R.ref(P.RESOURCE),
        'history':R.ref(HERE/'history26.json'),'pre_submission_failure':parent['pre_submission_failure'],
        'original_config':parent['original_config'],'source':parent['source'],
        'qualified_live_manifest':parent['qualified_live_manifest'],
        'runtime_manifest':parent['runtime_manifest'],'actor_raw':R.ref(actor_raw),
        'runtime':R.ref(Path(__file__).resolve()),'created_at':now.isoformat(),
        'expires_at':expiry.isoformat(),'limits':LIMITS,'old_failed_calls_consumed':True,
        'expired_parent_window_preserved':parent['expires_at'],
        'quantity_basis':'CONTINUING_OWNER_DELEGATION_MAIN_BOUNDED_ACTOR_COMMIT',
        'automatic_paid_retry':False,'economic_quota':False,'refund':False,'provider_changed':False})
    print(json.dumps({'resource':R.ref(RESOURCE),'new_call':1,'old_reservations_kept':30}))

def validate():
    entry,guard=R.retained();v=json.loads(R.raw(RESOURCE))
    R.require(v['limits']==LIMITS and v['runtime']==R.ref(Path(__file__).resolve()),'this_bounded_commit')
    R.require(datetime.now(timezone.utc)<datetime.fromisoformat(v['expires_at']),'existing_window')
    parent=json.loads(R.checked(v['parent']))
    R.require(v['expired_parent_window_preserved']==parent['expires_at'],'old_window_preserved')
    upper=json.loads(R.checked(v['original_config']))
    from datetime import timedelta
    R.require(datetime.fromisoformat(v['expires_at'])<=datetime.fromisoformat(upper['expires_at'].replace('Z','+00:00'))
        and datetime.fromisoformat(v['expires_at'])-datetime.fromisoformat(v['created_at'])<=timedelta(minutes=60),
        'fresh_bounded_main_revision_under_real_upper_authority')
    for key in('source','original_config','qualified_live_manifest','runtime_manifest','actor_raw'):R.checked(v[key])
    rows=json.loads(R.checked(v['history']));R.require(len(rows)==29
        and len({r['intent']['path']for r in rows})==29 and len({r['receipt']['path']for r in rows})==29,'actual29_captures')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    failure=json.loads(R.checked(v['pre_submission_failure']))
    for key in('intent','config','received','outcome','invocation'):R.checked(failure[key])
    known={r['intent']['path']for r in rows}|{failure['intent']['path']};inventory=guard.inventory(ROOT)
    allowed=str(INTENT.relative_to(ROOT))
    R.require(known<=set(inventory) and set(inventory)-known<={allowed} and len(inventory)<=31,'finite_inventory')
    if allowed in inventory:R.require(inventory[allowed]['resource_revision']==R.ref(RESOURCE),'exact_new_reservation')
    return entry,guard,v,inventory

def run():
    entry,guard,v,inventory=validate();R.require(len(inventory)==30 and not INTENT.exists(),'one_new_review_only')
    runner,_=R.retained_after_migration(entry,v['qualified_live_manifest'])
    config=json.loads(R.checked(v['original_config']));config['expires_at']=v['expires_at']
    config['authorization']['native_max_calls']=31;config['operating_resource_revision']=R.ref(RESOURCE)
    original=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(CONTROL.parent.parent/'.native-call-reservations.lock'):
            _,g,current,inv=validate()
            R.require(len(inv)==30 and folder==CONTROL and path==INTENT
                and value['unit']=='qf-native-'+RUN and value['authorization_ref']=='resource-sha256:'+R.ref(RESOURCE)['sha256'],
                'exact_actor_commit')
            if path.exists():return False
            g.quiet(ROOT,{'run_id':RUN,'control':str(CONTROL.relative_to(ROOT))})
            args=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in(('--max-turns','10'),('--run-budget','120'),('--timeout','150')):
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
                max_turns=10,control_dir=CONTROL)
            value={'status':'NATIVE_CAPTURE_NOT_ACCEPTANCE','receipt':R.ref(receipt),'native_final':text}
        except Exception as exc:value={'status':getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),'error':str(exc),'automatic_retry':False}
        R.freeze(HERE/'outcome.json',value);print(json.dumps(value,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');a=p.parse_args();prepare()if a.prepare else run()
