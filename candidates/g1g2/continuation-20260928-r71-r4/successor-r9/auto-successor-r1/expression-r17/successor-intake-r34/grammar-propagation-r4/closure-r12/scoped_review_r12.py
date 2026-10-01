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
EXPECTED = BASE/'grammar-propagation-r4/closure-r12'
CONTROL = ROOT/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12'
RESOURCE = CONTROL/'resource-v1.json'
UPPER = BASE/'receiver-freeze-r2/active-config.preimage.json'
UPPER_SHA = 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
PRIOR_RESOURCE = ROOT/'09_configs/research_settlement_receiver_state/resource-revisions/successor11-terminal-r7-20261001/revision.json'
PRIOR_SHA = 'ffe152ce203c9dc56c977b8a9bbf1f0c19cc7d7d45bc5f4c583290e0fc31ce8d'
HISTORY60 = HERE/'r7-history-60.actual.json'
HISTORY60_SHA = '394b576604d7b98307fd282f3241c363059a802bde3f9782d40c6a45729a1132'
CUSTODY63 = HERE/'original-63-custody.fenced.actual.json'
CUSTODY63_SHA = '6d1a81d8b8a620fde2d10f9d51d27f7318530d4e7f866a8c73490a49c8f6f65f'
LIMITS = dict(historical_debits=63, additional_calls=2, global_total=65,
    parallel=1, paid_retries=0, max_turns=24, run_seconds=240, timeout=270)
PHASES = ('qualification', 'runtime')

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
    g=module(BASE/'bounded_receiver_resource34_r2.py',
        '84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee')
    r=module(BASE/'relay-continuation-r37/research_settlement_relay_r37.py',
        '3cdd5e05e80b36623bee8263ab8714e1fcc1bcdd5ac0816a6a78a9022f2f16d1')
    runner=module(BASE/'runner-fresh-process-r36/research_settlement_runner_r36.py',
        '798245536b904c13b25ce047eaf7617093563f94bfef33d876adf0e229991c1a')
    runner.R=r
    original=g.module(ROOT,dict(path=str(g.ORIGINAL_GUARD),sha256=g.ORIGINAL_GUARD_SHA))
    return g,r,runner,original

def purpose(phase):
    return dict(run_id='closure-r12-'+phase+'-qual',
        target_path=str((HERE/phase/'manifest.json').relative_to(ROOT)),
        request_path=str((HERE/(phase+'-request.txt')).relative_to(ROOT)))

def intent(phase):
    return CONTROL/('closure-r12-'+phase+'-qual')/'native-attempts/acceptor/launch-intent.json'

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

def validate_inventory(g, prior, value, inventory):
    history={ref['path'] for ref in value['historical_intents']}
    require(len(history)==len(value['historical_intents'])==63, 'unique_history')
    require(history<=set(inventory), 'historical_debit_missing')
    retained={path:inventory[path] for path in history}
    require(value['historical_intents']==original_63(g,prior,retained), 'r7_history_continuity')
    planned={str(intent(phase).relative_to(ROOT)):phase for phase in PHASES}
    extra=set(inventory)-history
    require(not history&set(planned) and extra<=set(planned)
        and len(inventory)<=LIMITS['global_total'], 'bounded_inventory')
    require(str(intent('runtime').relative_to(ROOT)) not in extra
        or str(intent('qualification').relative_to(ROOT)) in extra, 'ordered_qualification_runtime')
    for path in extra:
        phase=planned[path]
        ref=g.reference(ROOT,ROOT/path)
        actual=g.decode(g.checked(ROOT,ref))
        require(actual==inventory[path]
            and set(actual)=={'at','unit','authorization_ref','status','resource_revision'}
            and actual['unit']=='qf-native-'+purpose(phase)['run_id']
            and actual['authorization_ref']=='manifest-sha256:'+g.reference(
                ROOT,HERE/phase/'manifest.json')['sha256']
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
    preintent_directory(HERE/'native', {'qualification','runtime'})
    preintent_directory(folder, {'request.txt','invocation.json'})
    purpose_root=CONTROL/('closure-r12-'+phase+'-qual')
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
    require(len(inventory)==63, 'all_63_debits_preserved')
    prior_ref=g.reference(ROOT,PRIOR_RESOURCE)
    require(prior_ref['sha256']==PRIOR_SHA, 'old_revision_preserved')
    prior=g.decode(g.checked(ROOT,prior_ref))
    require(prior['limits']['global_total']==63, 'prior_spent_cap')
    history=original_63(g,prior,inventory)
    now=datetime.now(timezone.utc)
    expires=min(now+timedelta(hours=4),datetime.fromisoformat(upper['expires_at']))
    require(now<expires, 'finite_delegation')
    require(CONTROL.stat().st_mode&0o777==0o700, 'protected_control')
    value=dict(schema_version='same_mission_delta_review_resource_v2',mission=g.MISSION,
        created_at=now.isoformat(),expires_at=expires.isoformat(),owner_source=g.OWNER_REF,
        upper_config=upper_ref,limits=LIMITS,prior_prepared_resource=prior_ref,
        historical_intents=history,
        purposes={phase:purpose(phase) for phase in PHASES},
        runtime=g.reference(ROOT,Path(__file__).resolve()),
        quantity_basis='MAIN_SELECTED_BOUNDED_ENGINEERING_WITHIN_CONTINUING_DELEGATION_NOT_OWNER_LITERAL',
        native_sandbox_unchanged=True,historical_charges_retained=True,
        automatic_retry=False,economic_allocation=False,refund=False,refill=False)
    g.freeze(RESOURCE,value)
    g.freeze(HERE/'resource-readback.json',value)
    print(json.dumps(dict(resource=g.reference(ROOT,RESOURCE),paid_calls=0,limits=LIMITS)))

def validate(phase, observe=False):
    g,r,runner,old=helpers()
    value=g.decode(g.raw(RESOURCE))
    require(value['schema_version']=='same_mission_delta_review_resource_v2'
        and value['mission']==g.MISSION and value['limits']==LIMITS
        and value['runtime']==g.reference(ROOT,Path(__file__).resolve())
        and value['purposes']=={p:purpose(p) for p in PHASES}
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
    now=datetime.now(timezone.utc)
    created,expires=map(datetime.fromisoformat,(value['created_at'],value['expires_at']))
    require(created<=now and created<expires<=created+timedelta(hours=4)
        and expires<=datetime.fromisoformat(upper['expires_at'])
        and (observe or now<expires), 'finite_time')
    inventory=old.inventory(ROOT)
    validate_inventory(g,prior,value,inventory)
    target=g.reference(ROOT,HERE/phase/'manifest.json')
    manifest=g.decode(g.checked(ROOT,target))
    require(manifest['registry_role']=='CURRENT_FROZEN_DELIVERY'
        and manifest['scoped_review_resource']==value
        and manifest['scoped_review_resource_reference']==g.reference(ROOT,RESOURCE)
        and manifest['scope']=='EXACT_POST_REGISTRATION_TERMINAL_ONLY'
        and manifest['source24_changed'] is False
        and manifest['candidate_sources']=={'receiver_terminal_r12':manifest['receiver_terminal_r12']['candidate']},
        'actual_frozen_scope')
    rows=manifest['files']
    require(0<len(rows)<=96 and len({x['path'] for x in rows})==len(rows), 'bounded_files')
    for row in rows:
        body=g.checked(ROOT,{k:row[k] for k in ('path','sha256')})
        require(type(row['bytes']) is int and row['bytes']==len(body), 'file_bytes')
    if phase=='runtime':
        require(intent('qualification').exists(), 'real_prior_review_intent')
        qualification_ref=g.reference(ROOT,HERE/'qualification'/'manifest.json')
        require(manifest['qualification_manifest']==qualification_ref,'same_qualified_target')
        actor_ref=manifest['qualification_acceptance']
        require(actor_ref==g.reference(ROOT,HERE/'qualification'/'accepted'/'actor-receipt.json'),
            'owned_actual_qualified_actor')
        actor=g.decode(g.checked(ROOT,actor_ref))
        require(set(actor)=={'schema_version','signature','registry_readback'}
            and actor['schema_version']=='research_supply_migration_acceptance_v1','actor_contract')
        factory=module(BASE/'installed_sources34.py',
            'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
        identity=module(ROOT/factory.ORIGINAL_IDENTITY,factory.ORIGINAL_IDENTITY_SHA)
        h,reader=identity.original(ROOT)
        registry=identity.authority_registry(ROOT,{'original_source_pins':factory.ORIGINAL_AUTHORITY})
        signature,event_raw=reader._accepted(h,registry,ROOT,HERE/'qualification'/'manifest.json')
        require(signature==actor['signature']
            and h.decode(event_raw)==g.decode(g.checked(ROOT,actor['registry_readback'])),
            'genuine_prior_signature_and_consumption')
        consumption=g.decode(g.raw(HERE/'native'/'qualification'/'consumption.json'))
        require(consumption['actor_receipt']==actor_ref and consumption['manifest']==qualification_ref
            and consumption['resource']==g.reference(ROOT,RESOURCE),'real_prior_native_consumption')
        g.checked(ROOT,consumption['native_capture'])
        qualified=g.decode(g.checked(ROOT,qualification_ref))
        for key in ('receiver_terminal_r12','consumer_migration_scope','consumer_owner_scope',
            'candidate_sources','scoped_review_resource','scoped_review_resource_reference'):
            require(manifest[key]==qualified[key],'unchanged_qualified_delta:'+key)
    request=g.reference(ROOT,HERE/(phase+'-request.txt'))
    require(all(any({k:x[k] for k in ('path','sha256')}==ref for x in rows)
        for ref in (request,value['runtime'])), 'request_and_driver_bound')
    require((ROOT/'09_configs/research_settlement_receiver_state/.native-call-reservations.lock').is_file(),
        'original_reservation_fence')
    capacity=(ROOT.stat().st_dev, __import__('os').statvfs(ROOT))
    require(capacity[1].f_bavail*capacity[1].f_frsize>=4294967296, 'recovery_floor')
    return g,r,runner,value,target,request

def run(phase, observe=False):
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
            g.quiet({'purposes':{'acceptor':{'wrapper_unit':'qf-closure-r12-review.service'}}},'acceptor')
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
