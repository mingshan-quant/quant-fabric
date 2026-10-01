"""Two bounded new Actor scopes; all 35 prior engineering attempts remain consumed."""
import argparse
import copy
from datetime import datetime,timezone,timedelta
import importlib.util
import json
from pathlib import Path
import sys
ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent;BASE=HERE.parent
sys.path[:0]=[str(BASE/'rollout-r18'),str(BASE)]
import resource_runtime as R
import runtime_completion_r19 as C
RESOURCE=HERE/'resource.json';STATE=ROOT/'09_configs/research_settlement_receiver_state/scoped-parent-r29-v2'
PHASES={'qualification':(36,14),'runtime':(37,8)}
LIMITS={'historical_calls':35,'additional_calls':2,'global_total':37,'parallel':1,'paid_retries':0,'seconds':240,'timeout':270,'qualification_turns':14,'runtime_turns':8}
def run_id(p):return 'expression-parent-r29-v2-'+p+'-qual'
def intent(p):return STATE/run_id(p)/'native-attempts/acceptor/launch-intent.json'
def prepare():
    entry,guard=R.retained();parent=BASE/'descriptor-repair-r27/assertion-finish/resource.json';v=json.loads(R.raw(parent))
    rows=list(json.loads(R.checked(v['history'])))
    captures=list((BASE/'descriptor-repair-r27/assertion-finish/native/capture').glob('*/*/receipt.json'))
    R.require(len(captures)==1,'completed35_capture')
    oldintent=ROOT/'09_configs/research_settlement_receiver_state/scoped-assertion-completion-r27/expression-r27-assertion-completion-qual/native-attempts/acceptor/launch-intent.json'
    rows.append({'intent':R.ref(oldintent),'receipt':R.ref(captures[0])})
    R.require(len(rows)==34 and len({r['intent']['path']for r in rows})==34,'34_captures_one_prelaunch_failure')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    R.require(len(guard.inventory(ROOT))==35,'all35_original_debits')
    R.freeze(HERE/'history35.json',rows)
    config=json.loads(R.checked(v['original_config']));now=datetime.now(timezone.utc);upper=datetime.fromisoformat(config['expires_at'])
    R.require(now<upper,'real_upper_authority')
    native=copy.deepcopy(json.loads(R.raw(BASE/'descriptor-repair-r27/assertion-finish/native-invocation.json')))
    native['purpose']='NEW_PARENT_BINDING_INDEPENDENT_SCOPE_ONLY'
    R.freeze(HERE/'native-invocation.json',native)
    value={'schema_version':'bounded_parent_contract_delta_review_v1','parent':R.ref(parent),'history':R.ref(HERE/'history35.json'),
        'pre_submission_failure':v['pre_submission_failure'],'original_config':v['original_config'],'source':v['source'],
        'qualified_live_manifest':R.ref(BASE/'descriptor-repair-r27/review/manifest.json'),
        'runtime':R.ref(Path(__file__).resolve()),'created_at':now.isoformat(),'expires_at':min(now+timedelta(minutes=40),upper).isoformat(),
        'upper_authority_expires_at':upper.isoformat(),'limits':LIMITS,
        'basis':'EXISTING_CONTINUING_OWNER_ENGINEERING_DELEGATION_BOUNDED_MAIN_DELTA_NOT_NEW_ECONOMIC_ALLOCATION',
        'old_calls_consumed':True,'refund':False,'economic_quota':False,'automatic_paid_retry':False,'provider_changed':False}
    R.freeze(RESOURCE,value);print(json.dumps({'resource':R.ref(RESOURCE),'old_calls_kept':35,'additional_calls':2}))
def validate():
    entry,guard=R.retained();v=json.loads(R.raw(RESOURCE));now=datetime.now(timezone.utc)
    R.require(v['limits']==LIMITS and v['runtime']==R.ref(Path(__file__).resolve()),'exact_delta_resource')
    upper=datetime.fromisoformat(json.loads(R.checked(v['original_config']))['expires_at'])
    R.require(now<datetime.fromisoformat(v['expires_at'])<=upper and datetime.fromisoformat(v['expires_at'])-datetime.fromisoformat(v['created_at'])<=timedelta(minutes=40),'bounded_window')
    for key in('parent','source','qualified_live_manifest'):R.checked(v[key])
    rows=json.loads(R.checked(v['history']))
    R.require(len(rows)==34 and len({r['intent']['path']for r in rows})==34,'all34_actual_captures')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    failure=json.loads(R.checked(v['pre_submission_failure']))
    for key in('intent','config','received','outcome','invocation'):R.checked(failure[key])
    known={r['intent']['path']for r in rows}|{failure['intent']['path']};inventory=guard.inventory(ROOT)
    allowed={str(intent(p).relative_to(ROOT))for p in PHASES}
    R.require(known<=set(inventory) and set(inventory)-known<=allowed and len(inventory)<=37,'monotonic_debits')
    for p in set(inventory)-known:R.require(inventory[p]['resource_revision']==R.ref(RESOURCE),'exact_new_reservation')
    return entry,guard,v,inventory
def run(phase):
    entry,guard,v,inventory=validate();number,turns=PHASES[phase];R.require(len(inventory)==number-1 and not intent(phase).exists(),'no_retry')
    current=v['qualified_live_manifest']if phase=='qualification'else R.ref(HERE/'review/manifest.json')
    runner,_=R.retained_after_migration(entry,current)
    target=HERE/('review'if phase=='qualification'else'runtime-review')/'manifest.json';R.raw(target)
    config=json.loads(R.checked(v['original_config']));config['expires_at']=v['expires_at'];config['authorization']['native_max_calls']=37;config['operating_resource_revision']=R.ref(RESOURCE)
    control=STATE/run_id(phase);original=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(STATE.parent/'.native-call-reservations.lock'):
            _,g,res,inv=validate();R.require(len(inv)==number-1 and folder==control and path==intent(phase),'one_phase')
            R.require(value['unit']=='qf-native-'+run_id(phase)and value['authorization_ref']=='manifest-sha256:'+R.ref(target)['sha256'],'frozen_target_reservation')
            g.quiet(ROOT,{'run_id':run_id(phase),'control':str(control.relative_to(ROOT))})
            args=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in(('--max-turns',turns),('--run-budget',240),('--timeout',270)):
                R.require(args.count(flag)==1 and args[args.index(flag)+1]==str(wanted),'actual_native_bounds')
            R.require('--property=ProtectSystem=strict'in args and '--property=ProtectHome=yes'in args,'retained_permissions')
            runner['R'].freeze(path,{**value,'resource_revision':R.ref(RESOURCE)});return True
    def window(folder):original(folder);validate()
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(STATE.parent/'.lock'):
        runner['protected'](ROOT,control);runner['R'].freeze(control/'config.json',R.enc(config))
        runner['R'].freeze(control/'received.json',{'resource':R.ref(RESOURCE),'target':R.ref(target),'phase':phase})
        try:
            receipt,text=runner['native'](ROOT,HERE/'native'/phase,R.ref(HERE/'native-invocation.json'),
                R.raw(HERE/('request-'+phase+'.txt')).decode(),'manifest-sha256:'+R.ref(target)['sha256'],run_id(phase),max_turns=turns,control_dir=control)
            out={'status':'NATIVE_CAPTURE_NOT_ACCEPTANCE','receipt':R.ref(receipt),'native_final':text}
        except Exception as exc:out={'status':getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),'error':str(exc),'automatic_retry':False}
        R.freeze(HERE/('outcome-'+phase+'.json'),out);print(json.dumps(out,ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--phase',choices=list(PHASES));a=p.parse_args();prepare()if a.prepare else run(a.phase)
