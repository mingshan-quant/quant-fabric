"""One explicit bounded completion allocation; retain all 21 earlier debits.

No economic quota, old-ticket reset, native permission change or automatic retry.
The new allocation is Main-selected under the continuing engineering delegation.
"""
from datetime import datetime, timezone
import argparse
import copy
import json
from pathlib import Path
import sys
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OLD=BASE/'expression-r17/rollout-r18'
HERE=BASE/'expression-r17/runtime-completion-r19'
sys.path.insert(0,str(OLD))
import resource_runtime as R
RESOURCE=HERE/'resource.json'
RUN='expression-r18-runtime-finish-qual'
CONTROL=ROOT/'09_configs/research_settlement_receiver_state/scoped-completion-r19'/RUN
INTENT=CONTROL/'native-attempts/acceptor/launch-intent.json'
PIN='a59dc83a647163c8c6fbe98b9e1a5f8329476d8246765dcd46a5c4a5e49644ea'

def verify_capture(guard,intent_ref,receipt_ref):
    intent=json.loads(R.checked(intent_ref));receipt=json.loads(R.checked(receipt_ref))
    path=ROOT/receipt_ref['path'];binding=receipt['binding']
    R.require(receipt['schema']=='native-run/v1' and receipt['authority']=='capture_only_not_acceptance'
        and binding['run_id']==intent['unit'].removeprefix('qf-native-')
        and binding['authorization_ref']==intent['authorization_ref']
        and binding['task_id']=='CODEX-QUANT-ROOT-ASCENT-20260909','history_binding')
    execution=receipt['execution']
    R.require(execution['raw_complete'] is True and type(execution['native_exit_code']) is int
        and execution['origin']=='observed_process' and execution['reason'] in ('exited','timeout')
        and json.loads(R.raw(path.parent/'execution.json'))==execution,'actual_terminal_not_success_claim')
    manifest=json.loads(guard.captured(path,dict(file='manifest.json',sha256=receipt['manifest_sha256'])))
    R.require(manifest['binding']==binding,'capture_manifest')
    for stream in ('stdout','stderr'):guard.captured(path,receipt['raw'][stream])
    if receipt.get('result_available'):guard.captured(path,receipt['result_slice'])

def prepare():
    R.require(R.ref(OLD/'resource_runtime.py')['sha256']==PIN,'original_r18_guard')
    entry,guard,previous,inventory=R.validate(R.ref(OLD/'review/manifest.json'),observe=True)
    R.require(len(inventory)==21,'all21_actual_intents')
    rows=list(json.loads(R.checked(previous['historical_debits'])))
    for phase in ('qualification','runtime'):
        intent=ROOT/'09_configs/research_settlement_receiver_state/scoped-reviews-r18'/('expression-r18-'+phase+'-qual')/'native-attempts/acceptor/launch-intent.json'
        captures=list((OLD/'native'/phase/'capture').glob('*/*/receipt.json'))
        R.require(len(captures)==1,'one_complete_'+phase+'_capture')
        rows.append(dict(intent=R.ref(intent),receipt=R.ref(captures[0])))
    R.require(len(rows)==21,'no_refund_or_reset')
    for row in rows:verify_capture(guard,row['intent'],row['receipt'])
    R.freeze(HERE/'history21.json',rows)
    original=json.loads(R.checked(R.ref(OLD/'review/native-invocation.json')))
    amended=copy.deepcopy(original)
    for flag,before,after in (('--run-budget','450','180'),('--timeout','480','210')):
        args=amended['args'];R.require(args.count(flag)==1 and args[args.index(flag)+1]==before,'retained_time_bound')
        args[args.index(flag)+1]=after
    amended['purpose']='ONE_MAIN_SELECTED_COMPLETION_OF_PRESERVED_RUNTIME_REVIEW_NOT_FULL_REAUDIT'
    R.freeze(HERE/'native-invocation.json',amended)
    resource=dict(schema_version='bounded_runtime_completion_resource_v1',
        parent=R.ref(OLD/'review/resource.json'),parent_manifest=R.ref(OLD/'review/manifest.json'),
        runtime_manifest=R.ref(OLD/'runtime-review/manifest.json'),history=R.ref(HERE/'history21.json'),
        source=previous['source'],runtime=R.ref(Path(__file__).resolve()),
        created_at=datetime.now(timezone.utc).isoformat(),expires_at=previous['expires_at'],
        limits=dict(historical_calls=21,additional_calls=1,global_total=22,parallel=1,
                    max_turns=12,run_budget_seconds=180,timeout_seconds=210),
        purpose=RUN,quantity_basis='MAIN_SELECTED_UNDER_CONTINUING_OWNER_ENGINEERING_DELEGATION',
        previous_resource_unchanged=True,old_failed_call_consumed=True,
        automatic_paid_retry=False,economic_quota=False,refund=False,provider_changed=False,
        permission_template=R.ref(OLD/'review/native-invocation.json'))
    R.freeze(RESOURCE,resource)
    print(json.dumps({'resource':R.ref(RESOURCE),'historical_calls':21,'additional_calls':1,
                      'old_caps_unchanged':True,'economic_quota':False}))

def validate():
    entry,guard=R.retained();resource=json.loads(R.raw(RESOURCE))
    R.require(resource['runtime']==R.ref(Path(__file__).resolve()) and resource['purpose']==RUN,'this_exact_completion')
    R.require(resource['limits']==dict(historical_calls=21,additional_calls=1,global_total=22,parallel=1,
        max_turns=12,run_budget_seconds=180,timeout_seconds=210),'one_bounded_completion')
    R.require(datetime.now(timezone.utc)<datetime.fromisoformat(resource['expires_at']),'no_window_extension')
    R.checked(resource['source']);R.checked(resource['parent']);R.checked(resource['runtime_manifest'])
    original=json.loads(R.checked(resource['parent']))
    R.require(original['limits']['global_total']==21,'old21_not_rewritten')
    history=json.loads(R.checked(resource['history']));R.require(len(history)==21,'history21')
    for row in history:verify_capture(guard,row['intent'],row['receipt'])
    inventory=guard.inventory(ROOT);known={r['intent']['path'] for r in history}
    planned=str(INTENT.relative_to(ROOT))
    R.require(known<=set(inventory) and (set(inventory)-known)<={planned} and len(inventory)<=22,'exact_monotonic_inventory')
    if planned in inventory:R.require(inventory[planned]['resource_revision']==R.ref(RESOURCE),'this_reserved_allocation')
    return entry,guard,resource,inventory

def run():
    entry,guard,resource,inventory=validate()
    R.require(not INTENT.exists(),'no_repeat_paid_invocation')
    runner,_=R.retained_after_migration(entry,resource['parent_manifest'])
    baseline=json.loads(R.checked(json.loads(R.raw(OLD/'review/resource.json'))['original_config']))
    baseline['expires_at']=resource['expires_at'];baseline['authorization']['native_max_calls']=22
    baseline['operating_resource_revision']=R.ref(RESOURCE)
    original_window=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(CONTROL.parent.parent/'.native-call-reservations.lock'):
            _,g,res,inv=validate()
            R.require(folder==CONTROL and path==INTENT and value['unit']=='qf-native-'+RUN
                and value['authorization_ref']=='resource-sha256:'+R.ref(RESOURCE)['sha256'],'exact_completion_intent')
            if path.exists():return False
            g.quiet(ROOT,dict(run_id=RUN,control=str(CONTROL.relative_to(ROOT))))
            R.require(len(inv)==21,'last_single_completion_slot')
            actual=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in (('--max-turns','12'),('--run-budget','180'),('--timeout','210')):
                R.require(actual.count(flag)==1 and actual[actual.index(flag)+1]==wanted,'bounded_native_argument')
            R.require('--property=ProtectSystem=strict' in actual and '--property=ProtectHome=yes' in actual,'unchanged_sandbox')
            runner['R'].freeze(path,{**value,'resource_revision':R.ref(RESOURCE)})
            return True
    def window(folder):original_window(folder);validate()
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(CONTROL.parent.parent/'.lock'):
        runner['protected'](ROOT,CONTROL)
        runner['R'].freeze(CONTROL/'config.json',R.enc(baseline))
        runner['R'].freeze(CONTROL/'received.json',dict(resource=R.ref(RESOURCE),
            config_sha256=R.sha(R.enc(baseline)),explicit_main_selected_completion=True))
        try:
            receipt,final=runner['native'](ROOT,HERE/'native',R.ref(HERE/'native-invocation.json'),
                R.raw(HERE/'request.txt').decode(),'resource-sha256:'+R.ref(RESOURCE)['sha256'],RUN,
                max_turns=12,control_dir=CONTROL)
            outcome=dict(status='NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE',receipt=R.ref(receipt),native_final=final)
        except Exception as exc:
            outcome=dict(status=getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),error=str(exc),automatic_retry=False)
        R.freeze(HERE/'outcome.json',outcome);print(json.dumps(outcome,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');a=p.parse_args()
    prepare() if a.prepare else run()
