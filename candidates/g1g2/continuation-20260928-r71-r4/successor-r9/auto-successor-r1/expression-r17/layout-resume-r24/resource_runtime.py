"""Two new scoped independent reviews; all 23 original calls stay consumed."""
import argparse
import copy
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
sys.path.insert(0,str(BASE/'rollout-r18'))
import resource_runtime as R
import runtime_commit_r20 as P
import runtime_completion_r19 as C
RESOURCE=HERE/'resource.json'
STATE=ROOT/'09_configs/research_settlement_receiver_state/scoped-layout-r24'
PREVIOUS=BASE/'layout-resume-r22'
PHASES={'qualification':(26,28,300,330),'runtime':(27,16,150,180)}
LIMITS={'historical_calls':25,'additional_calls':2,'global_total':27,'parallel':1,
    'paid_retries':0,'qualification_turns':28,'qualification_seconds':300,
    'runtime_turns':16,'runtime_seconds':150}

def run_id(phase):return 'expression-layout-r24-'+phase+'-qual'
def intent(phase):return STATE/run_id(phase)/'native-attempts/acceptor/launch-intent.json'

def prepare():
    entry,guard=R.retained();parent=json.loads(R.raw(PREVIOUS/'resource.json'))
    inventory=guard.inventory(ROOT)
    R.require(len(inventory)==25 and P.INTENT.exists(),'all25_debits_present')
    rows=list(json.loads(R.checked(parent['history'])))
    actual_intent=ROOT/'09_configs/research_settlement_receiver_state/scoped-layout-r22/expression-layout-r22-qualification-qual/native-attempts/acceptor/launch-intent.json'
    actual_captures=list((PREVIOUS/'native/qualification/capture').glob('*/*/receipt.json'))
    R.require(len(actual_captures)==1,'original25_capture')
    rows.append({'intent':R.ref(actual_intent),'receipt':R.ref(actual_captures[0])})
    R.require(len(rows)==24 and len({r['intent']['path']for r in rows})==24
        and len({r['receipt']['path']for r in rows})==24,'distinct24_actual_captures')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    R.freeze(HERE/'history23.json',rows)
    proof=json.loads(R.checked(parent['pre_submission_failure']))
    R.freeze(HERE/'pre-submission-failure.json',proof)
    original=json.loads(R.raw(BASE/'rollout-r18/review/resource.json'))
    for phase,(_,turns,seconds,timeout)in PHASES.items():
        native=copy.deepcopy(json.loads(R.checked(R.ref(P.HERE/'native-invocation.json'))))
        for flag,value in (('--run-budget',seconds),('--timeout',timeout)):
            args=native['args'];R.require(args.count(flag)==1,'native_original_flag')
            args[args.index(flag)+1]=str(value)
        native['purpose']='EXACT_R23_'+phase.upper()+'_INDEPENDENT_REVIEW_NO_GENERAL_REAUDIT'
        R.freeze(HERE/('native-'+phase+'.json'),native)
    now=datetime.now(timezone.utc)
    R.freeze(RESOURCE,{'schema_version':'bounded_layout_delta_review_resource_v1',
        'parent':R.ref(PREVIOUS/'resource.json'),'history':R.ref(HERE/'history23.json'),
        'pre_submission_failure':R.ref(HERE/'pre-submission-failure.json'),
        'original_config':original['original_config'],'source':parent['source'],
        'parent_manifest':parent['parent_manifest'],'runtime':R.ref(Path(__file__).resolve()),
        'created_at':now.isoformat(),
        'expires_at':min(now+timedelta(minutes=60),
            datetime.fromisoformat(json.loads(R.checked(original['original_config']))['expires_at'])).isoformat(),
        'superseded_unreserved_purpose':'expression-layout-r22-runtime-qual',
        'superseded_unreserved_revision':R.ref(BASE/'layout-resume-r23/resource.json'),
        'time_precision_repair':'SAME_NOW_FOR_START_AND_END_NO_RESERVATION_OR_MODEL_OCCURRED_R23',
        'old_scoped_window_unchanged':parent['expires_at'],
        'upper_authorization_expires_at':json.loads(R.checked(original['original_config']))['expires_at'],
        'limits':LIMITS,'quantity_basis':'CONTINUING_OWNER_ENGINEERING_DELEGATION_MAIN_BOUNDED_DELTA',
        'old_calls_consumed':True,'refund':False,'automatic_paid_retry':False,
        'research_quota':False,'economic_allocation':False,'provider_changed':False})
    print(json.dumps({'resource':R.ref(RESOURCE),'historical_reservations':25,'additional_calls':2,'new_economic_slots':0}))

def validate():
    entry,guard=R.retained();value=json.loads(R.raw(RESOURCE))
    R.require(value['limits']==LIMITS and value['runtime']==R.ref(Path(__file__).resolve()),'bounded_runtime')
    R.require(datetime.now(timezone.utc)<datetime.fromisoformat(value['expires_at']),'original_review_window')
    for key in ('parent','source','original_config'):R.checked(value[key])
    upper=json.loads(R.checked(value['original_config']))['expires_at']
    R.require(value['upper_authorization_expires_at']==upper
        and datetime.fromisoformat(value['expires_at'])<=datetime.fromisoformat(upper)
        and datetime.fromisoformat(value['expires_at'])-datetime.fromisoformat(value['created_at'])<=timedelta(minutes=60),
        'fresh_scoped_window_within_real_upper_authorization')
    rows=json.loads(R.checked(value['history']));R.require(len(rows)==24
        and len({r['intent']['path']for r in rows})==24 and len({r['receipt']['path']for r in rows})==24,
        'distinct24_captures')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    failure=json.loads(R.checked(value['pre_submission_failure']))
    for key in ('intent','config','received','outcome','invocation'):R.checked(failure[key])
    inventory=guard.inventory(ROOT);known={r['intent']['path']for r in rows}|{failure['intent']['path']}
    allowed={str(intent(p).relative_to(ROOT))for p in PHASES}
    R.require(known<=set(inventory) and set(inventory)-known<=allowed and len(inventory)<=27,'monotonic_inventory')
    for path in set(inventory)-known:R.require(inventory[path]['resource_revision']==R.ref(RESOURCE),'exact_reservation')
    return entry,guard,value,inventory

def run(phase):
    entry,guard,resource,inventory=validate();number,turns,seconds,timeout=PHASES[phase]
    R.require(len(inventory)==number-1 and not intent(phase).exists(),'no_retry_or_out_of_order')
    manifest=(HERE/'review/manifest.json' if phase=='qualification' else HERE/'runtime-review/manifest.json')
    # The immutable native runner is loaded only from the already accepted LIVE scope.
    parent=(resource['parent_manifest'] if phase=='qualification' else R.ref(HERE/'review/manifest.json'))
    runner,_=R.retained_after_migration(entry,parent)
    config=json.loads(R.checked(resource['original_config']))
    config['expires_at']=resource['expires_at'];config['authorization']['native_max_calls']=27
    config['operating_resource_revision']=R.ref(RESOURCE)
    control=STATE/run_id(phase);directory=HERE/'native'/phase
    original_window=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(STATE.parent/'.native-call-reservations.lock'):
            _,g,res,inv=validate()
            R.require(len(inv)==number-1 and folder==control and path==intent(phase)
                and value['unit']=='qf-native-'+run_id(phase)
                and value['authorization_ref']=='manifest-sha256:'+R.ref(manifest)['sha256'],'exact_one_call')
            if path.exists():return False
            g.quiet(ROOT,{'run_id':run_id(phase),'control':str(control.relative_to(ROOT))})
            args=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in (('--max-turns',turns),('--run-budget',seconds),('--timeout',timeout)):
                R.require(args.count(flag)==1 and args[args.index(flag)+1]==str(wanted),'phase_bound')
            R.require('--property=ProtectSystem=strict'in args and '--property=ProtectHome=yes'in args,'same_sandbox')
            runner['R'].freeze(path,{**value,'resource_revision':R.ref(RESOURCE)})
            return True
    def window(folder):original_window(folder);validate()
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(STATE.parent/'.lock'):
        runner['protected'](ROOT,control)
        runner['R'].freeze(control/'config.json',R.enc(config))
        runner['R'].freeze(control/'received.json',{'resource':R.ref(RESOURCE),'manifest':R.ref(manifest),
                'config_sha256':R.sha(R.enc(config)),
            'builder_requested_independent_review':True,'economic_quota':False})
        try:
            receipt,final=runner['native'](ROOT,directory,R.ref(HERE/('native-'+phase+'.json')),
                R.raw(HERE/('request-'+phase+'.txt')).decode(),'manifest-sha256:'+R.ref(manifest)['sha256'],
                run_id(phase),max_turns=turns,control_dir=control)
            outcome={'status':'NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE','receipt':R.ref(receipt),'native_final':final}
        except Exception as exc:
            outcome={'status':getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),'error':str(exc),'automatic_retry':False}
        R.freeze(HERE/('outcome-'+phase+'.json'),outcome)
        print(json.dumps(outcome,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--phase',choices=PHASES)
    a=p.parse_args();prepare()if a.prepare else run(a.phase)
