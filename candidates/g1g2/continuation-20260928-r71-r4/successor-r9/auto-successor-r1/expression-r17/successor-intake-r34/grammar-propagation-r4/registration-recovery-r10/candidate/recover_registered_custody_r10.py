"""Owned post-registration custody proof. Not accepted receiver code or a retry."""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
BASE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1')
INTAKE = BASE/'expression-r17/successor-intake-r34'
R4 = INTAKE/'grammar-propagation-r4'
FREEZE = R4/'future-receiver-r7/freeze/successor11-terminal-r7-20261001'
HERE = Path(__file__).resolve().parent
EXPECTED = ROOT/R4/'registration-recovery-r10/candidate'
EVENT = 'a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be'
CONTROL = Path('09_configs/research_settlement_receiver_state')/EVENT
REPORT = FREEZE/'reports'/EVENT
ENGINEERING_PIN = '8fe5e454a36ffc50910c92951ef0d2f21fc5a6f69236d37285b6de8a259bf94b'
CHILD_PIN = '8f85c95fd17c0a0c1e3ef4ffb3b5a56a104b7d794d296e69e0ae0475f93b7f1b'
SIGNATURE = Path('15_hub_acceptance/ef521cb316e7adb6a69f50b6ceec2c3e7339afff8ae3ba5f8ca09f6fe99469cd.2c89c121203243a2add2a90c3f1f47fe.json')
SIGNATURE_PIN = '4db5dce7decd09115c7c3eced54e6c4d2bc7585d407ca09414fb94f867d222ad'
ACCEPTED_EVENT = '95519dbd620d9eee4d01eecf8bd69adcc03ed6542336485fd868a1eb7c876015'
LIVE = '09_configs/research_programs_v1.json'
BEFORE = '73a0e4ab021738835c11ae34bffcd4cd729fd2e93cb5cead110e4862fd233ad4'
AFTER = '6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf'
POLICY = Path('11_packages/research_supply/economic-loop-c01-finite-governed-successor-12')
POLICY_PIN = 'cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c'
ADAPTER = INTAKE/'qualification_adapter34.py'
ADAPTER_PIN = 'cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a'


def require(ok, why):
    if not ok:
        raise ValueError('registration_recovery_r10:'+why)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def unique(pairs):
        result = {}
        for key,value in pairs:
            require(key not in result,'duplicate_key')
            result[key]=value
        return result
    return json.loads(raw,object_pairs_hook=unique,
        parse_constant=lambda _:require(False,'nonfinite'))


def raw(root, relative, pin=None):
    relative=Path(relative)
    require(not relative.is_absolute() and '..' not in relative.parts,'relative_scope')
    path=root/relative
    require(path.resolve()==path and path.is_file(),'physical_file')
    with path.open('rb') as stream:
        body=stream.read(2097153)
    require(len(body)<=2097152 and (pin is None or digest(body)==pin),'exact_bytes')
    return body


def reference(root, relative):
    return dict(path=str(relative),sha256=digest(raw(root,relative)))


def checked(root, ref):
    require(type(ref) is dict and set(ref)=={'path','sha256'},'reference_contract')
    return raw(root,ref['path'],ref['sha256'])


def module(root, path, pin):
    body=raw(root,path,pin)
    value=types.ModuleType('_r10_original_'+path.stem)
    value.__file__=str(root/path)
    exec(compile(body,value.__file__,'exec',dont_inherit=True),value.__dict__)
    return value


def original_authority(root):
    # Original adapter installs and authenticates the current Source24 once in
    # this fresh interpreter. No guard modification and no register/sign call.
    adapter=module(root,ADAPTER,ADAPTER_PIN)
    engineering=root/FREEZE/'manifest.json'
    raw(root,FREEZE/'manifest.json',ENGINEERING_PIN)
    runtime=adapter._runtime(root,engineering)
    h,p,f,r,pins,context=runtime
    child=root/REPORT/'qualification/manifest.json'
    raw(root,REPORT/'qualification/manifest.json',CHILD_PIN)
    sig,event=adapter._accepted(h,r,root,child,root/SIGNATURE,ACCEPTED_EVENT)
    require(sig==dict(path=str(SIGNATURE),sha256=SIGNATURE_PIN),'exact_H63_signature')
    require(h.decode(event)['event_id']==ACCEPTED_EVENT,'exact_H63_latest_event')
    return adapter,runtime,sig,event


def transition_proof(plan, result, current, before, registration_intent):
    require(type(plan) is dict and digest(plan['registry_before'].encode())==BEFORE
        and plan['registry_before'].encode()==before,'F_before_matches_signed_snapshot')
    require(digest(plan['registry_after'].encode())==AFTER
        and current==plan['registry_after'].encode(),'no_later_registry_writer')
    old,new=decode(before),decode(current)
    old_pointer=old.get('development_supply',{})
    require(old_pointer.get('enabled') is True and old_pointer.get('sha256')==
        '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863'
        and old_pointer.get('path')=='11_packages/research_supply/economic-loop-c01-finite-governed-successor-11/policy.json',
        'exact_predecessor11')
    expected=dict(old,development_supply=dict(enabled=True,**plan['policy_reference'],
        initial_material=plan['initial_material_reference']))
    require(new==expected,'sole_original_F_pointer_transition')
    require(plan['policy_reference']==dict(path=str(POLICY/'policy.json'),sha256=POLICY_PIN)
        and plan['policy']['policy_id']=='economic-loop-c01-finite-governed-successor-12',
        'exact_actual_policy12')
    require(result['status']=='REGISTERED_READ_BACK_NOT_ACCEPTANCE'
        and result['policy']==plan['policy_reference']
        and result['initial_material']==plan['initial_material_reference']
        and result['acceptance'] is False and result['economic_evidence'] is False,
        'original_readback_not_acceptance')
    require(registration_intent['event_id']==EVENT
        and registration_intent['manifest']==dict(path=str(REPORT/'qualification/manifest.json'),sha256=CHILD_PIN)
        and registration_intent['signature']==dict(path=str(SIGNATURE),sha256=SIGNATURE_PIN)
        and registration_intent['registry_event_id']==ACCEPTED_EVENT
        and registration_intent['adapter']==dict(path=str(ADAPTER),sha256=ADAPTER_PIN),
        'original_receiver_registration_intent')


def immutable_graph(root, values, before_ref):
    # This is a separate proof contract, NOT an override of guard.checked().
    # Every signed ref is still exact, except the single named live location
    # whose old bytes must equal F's authenticated before-image.
    refs={}
    def visit(value,depth=0):
        require(depth<=32,'graph_depth')
        if type(value) is dict:
            if 'path' in value and 'sha256' in value:
                require(type(value['path']) is str and type(value['sha256']) is str,'typed_ref')
                path,pin=value['path'],value['sha256']
                require(path not in refs or refs[path]==pin,'conflicting_signed_ref')
                refs[path]=pin
                require(len(refs)<=512,'graph_bound')
            for item in value.values():visit(item,depth+1)
        elif type(value) is list:
            require(len(value)<=512,'list_bound')
            for item in value:visit(item,depth+1)
    for value in values:visit(value)
    require(refs.get(LIVE)==BEFORE and before_ref['path']!=LIVE
        and before_ref['sha256']==BEFORE,'single_declared_live_history')
    checked(root,before_ref)
    proof=[]
    for path,pin in sorted(refs.items()):
        if path==LIVE:
            proof.append(dict(path=path,sha256=pin,
                semantics='HISTORICAL_F_REGISTRATION_PREIMAGE',immutable_snapshot=before_ref))
        else:
            body=raw(root,path,pin)
            proof.append(dict(path=path,sha256=pin,bytes=len(body),semantics='IMMUTABLE_EXACT'))
    return proof


def phase_custody(root, config):
    base=CONTROL/'fresh-phases/adapter-register'
    require([p.name for p in sorted((root/base).iterdir())]==['attempt-1'],
        'single_original_register_phase')
    attempt=base/'attempt-1'
    request_raw=raw(root,attempt/'request.json')
    request=decode(request_raw)
    expected=dict(schema_version='runner_fresh_phase36_v1',root=str(root),
        directory=str(root/CONTROL),report=str(root/REPORT),operation='adapter-register',
        config=reference(root,CONTROL/'config.json'),event=reference(root,CONTROL/'event.json'),
        runner=config['runner'],relay=config['relay'],epoch=config['receiving_epoch'],
        provenance=reference(root,CONTROL/'provenance.json'),
        registration_intent=reference(root,CONTROL/'registration-intent.json'))
    require(request==expected,'original_phase_payload')
    exit_value=decode(raw(root,attempt/'exit.json'))
    require(type(exit_value.get('returncode')) is int and exit_value['returncode']==0
        and exit_value.get('timed_out') is False
        and exit_value.get('error') is None and exit_value.get('no_automatic_retry') is True,
        'original_child_success_exit')
    for name in ('stdout','stderr'):
        require(exit_value[name]==reference(root,attempt/(name+'.raw')),'original_stream_identity')
        checked(root,exit_value[name])
    result=decode(raw(root,attempt/'result.json'))
    require(set(result)=={'operation','request_sha256','result'}
        and result['operation']=='adapter-register'
        and result['request_sha256']==digest(request_raw),'original_phase_result_binding')
    return result['result'],[reference(root,attempt/name) for name in
        ('request.json','result.json','exit.json','stdout.raw','stderr.raw')]


@contextmanager
def fences(root):
    paths=[Path('/run/lock/quant-fabric-research-observer.lock'),
        root/'14_ledgers/.research_development_supply.lock',
        root/'14_ledgers/.research_program_admission.lock',
        root/'09_configs/research_settlement_receiver_state/.lock',
        root/'09_configs/research_settlement_receiver_state/.native-call-reservations.lock']
    with ExitStack() as stack:
        for path in paths:
            require(path.resolve()==path and path.is_file(),'existing_fence')
            stream=stack.enter_context(path.open('rb'))
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def inspect(root, unknown_ref):
    adapter,runtime,sig,event_raw=original_authority(root)
    h,p,f,r,pins,context=runtime
    engineering=decode(raw(root,FREEZE/'manifest.json',ENGINEERING_PIN))
    main_ref=engineering['main_freeze_input']
    main=decode(checked(root,main_ref))
    before_ref=reference(root,R4/'registration-recovery-r10/candidate/original-registry.preimage.json')
    require(before_ref['sha256']==BEFORE,'immutable_original_preimage')
    config=decode(raw(root,CONTROL/'config.json'))
    event=decode(raw(root,CONTROL/'event.json'))
    require(event['event_id']==EVENT and config['receiving_epoch']==main['epoch'],'original_receiver_event')
    require(config['operating_resource_guard']==main['guard']
        and config['operating_resource_revision']['path'].endswith('/successor11-terminal-r7-20261001/revision.json'),
        'unchanged_receiver_guard_revision')
    revision=decode(checked(root,config['operating_resource_revision']))
    require(revision['manifest']==reference(root,FREEZE/'manifest.json'),'original_revision_target')
    require(revision['limits']==dict(historical_debits=60,additional_calls=3,global_total=63,
        parallel=1,paid_retries=0),'original_spent63_no_new_quota')
    registration_intent=decode(raw(root,CONTROL/'registration-intent.json'))
    require(registration_intent['manifest']['sha256']==CHILD_PIN,'exact_original_child')
    checked(root,registration_intent['independent_final'])
    independent=decode(checked(root,registration_intent['independent_final']))
    require(independent==dict(signature_path=str(root/SIGNATURE),registry_event_id=ACCEPTED_EVENT),
        'genuine_original_final_custody')
    child=decode(checked(root,registration_intent['manifest']))
    require(child['inputs']['engineering_manifest']==reference(root,FREEZE/'manifest.json')
        and child['active_root_sha256']==r.root_sha256(),'same_Root_H61_H63')
    scope,files,reuse,_=adapter._validate(root,root/child['inputs']['packed']['path'],
        root/FREEZE/'manifest.json',runtime)
    require(child['qualification_bindings']==scope and child['files']==files
        and child['engineering_reuse']==reuse and child['scope']==adapter.SCOPE,'original_H63_body_reconstruction')
    plan=decode(raw(root,POLICY/'registration-intent.json'))
    require(plan['bindings']['decision']==scope['decision']
        and plan['bindings']['receiving']==scope['receiving'],'same_original_finite_bindings')
    native,limits=f.validate_plan(root,plan,live=False)
    f.durable_inputs(root,plan,native,limits)
    receipt=f.receipt_for(plan)
    require(decode(raw(root,POLICY/'publication.json'))==receipt,'original_F_publication')
    registered=REPORT/'qualification/registration/registered-receipt.json'
    require(decode(raw(root,registered))==receipt,'original_adapter_success_readback')
    phase_result,phase_refs=phase_custody(root,config)
    require({k:v for k,v in phase_result.items() if k not in {'replay','registry_mutated'}}==receipt,
        'phase_equals_original_F_receipt')
    current=raw(root,LIVE)
    transition_proof(plan,receipt,current,checked(root,before_ref),registration_intent)
    graph=immutable_graph(root,[engineering,main],before_ref)
    require(Path(unknown_ref['path']).parent==CONTROL
        and Path(unknown_ref['path']).name.startswith('observation-')
        and Path(unknown_ref['path']).suffix=='.json','original_unknown_namespace')
    unknown=decode(checked(root,unknown_ref))
    require(unknown.get('status')=='REGISTRATION_OUTCOME_UNKNOWN'
        and unknown.get('no_paid_retry') is True and unknown.get('outcome')=='NOT_ESTABLISHED'
        and unknown.get('error')=='RecoveryPending:ValueError:receiver_resource34:reference_hash',
        'preserve_exact_original_unknown')
    guard=module(root,Path(config['operating_resource_guard']['path']),
        config['operating_resource_guard']['sha256'])
    oldguard=guard.module(root,dict(path=str(guard.ORIGINAL_GUARD),sha256=guard.ORIGINAL_GUARD_SHA))
    inventory=guard.epoch_inventory(root,revision,config['operating_resource_revision'],oldguard)
    require(len(inventory)==63,'no_new_intent_or_refund')
    intent_refs=[reference(root,Path(name)) for name in sorted(inventory)]
    # Source, Root, signatures, current registry and spent claims are read back
    # again before returning. No call to F.register, even its replay branch.
    p.recheck_source_binding(root,context['proof'])
    require(adapter._accepted(h,r,root,root/REPORT/'qualification/manifest.json',
        root/SIGNATURE,ACCEPTED_EVENT)==(sig,event_raw),'acceptance_changed')
    require(raw(root,LIVE)==current,'later_registry_writer')
    for row in graph:
        if row['path']!=LIVE:raw(root,row['path'],row['sha256'])
    require(oldguard.inventory(root)==inventory,'intent_inventory_changed')
    completion=dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER',event_id=EVENT,
        registration=reference(root,registered),
        next_consumer='observer_candidate_bridge -> existing Worker API/lease/result',
        economic_result=False,autonomous_research_execution_proven=False)
    return dict(schema_version='post_registration_custody_recovery_r10_v1',
        status='ORIGINAL_REGISTRATION_PROVEN_RECEIVER_INTEGRATION_UNQUALIFIED',
        original_unknown=unknown_ref,engineering_manifest=reference(root,FREEZE/'manifest.json'),
        child_manifest=registration_intent['manifest'],signature=sig,registry_event_id=ACCEPTED_EVENT,
        registry_transition=dict(path=LIVE,before=before_ref,after_sha256=digest(current),
            registration_plan=reference(root,POLICY/'registration-intent.json')),
        original_phase=phase_refs,immutable_proof=graph,retained_native_intents=intent_refs,
        completion_candidate=completion,live_receiver_completion_written=False,
        original_guard_unchanged=True,source24_unchanged=True,new_allocation=False,
        paid_calls=0,registration_calls=0,refund=False,resource_grant=False,
        runtime_receiver_qualified=False,services_changed=False)


def observe_policy12(root):
    # No receiver finishing, fences, observer invocation, planning or dispatch.
    # This is original readonly canonical history, not new research admission.
    _,runtime,_,_=original_authority(root)
    h,p,f,r,_,context=runtime
    policy=decode(raw(root,POLICY/'policy.json',POLICY_PIN))
    f.verify_policy(root,policy,{},for_admission=False)
    import research_development_supply as supply
    before=raw(root,LIVE)
    pointer=decode(before)['development_supply']
    require({k:pointer[k] for k in ('path','sha256')}==dict(
        path=str(POLICY/'policy.json'),sha256=POLICY_PIN),'current_policy12')
    rounds=supply.rounds_at(root,policy)
    require(len(rounds)<=policy['budget']['max_proposals'],'original_proposal_cap')
    observations=[]
    for row in rounds:
        request=row['request']
        history=supply.canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
        supply.authenticate_archival_request(policy,request,history)
        received=supply.received_proposal(root,request,history)
        directory=row['directory']
        observations.append(dict(sequence=row['sequence'],task_id=request['task']['task_id'],
            request=reference(root,(directory/'request.json').relative_to(root)),
            latest_canonical_status=(history['tasks'][-1].get('status') if history['tasks'] else None),
            custody_status=received['status'],source_reference=received.get('reference'),
            decision=(reference(root,(directory/'decision.json').relative_to(root))
                if (directory/'decision.json').is_file() else None)))
    p.recheck_source_binding(root,context['proof'])
    require(raw(root,LIVE)==before,'registry_changed_during_readonly_observation')
    return dict(status='POLICY12_ORIGINAL_CANONICAL_READONLY_OBSERVATION',rounds=observations,
        registered_policy=reference(root,POLICY/'policy.json'),budget=policy['budget'],
        paid_calls=0,dispatch=False,services_changed=False,finishing_performed=False)


def append_owned(value):
    require(HERE==EXPECTED and HERE.resolve()==HERE,'own_receipt_namespace')
    path=HERE/'recovery-readback.json'
    require(not os.path.lexists(path),'no_owned_receipt_reentry')
    body=(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(),0o600);stream.write(body);stream.flush();os.fsync(stream.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


if __name__=='__main__':
    require(sys.platform=='linux' and HERE==EXPECTED,'Main_actual_only')
    parser=argparse.ArgumentParser()
    parser.add_argument('--unknown-path')
    parser.add_argument('--unknown-sha256')
    parser.add_argument('--observe-policy12',action='store_true')
    parser.add_argument('--append-owned-receipt',action='store_true')
    args=parser.parse_args()
    if args.observe_policy12:
        require(not args.unknown_path and not args.unknown_sha256 and not args.append_owned_receipt,
            'readonly_observation_only')
        value=observe_policy12(ROOT)
    else:
        require(args.unknown_path is not None and args.unknown_sha256 is not None,'explicit_original_unknown')
        with fences(ROOT):
            value=inspect(ROOT,dict(path=args.unknown_path,sha256=args.unknown_sha256))
            if args.append_owned_receipt:append_owned(value)
    print(json.dumps(value,sort_keys=True))
