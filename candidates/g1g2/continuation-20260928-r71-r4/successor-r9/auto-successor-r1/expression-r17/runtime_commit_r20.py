"""One bounded Actor commit; all 22 old attempts remain consumed."""
import argparse
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
sys.path.insert(0,str(BASE));sys.path.insert(0,str(BASE/'rollout-r18'))
import resource_runtime as R
import runtime_completion_r19 as P
HERE=BASE/'runtime-commit-r20'
RESOURCE=HERE/'resource.json'
RUN='expression-r18-runtime-commit-qual'
CONTROL=ROOT/'09_configs/research_settlement_receiver_state/scoped-commit-r20'/RUN
INTENT=CONTROL/'native-attempts/acceptor/launch-intent.json'
LIMITS=dict(historical_calls=22,additional_calls=1,global_total=23,parallel=1,
            max_turns=6,run_budget_seconds=120,timeout_seconds=150)

def prepare():
    entry,guard,parent,inventory=P.validate()
    R.require(len(inventory)==22 and P.INTENT.exists(),'all22_debits_present')
    rows=list(json.loads(R.checked(parent['history'])))
    captures=list((P.HERE/'native/capture').glob('*/*/receipt.json'))
    R.require(len(captures)==1,'one_actual_completion_capture')
    rows.append(dict(intent=R.ref(P.INTENT),receipt=R.ref(captures[0])))
    for row in rows:P.verify_capture(guard,row['intent'],row['receipt'])
    R.freeze(HERE/'history22.json',rows)
    native=copy.deepcopy(json.loads(R.checked(R.ref(P.HERE/'native-invocation.json'))))
    for flag,before,after in (('--run-budget','180','120'),('--timeout','210','150')):
        args=native['args'];R.require(args.count(flag)==1 and args[args.index(flag)+1]==before,'parent_bound')
        args[args.index(flag)+1]=after
    native['purpose']='ACTOR_DECISION_COMMIT_FROM_OWN_PRESERVED_RAW_EVIDENCE_NO_REAUDIT'
    R.freeze(HERE/'native-invocation.json',native)
    R.freeze(RESOURCE,dict(schema_version='bounded_actor_commit_resource_v1',
        parent=R.ref(P.RESOURCE),parent_manifest=parent['parent_manifest'],
        runtime_manifest=parent['runtime_manifest'],history=R.ref(HERE/'history22.json'),
        source=parent['source'],runtime=R.ref(Path(__file__).resolve()),
        created_at=datetime.now(timezone.utc).isoformat(),expires_at=parent['expires_at'],
        limits=LIMITS,purpose=RUN,quantity_basis='MAIN_SELECTED_UNDER_CONTINUING_OWNER_ENGINEERING_DELEGATION',
        previous_resources_unchanged=True,old_failed_calls_consumed=True,
        automatic_paid_retry=False,economic_quota=False,refund=False,provider_changed=False,
        permission_template=R.ref(P.HERE/'native-invocation.json')))
    print(json.dumps(dict(resource=R.ref(RESOURCE),old_debits=22,new_call=1,method='COMMIT_OWN_RAW_NOT_REAUDIT')))

def validate():
    entry,guard=R.retained();resource=json.loads(R.raw(RESOURCE))
    R.require(resource['runtime']==R.ref(Path(__file__).resolve()) and resource['purpose']==RUN,'exact_commit_runtime')
    R.require(resource['limits']==LIMITS,'finite_commit')
    R.require(datetime.now(timezone.utc)<datetime.fromisoformat(resource['expires_at']),'original_window')
    for key in ('source','parent','runtime_manifest'):R.checked(resource[key])
    R.require(json.loads(R.checked(resource['parent']))['limits']['global_total']==22,'old22_unchanged')
    rows=json.loads(R.checked(resource['history']));R.require(len(rows)==22,'history22')
    for row in rows:P.verify_capture(guard,row['intent'],row['receipt'])
    inventory=guard.inventory(ROOT);known={r['intent']['path'] for r in rows}
    planned=str(INTENT.relative_to(ROOT))
    R.require(known<=set(inventory) and (set(inventory)-known)<={planned} and len(inventory)<=23,'monotonic_no_hidden_calls')
    if planned in inventory:R.require(inventory[planned]['resource_revision']==R.ref(RESOURCE),'exact_reservation')
    return entry,guard,resource,inventory

def run():
    entry,guard,resource,inventory=validate();R.require(not INTENT.exists(),'no_retry')
    runner,_=R.retained_after_migration(entry,resource['parent_manifest'])
    original=json.loads(R.raw(BASE/'rollout-r18/review/resource.json'))
    config=json.loads(R.checked(original['original_config']))
    config['expires_at']=resource['expires_at'];config['authorization']['native_max_calls']=23
    config['operating_resource_revision']=R.ref(RESOURCE)
    original_window=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(CONTROL.parent.parent/'.native-call-reservations.lock'):
            _,g,res,inv=validate()
            R.require(folder==CONTROL and path==INTENT and value['unit']=='qf-native-'+RUN
                and value['authorization_ref']=='resource-sha256:'+R.ref(RESOURCE)['sha256'],'exact_intent')
            if path.exists():return False
            g.quiet(ROOT,dict(run_id=RUN,control=str(CONTROL.relative_to(ROOT))))
            R.require(len(inv)==22,'last_slot')
            actual=json.loads(R.raw(path.parent/'invocation.json'))['args']
            for flag,wanted in (('--max-turns','6'),('--run-budget','120'),('--timeout','150')):
                R.require(actual.count(flag)==1 and actual[actual.index(flag)+1]==wanted,'native_bound')
            R.require('--property=ProtectSystem=strict' in actual and '--property=ProtectHome=yes' in actual,'same_sandbox')
            runner['R'].freeze(path,{**value,'resource_revision':R.ref(RESOURCE)})
            return True
    def window(folder):original_window(folder);validate()
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(CONTROL.parent.parent/'.lock'):
        runner['protected'](ROOT,CONTROL)
        runner['R'].freeze(CONTROL/'config.json',R.enc(config))
        runner['R'].freeze(CONTROL/'received.json',dict(resource=R.ref(RESOURCE),config_sha256=R.sha(R.enc(config)),explicit_main_selected_commit=True))
        try:
            receipt,final=runner['native'](ROOT,HERE/'native',R.ref(HERE/'native-invocation.json'),
                R.raw(HERE/'request.txt').decode(),'resource-sha256:'+R.ref(RESOURCE)['sha256'],RUN,
                max_turns=6,control_dir=CONTROL)
            outcome=dict(status='NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE',receipt=R.ref(receipt),native_final=final)
        except Exception as exc:
            outcome=dict(status=getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),error=str(exc),automatic_retry=False)
        R.freeze(HERE/'outcome.json',outcome);print(json.dumps(outcome,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true');args=parser.parse_args()
    prepare() if args.prepare else run()
