"""Repurpose the one still-unreserved runtime slot for precise qualification completion."""
import argparse
import copy
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('_r29_original_resource',HERE/'resource_runtime.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P);R=P.R;C=P.C
RESOURCE=HERE/'completion/resource.json';RUN='expression-parent-r29-v2-completion-qual'
CONTROL=ROOT/'09_configs/research_settlement_receiver_state/scoped-parent-r29-v2-completion'/RUN
INTENT=CONTROL/'native-attempts/acceptor/launch-intent.json'
LIMITS={'historical_calls':36,'additional_calls':1,'global_total':37,'parallel':1,'max_turns':10,'seconds':240,'timeout':270,'paid_retries':0}
def prepare():
    entry,guard,v,inv=P.validate();R.require(len(inv)==36 and not P.intent('runtime').exists(),'one_unreserved_original_slot')
    rows=list(json.loads(R.checked(v['history'])))
    captures=list((HERE/'native/qualification/capture').glob('*/*/receipt.json'));R.require(len(captures)==1,'actual36_failed_capture')
    rows.append({'intent':R.ref(P.intent('qualification')),'receipt':R.ref(captures[0])})
    R.require(len(rows)==35 and len({r['intent']['path']for r in rows})==35,'35_actual_captures_one_prelaunch_failure')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    R.freeze(HERE/'completion/history36.json',rows)
    value={'schema_version':'bounded_qualification_completion_r29_v1','parent':R.ref(P.RESOURCE),'history':R.ref(HERE/'completion/history36.json'),
        'original_config':v['original_config'],'source':v['source'],'qualified_live_manifest':v['qualified_live_manifest'],
        'pre_submission_failure':v['pre_submission_failure'],'runtime':R.ref(Path(__file__).resolve()),'created_at':datetime.now(timezone.utc).isoformat(),
        'expires_at':v['expires_at'],'limits':LIMITS,'superseded_unreserved':str(P.intent('runtime').relative_to(ROOT)),
        'old36_calls_consumed':True,'refund':False,'automatic_paid_retry':False,'economic_quota':False,
        'purpose':'Finish Actor own missing real function checks and correct model/parent evidence attribution; no total cap increase'}
    R.freeze(RESOURCE,value);print(json.dumps({'resource':R.ref(RESOURCE),'global_cap_unchanged':37}))
def validate():
    entry,guard=R.retained();v=json.loads(R.raw(RESOURCE));R.require(v['limits']==LIMITS and v['runtime']==R.ref(Path(__file__).resolve()),'one_remaining_slot')
    parent=json.loads(R.checked(v['parent']));R.require(v['expires_at']==parent['expires_at']and datetime.now(timezone.utc)<datetime.fromisoformat(v['expires_at']),'original_window_not_extended')
    for k in('original_config','source','qualified_live_manifest'):R.checked(v[k])
    rows=json.loads(R.checked(v['history']));R.require(len(rows)==35 and len({r['intent']['path']for r in rows})==35,'actual_captures')
    for row in rows:C.verify_capture(guard,row['intent'],row['receipt'])
    failure=json.loads(R.checked(v['pre_submission_failure']));known={r['intent']['path']for r in rows}|{failure['intent']['path']}
    inv=guard.inventory(ROOT);allowed=str(INTENT.relative_to(ROOT))
    R.require(known<=set(inv)and set(inv)-known<={allowed}and len(inv)<=37 and not(ROOT/v['superseded_unreserved']).exists(),'no_second_use_original_runtime_slot')
    if allowed in inv:R.require(inv[allowed]['resource_revision']==R.ref(RESOURCE),'exact_reservation')
    return entry,guard,v,inv
def run():
    entry,guard,v,inv=validate();R.require(len(inv)==36 and not INTENT.exists(),'one_first_attempt')
    runner,_=R.retained_after_migration(entry,v['qualified_live_manifest'])
    target=HERE/'review/manifest.json';config=json.loads(R.checked(v['original_config']));config['expires_at']=v['expires_at'];config['authorization']['native_max_calls']=37;config['operating_resource_revision']=R.ref(RESOURCE)
    oldwindow=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(CONTROL.parent.parent/'.native-call-reservations.lock'):
            _,g,res,inventory=validate();R.require(len(inventory)==36 and folder==CONTROL and path==INTENT,'one_remaining_reservation')
            R.require(value['unit']=='qf-native-'+RUN and value['authorization_ref']=='manifest-sha256:'+R.ref(target)['sha256'],'bound_target')
            g.quiet(ROOT,{'run_id':RUN,'control':str(CONTROL.relative_to(ROOT))})
            args=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in(('--max-turns',10),('--run-budget',240),('--timeout',270)):
                R.require(args.count(flag)==1 and args[args.index(flag)+1]==str(wanted),'configured_iteration_and_time_bounds')
            R.require('--property=ProtectSystem=strict'in args and '--property=ProtectHome=yes'in args,'same_permissions')
            runner['R'].freeze(path,{**value,'resource_revision':R.ref(RESOURCE)});return True
    def window(folder):oldwindow(folder);validate()
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(CONTROL.parent.parent/'.lock'):
        runner['protected'](ROOT,CONTROL);runner['R'].freeze(CONTROL/'config.json',R.enc(config))
        runner['R'].freeze(CONTROL/'received.json',{'resource':R.ref(RESOURCE),'config_sha256':R.sha(R.enc(config)),'target':R.ref(target)})
        try:
            receipt,text=runner['native'](ROOT,HERE/'completion/native',R.ref(HERE/'native-invocation.json'),R.raw(HERE/'request-completion.txt').decode(),'manifest-sha256:'+R.ref(target)['sha256'],RUN,max_turns=10,control_dir=CONTROL)
            out={'status':'NATIVE_CAPTURE_NOT_ACCEPTANCE','receipt':R.ref(receipt),'native_final':text}
        except Exception as exc:out={'status':getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),'error':str(exc),'automatic_retry':False}
        R.freeze(HERE/'completion/outcome.json',out);print(json.dumps(out,ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');a=p.parse_args();prepare()if a.prepare else run()
