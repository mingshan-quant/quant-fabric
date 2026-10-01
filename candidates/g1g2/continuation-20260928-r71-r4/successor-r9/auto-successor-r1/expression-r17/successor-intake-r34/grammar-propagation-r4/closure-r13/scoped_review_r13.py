"""Limited same-Mission engineering review; old intents are never refunded."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import types

ROOT = Path('/opt/quant-fabric')
BASE = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34'
HERE = Path(__file__).resolve().parent
EXPECTED = BASE/'grammar-propagation-r4/closure-r13'
CONTROL = ROOT/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r13'
RESOURCE = CONTROL/'resource-v2.json'
PREPARED_V1 = CONTROL/'resource-v1.json'
PREPARED_V1_SHA = '3b05a552e456b7c87485acfeafa379261537908da0d8c8751d6cfacf26e74f98'
UPPER = BASE/'receiver-freeze-r2/active-config.preimage.json'
UPPER_SHA = 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
PRIOR_RESOURCE = ROOT/'09_configs/research_settlement_receiver_state/resource-revisions/successor11-terminal-r7-20261001/revision.json'
PRIOR_SHA = 'ffe152ce203c9dc56c977b8a9bbf1f0c19cc7d7d45bc5f4c583290e0fc31ce8d'
OLD = HERE.parent/'closure-r12'
OLD_DRIVER = OLD/'scoped_review_r12.py'
OLD_DRIVER_SHA = '64276f209258755300585547921e9e7effc640ec93ae34bd6d78c1364178bfa4'
OLD_RESOURCE = ROOT/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12/resource-v1.json'
OLD_RESOURCE_SHA = '01a9e6fe070e55f31634c76f60cf8cc0538cc9cb8ee32015c762f830628df807'
OLD_H64 = ROOT/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12/closure-r12-qualification-qual/native-attempts/acceptor/launch-intent.json'
OLD_H65 = ROOT/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12/closure-r12-runtime-qual/native-attempts/acceptor/launch-intent.json'
OLD_MANIFEST = OLD/'qualification/manifest.json'
OLD_MANIFEST_SHA = '8c8daee2c5346ca30c05642e570ee01088bd4d1af0923edfae5e632240fc11b8'
H64_INTENT_COPY = OLD/'H64-intent.actual.json'
H64_INTENT_COPY_SHA = '7f7ec179cb450977a873590ab9d433a6fe6cc2d3505a6e808b953b4dc4c1da68'
H64_INVOCATION_COPY = OLD/'H64-invocation.actual.json'
H64_INVOCATION_COPY_SHA = '0a29c9cb7661efb9a560ec6b9308203846fcfcb350164eb8cfceecd93604d7b3'
HISTORY60 = OLD/'r7-history-60.actual.json'
HISTORY60_SHA = '394b576604d7b98307fd282f3241c363059a802bde3f9782d40c6a45729a1132'
CUSTODY63 = OLD/'original-63-custody.fenced.actual.json'
CUSTODY63_SHA = '6d1a81d8b8a620fde2d10f9d51d27f7318530d4e7f866a8c73490a49c8f6f65f'
LIMITS = dict(historical_debits=64, additional_calls=1, global_total=65,
    parallel=1, paid_retries=0, max_turns=24, run_seconds=240, timeout=270)
PHASES = ('qualification',)

def require(ok, why):
    if not ok:
        raise ValueError('closure_r12:'+why)

def module(path, pin):
    require(path.resolve()==path and path.is_relative_to(ROOT/'04_reports'), 'physical_module')
    with path.open('rb') as stream:
        body=stream.read(2097153)
    require(len(body)<=2097152 and hashlib.sha256(body).hexdigest()==pin, 'module_pin')
    m=types.ModuleType('_closure_r12_'+path.stem)
    m.__file__=str(path)
    exec(compile(body,str(path),'exec',dont_inherit=True),m.__dict__)
    return m

def helpers():
    require(HERE==EXPECTED and HERE.resolve()==HERE, 'actual_Hub_namespace')
    old_driver=module(OLD_DRIVER,OLD_DRIVER_SHA)
    return old_driver.helpers()

def purpose(phase):
    require(phase in PHASES, 'qualification_only')
    return dict(run_id='closure-r13-corrective-qualification',
        target_path=str((HERE/(phase+'-r2')/'manifest.json').relative_to(ROOT)),
        request_path=str((HERE/(phase+'-request.txt')).relative_to(ROOT)))

def intent(phase):
    require(phase in PHASES, 'qualification_only')
    return CONTROL/'closure-r13-corrective-qualification/native-attempts/acceptor/launch-intent.json'

def original_63(g, prior, inventory):
    history_ref=prior['historical_intents']
    require(history_ref['sha256']==HISTORY60_SHA
        and g.raw(HISTORY60)==g.checked(ROOT,history_ref), 'r7_original_60_bytes')
    old=g.decode(g.checked(ROOT,history_ref))
    require(type(old) is list and len(old)==60
        and all(type(ref) is dict and set(ref)=={'path','sha256'} for ref in old), 'r7_60_shape')
    require(set(prior['purposes'])=={'qualification','governance','acceptor'}, 'r7_three_purposes')
    expected={}
    for ref in old:
        require(ref['path'] not in expected, 'r7_60_unique')
        g.checked(ROOT,ref)
        expected[ref['path']]=ref
    for name,purpose_value in prior['purposes'].items():
        require(purpose_value['role'] in ('acceptor','governance')
            and type(purpose_value['run_id']) is str, 'r7_purpose_identity')
        control=g.physical(ROOT,purpose_value['control'])
        require(control.is_relative_to(CONTROL.parent), 'r7_purpose_scope')
        path=control/'native-attempts'/purpose_value['role']/'launch-intent.json'
        ref=g.reference(ROOT,path)
        require(ref['path'] not in expected
            and g.decode(g.checked(ROOT,ref))['unit']=='qf-native-'+purpose_value['run_id'],
            'r7_purpose_debit')
        expected[ref['path']]=ref
    require(len(expected)==63, 'r7_exact_63')
    custody=g.decode(g.raw(CUSTODY63))
    require(g.reference(ROOT,CUSTODY63)['sha256']==CUSTODY63_SHA
        and custody['all_five_original_fences_held'] is True
        and custody['original_helper']['sha256']=='cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4'
        and custody['original_proof']['retained_native_intents']==[
            expected[path] for path in sorted(expected)], 'fenced_63_custody')
    actual={path:g.reference(ROOT,ROOT/path) for path in inventory}
    require(actual==expected, 'current_63_exact_original_bytes')
    return [expected[path] for path in sorted(expected)]

def historical_64(g, prior, inventory):
    require(not os.path.lexists(OLD_H65), 'retired_old_runtime_must_be_unused')
    require(not os.path.lexists(OLD/'qualification/accepted/actor-receipt.json'),
        'failed_h64_must_remain_unsigned')
    require(g.reference(ROOT,OLD_RESOURCE)['sha256']==OLD_RESOURCE_SHA,
        'original_resource65_bytes')
    old_resource=g.decode(g.checked(ROOT,g.reference(ROOT,OLD_RESOURCE)))
    require(old_resource['limits']['historical_debits']==63
        and old_resource['limits']['additional_calls']==2
        and old_resource['limits']['global_total']==65
        and old_resource['limits']['paid_retries']==0
        and old_resource['prior_prepared_resource']==g.reference(ROOT,PRIOR_RESOURCE)
        and len(old_resource['historical_intents'])==63, 'original_resource65_identity')
    require(g.reference(ROOT,OLD_MANIFEST)['sha256']==OLD_MANIFEST_SHA,
        'original_qualification_target')
    h64_path=str(OLD_H64.relative_to(ROOT))
    require(h64_path in inventory, 'failed_h64_not_in_global_inventory')
    old63={path:inventory[path] for path in inventory if path!=h64_path}
    refs=original_63(g,prior,old63)
    require(old_resource['historical_intents']==refs, 'old_resource_history_exact')
    h64_ref=g.reference(ROOT,OLD_H64)
    require(g.reference(ROOT,H64_INTENT_COPY)['sha256']==H64_INTENT_COPY_SHA
        and g.raw(OLD_H64)==g.raw(H64_INTENT_COPY), 'failed_h64_intent_copy_exact')
    old_invocation=OLD_H64.parent/'invocation.json'
    require(g.reference(ROOT,H64_INVOCATION_COPY)['sha256']==H64_INVOCATION_COPY_SHA
        and g.raw(old_invocation)==g.raw(H64_INVOCATION_COPY),
        'failed_h64_invocation_copy_exact')
    h64=g.decode(g.checked(ROOT,h64_ref))
    require(h64==inventory[h64_path]
        and set(h64)=={'at','unit','authorization_ref','status','resource_revision'}
        and h64['unit']=='qf-native-closure-r12-qualification-qual'
        and h64['authorization_ref']=='manifest-sha256:'+OLD_MANIFEST_SHA
        and h64['resource_revision']==g.reference(ROOT,OLD_RESOURCE)
        and h64['status']=='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
        'failed_h64_exact_debit')
    capture_path=OLD/'native/qualification/capture-proof.json'
    outcome_path=OLD/'native/qualification/outcome.json'
    capture_ref=g.reference(ROOT,capture_path)
    outcome_ref=g.reference(ROOT,outcome_path)
    capture=g.decode(g.checked(ROOT,capture_ref))
    outcome=g.decode(g.checked(ROOT,outcome_ref))
    execution=capture['execution']
    require(capture['native_success'] is False
        and execution['reason']=='exited' and execution['native_exit_code']==1
        and execution['raw_complete'] is True and execution['error'] is None
        and execution['wrapper_signal'] is None
        and capture['binding']['run_id']=='closure-r12-qualification-qual'
        and capture['binding']['authorization_ref']==h64['authorization_ref']
        and outcome['status']=='NATIVE_FAILURE_PRESERVED'
        and 'NOT_ACCEPTED_FOR_SIGNATURE' in outcome['independent_text']
        and outcome['receipt']==capture['files']['receipt']
        and outcome['signature_checked'] is False
        and outcome['automatic_retry'] is False
        and outcome['registration'] is False,
        'failed_h64_capture_and_outcome')
    for name,ref in capture['files'].items():
        if name in ('stdout','stderr'):
            path=g.physical(ROOT,ref['path'])
            require(path.is_relative_to(OLD/'native/qualification/capture')
                and hashlib.sha256(g.raw(path,8388608)).hexdigest()==ref['sha256'],
                'failed_h64_raw_stream:'+name)
        else:
            g.checked(ROOT,ref)
    return sorted([*refs,h64_ref],key=lambda ref:ref['path']), dict(
        old_resource=g.reference(ROOT,OLD_RESOURCE),old_manifest=g.reference(ROOT,OLD_MANIFEST),
        failed_intent=h64_ref,failed_capture=capture_ref,failed_outcome=outcome_ref,
        failed_intent_copy=g.reference(ROOT,H64_INTENT_COPY),
        failed_invocation=g.reference(ROOT,old_invocation),
        failed_invocation_copy=g.reference(ROOT,H64_INVOCATION_COPY),
        retired_unspent_runtime_intent_path=str(OLD_H65.relative_to(ROOT)))

def validate_inventory(g, prior, value, inventory):
    history={ref['path'] for ref in value['historical_intents']}
    require(len(history)==len(value['historical_intents'])==64, 'unique_history')
    require(history<=set(inventory), 'historical_debit_missing')
    retained={path:inventory[path] for path in history}
    expected,recovery=historical_64(g,prior,retained)
    require(value['historical_intents']==expected
        and value['recovery_contract']==recovery,'failed_h64_history_continuity')
    planned={str(intent(phase).relative_to(ROOT)):phase for phase in PHASES}
    extra=set(inventory)-history
    require(not history&set(planned) and extra<=set(planned)
        and len(inventory)<=LIMITS['global_total'], 'bounded_inventory')
    for path in extra:
        phase=planned[path]
        ref=g.reference(ROOT,ROOT/path)
        actual=g.decode(g.checked(ROOT,ref))
        require(actual==inventory[path]
            and set(actual)=={'at','unit','authorization_ref','status','resource_revision'}
            and actual['unit']=='qf-native-'+purpose(phase)['run_id']
            and actual['authorization_ref']=='manifest-sha256:'+g.reference(
                ROOT,ROOT/purpose(phase)['target_path'])['sha256']
            and actual['status']=='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'
            and actual['resource_revision']==g.reference(ROOT,RESOURCE),
            'new_intent_exact_phase_and_resource')

def preintent_directory(path, allowed):
    require(path.resolve()==path, 'preintent_physical_directory')
    if os.path.lexists(path):
        require(path.is_dir() and {child.name for child in path.iterdir()}<=allowed,
            'preintent_owned_directory_only')
    else:
        path.mkdir(mode=0o700)

def resume_preintent(g, phase, folder, request, invocation):
    require(not os.path.lexists(intent(phase)), 'preintent_no_existing_debit')
    preintent_directory(HERE/'native', {'qualification'})
    preintent_directory(folder, {'request.txt','invocation.json'})
    purpose_root=CONTROL/'closure-r13-corrective-qualification'
    preintent_directory(purpose_root, {'native-attempts'})
    preintent_directory(purpose_root/'native-attempts', {'acceptor'})
    preintent_directory(intent(phase).parent, {'invocation.json'})
    for path,expected in ((folder/'request.txt',request),(folder/'invocation.json',g.encoded(invocation)),
        (intent(phase).parent/'invocation.json',g.encoded(invocation))):
        if os.path.lexists(path):
            require(g.raw(path)==expected, 'preintent_existing_bytes')
    g.freeze(folder/'request.txt',request)
    g.freeze(folder/'invocation.json',invocation)
    g.freeze(intent(phase).parent/'invocation.json',invocation)

def prepare():
    g,_,_,old=helpers()
    require(not RESOURCE.exists(), 'prepare_once')
    upper_ref=g.reference(ROOT,UPPER)
    require(upper_ref['sha256']==UPPER_SHA, 'original_upper')
    upper=g.decode(g.checked(ROOT,upper_ref))
    require(upper['authorization']['source']==g.OWNER_REF
        and upper['authorization']['mission']==g.MISSION, 'continuing_delegation')
    g.checked(ROOT,g.OWNER_REF)
    require(type(upper['authorization']['per_native_seconds']) is int
        and LIMITS['run_seconds']<=upper['authorization']['per_native_seconds']
        and upper['authorization']['parallel']==1
        and upper['authorization']['automatic_paid_retries']==0, 'original_per_call_bounds')
    inventory=old.inventory(ROOT)
    require(len(inventory)==64, 'all_64_debits_preserved')
    prior_ref=g.reference(ROOT,PRIOR_RESOURCE)
    require(prior_ref['sha256']==PRIOR_SHA, 'old_revision_preserved')
    prior=g.decode(g.checked(ROOT,prior_ref))
    require(prior['limits']['global_total']==63, 'prior_spent_cap')
    history,recovery=historical_64(g,prior,inventory)
    now=datetime.now(timezone.utc)
    v1_ref = g.reference(ROOT, PREPARED_V1)
    require(v1_ref['sha256'] == PREPARED_V1_SHA and not intent('qualification').exists(),
        'prior_prepared_revision_unspent')
    v1 = g.decode(g.checked(ROOT, v1_ref))
    require(v1['limits'] == LIMITS and v1['historical_intents'] == history
        and v1['recovery_contract'] == recovery, 'same_unspent_review_no_refill')
    expires=min(now+timedelta(hours=4),datetime.fromisoformat(upper['expires_at']),
        datetime.fromisoformat(v1['expires_at']))
    require(now<expires, 'finite_delegation')
    require(CONTROL.stat().st_mode&0o777==0o700, 'protected_control')
    value=dict(schema_version='same_mission_corrective_qualification_resource_v1',mission=g.MISSION,
        created_at=now.isoformat(),expires_at=expires.isoformat(),owner_source=g.OWNER_REF,
        upper_config=upper_ref,limits=LIMITS,prior_prepared_resource=prior_ref,
        historical_intents=history,recovery_contract=recovery,
        purposes={phase:purpose(phase) for phase in PHASES},
        driver=g.reference(ROOT,Path(__file__).resolve()),
        superseded_unspent_resource=v1_ref,
        revision_reason='C3_C4_FIXED_BEFORE_ANY_H65_INTENT_NO_NEW_CALL_OR_EXPIRY',
        quantity_basis='MAIN_SELECTED_ONE_REMAINING_ENGINEERING_REVIEW_WITHIN_CONTINUING_DELEGATION_NOT_OWNER_LITERAL',
        old_runtime_authorization_retired=True,no_runtime_purpose=True,
        native_sandbox_unchanged=True,historical_charges_retained=True,
        automatic_retry=False,economic_allocation=False,refund=False,refill=False)
    g.freeze(RESOURCE,value)
    g.freeze(HERE/'resource-readback-v2.json',value)
    print(json.dumps(dict(resource=g.reference(ROOT,RESOURCE),paid_calls=0,limits=LIMITS)))

def validate(phase, observe=False):
    require(phase in PHASES, 'qualification_only')
    g,r,runner,old=helpers()
    value=g.decode(g.raw(RESOURCE))
    require(value['schema_version']=='same_mission_corrective_qualification_resource_v1'
        and value['mission']==g.MISSION and value['limits']==LIMITS
        and value['driver']==g.reference(ROOT,Path(__file__).resolve())
        and value['purposes']=={p:purpose(p) for p in PHASES}
        and value['old_runtime_authorization_retired'] is True
        and value['no_runtime_purpose'] is True
        and value['owner_source']==g.OWNER_REF
        and value['upper_config']==dict(path=str(UPPER.relative_to(ROOT)),sha256=UPPER_SHA)
        and value['prior_prepared_resource']==dict(path=str(PRIOR_RESOURCE.relative_to(ROOT)),sha256=PRIOR_SHA)
        and value['native_sandbox_unchanged'] is True
        and value['historical_charges_retained'] is True
        and all(value[k] is False for k in ('automatic_retry','economic_allocation','refund','refill')),
        'exact_resource')
    upper=g.decode(g.checked(ROOT,value['upper_config']))
    require(type(upper['authorization']['per_native_seconds']) is int
        and LIMITS['run_seconds']<=upper['authorization']['per_native_seconds']
        and upper['authorization']['parallel']==1
        and upper['authorization']['automatic_paid_retries']==0, 'original_per_call_bounds')
    prior=g.decode(g.checked(ROOT,value['prior_prepared_resource']))
    require(prior['limits']['global_total']==63, 'old_resource_intact')
    g.checked(ROOT,value['owner_source'])
    require(value['superseded_unspent_resource'] == dict(
        path=str(PREPARED_V1.relative_to(ROOT)), sha256=PREPARED_V1_SHA), 'unspent_prior_identity')
    v1 = g.decode(g.checked(ROOT, value['superseded_unspent_resource']))
    require(v1['limits'] == LIMITS and v1['historical_intents'] == value['historical_intents']
        and v1['recovery_contract'] == value['recovery_contract']
        and datetime.fromisoformat(value['expires_at']) <= datetime.fromisoformat(v1['expires_at']),
        'no_new_call_or_expiry_from_revision')
    now=datetime.now(timezone.utc)
    created,expires=map(datetime.fromisoformat,(value['created_at'],value['expires_at']))
    require(created<=now and created<expires<=created+timedelta(hours=4)
        and expires<=datetime.fromisoformat(upper['expires_at'])
        and (observe or now<expires), 'finite_time')
    inventory=old.inventory(ROOT)
    validate_inventory(g,prior,value,inventory)
    target=g.reference(ROOT,ROOT/purpose(phase)['target_path'])
    manifest=g.decode(g.checked(ROOT,target))
    require(manifest['registry_role']=='CURRENT_FROZEN_DELIVERY'
        and manifest['scoped_review_resource']==value
        and manifest['scoped_review_resource_reference']==g.reference(ROOT,RESOURCE)
        and manifest['scope']=='EXACT_POST_REGISTRATION_TERMINAL_ONLY'
        and manifest['source24_changed'] is False
        and manifest['candidate_sources']=={'receiver_terminal_r13':manifest['receiver_terminal_r13']['candidate']},
        'actual_frozen_scope')
    rows=manifest['files']
    require(0<len(rows)<=96 and len({x['path'] for x in rows})==len(rows), 'bounded_files')
    for row in rows:
        body=g.checked(ROOT,{k:row[k] for k in ('path','sha256')})
        require(type(row['bytes']) is int and row['bytes']==len(body), 'file_bytes')
    require(manifest['recovery_contract']==value['recovery_contract']
        and manifest['no_runtime_authority'] is True,
        'corrective_target_not_old_h64_or_runtime')
    request=g.reference(ROOT,HERE/(phase+'-request.txt'))
    require(all(any({k:x[k] for k in ('path','sha256')}==ref for x in rows)
        for ref in (request,value['driver'])), 'request_and_driver_bound')
    require((ROOT/'09_configs/research_settlement_receiver_state/.native-call-reservations.lock').is_file(),
        'original_reservation_fence')
    capacity=(ROOT.stat().st_dev, __import__('os').statvfs(ROOT))
    require(capacity[1].f_bavail*capacity[1].f_frsize>=4294967296, 'recovery_floor')
    return g,r,runner,value,target,request

def run(phase, observe=False):
    require(phase in PHASES, 'qualification_only')
    g,r,runner,value,target,request_ref=validate(phase,observe)
    folder=HERE/'native'/phase
    template=g.NATIVE_TEMPLATE
    args_template=g.decode(g.checked(ROOT,template))['args'].copy()
    for flag,number in (('--max-turns','24'),('--run-budget','240'),('--timeout','270')):
        require(args_template.count(flag)==1,'original_flag')
        args_template[args_template.index(flag)+1]=number
    request=g.checked(ROOT,request_ref).decode('utf-8')
    args,unit=runner.inline_arguments(ROOT,folder,args_template,request,
        'manifest-sha256:'+target['sha256'],purpose(phase)['run_id'],24)
    invocation=dict(args=args,template=template,request_sha256=r.sha(request.encode()),
        automatic_from_settlement=False)
    if not observe:
        with r.locked(CONTROL.parent/'.native-call-reservations.lock'):
            _,_,_,v,t,q=validate(phase)
            require((v,t,q)==(value,target,request_ref),'fenced_same_target')
            require(not intent(phase).exists(),'never_paid_retry')
            g.quiet({'purposes':{'acceptor':{'wrapper_unit':'qf-closure-r13-review.service'}}},'acceptor')
            resume_preintent(g,phase,folder,request.encode(),invocation)
            g.freeze(intent(phase),dict(at=r.now(),unit=unit,
                authorization_ref='manifest-sha256:'+target['sha256'],
                status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',resource_revision=g.reference(ROOT,RESOURCE)))
            result=subprocess.run(args,capture_output=True,text=True,timeout=20)
            g.freeze(folder/'submission.json',dict(exit_code=result.returncode,
                stdout=result.stdout[-4000:],stderr=result.stderr[-4000:]))
            require(result.returncode==0,'submission_failure_preserved')
    else:
        require(intent(phase).exists() and g.decode(g.raw(folder/'invocation.json'))==invocation,
            'observe_exact_prior')
    deadline=time.monotonic()+300
    while not list((folder/'capture').glob('*/*/receipt.json')):
        require(time.monotonic()<deadline,'pending_observation_only')
        state=subprocess.run(['systemctl','is-active',unit+'.service'],capture_output=True,text=True,timeout=8)
        require(state.stdout.strip() in {'active','activating','deactivating'},'native_ended_no_capture')
        time.sleep(3)
    receipt,result,proof=runner.inline_capture(ROOT,folder,invocation)
    g.freeze(folder/'capture-proof.json',proof)
    outcome=dict(status='NATIVE_SUCCESS_NOT_ACCEPTANCE' if proof['native_success'] else 'NATIVE_FAILURE_PRESERVED',
        receipt=g.reference(ROOT,receipt),independent_text=result['text'] if result else None,
        signature_checked=False,automatic_retry=False,registration=False)
    g.freeze(folder/'outcome.json',outcome)
    print(json.dumps(outcome,ensure_ascii=False))

def preserved_failure(phase,error):
    if HERE!=EXPECTED:return
    try:
        g,_,_,_=helpers()
        if not intent(phase).exists():return
        folder=HERE/'native'/phase
        g.freeze(folder/('observed-failure-'+str(time.time_ns())+'.json'),dict(
            at=datetime.now(timezone.utc).isoformat(),status='NATIVE_OUTCOME_UNKNOWN_NO_PAID_RETRY',
            error=type(error).__name__+':'+str(error),intent=g.reference(ROOT,intent(phase)),
            automatic_retry=False,signature_checked=False,acceptance=False))
    except Exception:
        # The original durable intent remains the debit even if storage is full.
        return

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=('prepare','validate','run','observe'))
    p.add_argument('--phase',choices=PHASES,default='qualification')
    a=p.parse_args()
    if a.mode=='prepare':prepare()
    elif a.mode=='validate':
        *_,resource,target,request=validate(a.phase)
        print(json.dumps(dict(valid=True,target=target,paid_calls=0)))
    else:
        try:run(a.phase,a.mode=='observe')
        except BaseException as error:
            preserved_failure(a.phase,error)
            raise
