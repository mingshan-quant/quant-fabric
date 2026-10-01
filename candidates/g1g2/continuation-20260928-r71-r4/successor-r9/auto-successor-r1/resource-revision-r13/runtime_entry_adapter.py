"""Runtime-only transport adapter; retains the exact existing R13 debit window."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
PARENT_PIN='782dd04e6f382e3051867bb67ad37ece6704ca6656b3ef0255246d305ce37817'
REVISION_PIN='78d6c511f4e6c6950a441eb182d6d8fcfe0be8930ab105931c78799294e0b22a'


def require(ok,reason):
    if not ok:raise ValueError('runtime_entry_adapter:'+reason)


def parent_module():
    path=HERE/'native_resource_extension.py'
    require(hashlib.sha256(path.read_bytes()).hexdigest()==PARENT_PIN,'unchanged_resource_parent')
    spec=importlib.util.spec_from_file_location('original_r13_resource',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def latest_acceptance(x,envelope,sig):
    row=json.loads(x.checked(x.ROOT/envelope['registry_readback']['path'],envelope['registry_readback']['sha256']))
    state=json.loads(x.checked(x.ROOT/'14_ledgers/canonical_delivery_registry_state.json'))
    rows=[r for r in state['deliveries'] if r.get('manifest_path')==sig['manifest_path']]
    require(rows==[row],'current_registry_identity')
    matched=[];latest=None
    ledger=x.ROOT/'14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve()==ledger and ledger.is_file(),'physical_ledger')
    with ledger.open('rb') as stream:
        while True:
            raw=stream.readline(16777217)
            require(len(raw)<=16777216 and stream.tell()<=268435456,'ledger_bound')
            if not raw:break
            if not raw.strip():continue
            event=json.loads(raw)
            if event.get('manifest_path')==sig['manifest_path']:latest=event
            if event.get('event_id')==row['event_id']:matched.append(event)
    require(matched==[row] and latest==row,'exact_latest_event')
    selected=x.ROOT/envelope['signature']['path']
    candidates=list(selected.parent.glob(sig['delivery_identity']+'.*.json'))
    require(selected in candidates and len(candidates)<=64,'signature_inventory')
    for path in candidates:
        if path!=selected:
            other=json.loads(x.checked(path))
            require(datetime.fromisoformat(other['reviewed_at'])<datetime.fromisoformat(sig['reviewed_at']),
                'newer_or_ambiguous_signature')


def deployed_binding(x,observe=False):
    x.checked(x.REVISION,REVISION_PIN)
    revision=json.loads(x.checked(x.REVISION))
    x.validate_revision(x.ROOT,revision,datetime.now(timezone.utc),allow_expired=observe)
    folder=x.MANIFEST.parent
    deployed_raw=x.checked(folder/'deployment.json')
    deployed=json.loads(deployed_raw)
    require(deployed.get('status')=='DEPLOYED_HEALTHY_PENDING_BOUND_RUNTIME_ACCEPTANCE'
        and deployed.get('manifest_sha256')==x.MANIFEST_PIN,'successful_bound_deployment')
    scope=json.loads(x.checked(folder/'consumer_migration_scope.json',x.SCOPE_PIN))
    for name,pin in scope['replacement_source_pins'].items():
        x.checked(x.ROOT/'10_scripts'/name,pin)
    manifest=json.loads(x.checked(x.MANIFEST,x.MANIFEST_PIN))
    for row in manifest['files']:
        x.checked(x.ROOT/row['path'],row['sha256'])
    migration=json.loads(x.checked(x.ROOT/deployed['migration']['path'],deployed['migration']['sha256']))
    require(migration['scope']==scope,'actual_migration_scope')
    pointer_path=x.ROOT/'09_configs/research_programs_v1.json'
    pointer_raw=x.checked(pointer_path)
    pointer=json.loads(pointer_raw).get('development_supply') or {}
    require(pointer.get('enabled') is True and pointer.get('consumer_migration')==deployed['migration']
        and {k:pointer.get(k) for k in ('path','sha256')}==scope['policy'],'active_development_pointer')
    accepted=migration['acceptance']
    envelope=json.loads(x.checked(x.ROOT/accepted['path'],accepted['sha256']))
    sys.path.insert(0,str(x.ROOT/'10_scripts'))
    verifier_path=x.ROOT/'10_scripts/research_supply_migration.py'
    spec=importlib.util.spec_from_loader('qualified_deployed_migration_verifier',loader=None)
    verifier=importlib.util.module_from_spec(spec);verifier.__file__=str(verifier_path)
    exec(compile(x.checked(verifier_path,scope['replacement_source_pins'][verifier_path.name]),
        str(verifier_path),'exec'),verifier.__dict__)
    # This accepted live verifier retains original HMAC/Root/latest Registry gates
    # without requiring the deliberately replaced 17-file implementation epoch.
    verifier.signed_receipt(x.ROOT,accepted,scope)
    signature=envelope['signature']
    sig=json.loads(x.checked(x.ROOT/signature['path'],signature['sha256']))
    latest_acceptance(x,envelope,sig)
    identity=sig['delivery_identity']
    require(len(identity)==64 and all(c in '0123456789abcdef' for c in identity),'signature_identity')
    protected=[str(x.ROOT/accepted['path']),str(x.ROOT/signature['path'])]
    pins=[{'path':str(pointer_path.relative_to(x.ROOT)),'sha256':hashlib.sha256(pointer_raw).hexdigest()},
        {'path':str((folder/'deployment.json').relative_to(x.ROOT)),'sha256':hashlib.sha256(deployed_raw).hexdigest()},
        deployed['migration'],accepted,signature,
        {'path':str((folder/'consumer_migration_scope.json').relative_to(x.ROOT)),'sha256':x.SCOPE_PIN},
        {'path':str(verifier_path.relative_to(x.ROOT)),'sha256':scope['replacement_source_pins'][verifier_path.name]},
        *({'path':r['path'],'sha256':r['sha256']} for r in manifest['files'])]
    for key in ('initial_material','material_reopen'):
        ref=pointer.get(key)
        require(isinstance(ref,dict) and set(ref)=={'path','sha256'},'active_material_reference:'+key)
        x.checked(x.ROOT/ref['path'],ref['sha256']);pins.append(ref)
    for label in ('p0','p1','p2'):
        snapshot=x.ROOT/'15_hub_acceptance/review_snapshots'/(identity+'.'+label+'.json')
        x.checked(snapshot,sig[label+'_snapshot_sha256'])
        pins.append({'path':str(snapshot.relative_to(x.ROOT)),'sha256':sig[label+'_snapshot_sha256']})
        protected.append(str(snapshot))
    config=x.ROOT/'09_configs/research_settlement_receiver.json'
    x.checked(config,deployed['receiver_config_sha256'])
    pins.append({'path':str(config.relative_to(x.ROOT)),'sha256':deployed['receiver_config_sha256']})
    return revision,protected,pins


def main(observe=False):
    x=parent_module();phase='runtime';run_id=x.RUNS[phase]
    control=x.EVENT/'repairs'/run_id.removesuffix('-qual')
    intent=control/'native-attempts/acceptor/launch-intent.json'
    require(intent.exists() if observe else not intent.exists(),
        'observe_requires_existing_intent' if observe else 'existing_intent_observe_original_not_relaunch')
    revision,protected,pins=deployed_binding(x,observe)
    runner,_=x.load_runner()
    request=x.checked(HERE/'request-runtime.txt').decode()
    require(len(request.encode())<=24000,'request_transport')
    template=json.loads(x.checked(HERE/'native-invocation.json'))
    template['args'].insert(template['args'].index('/usr/bin/env'),
        '--property=ReadOnlyPaths='+' '.join(protected))
    template_path=HERE/'runtime-native-invocation.json'
    runner.R.freeze(template_path,template)
    template_ref=x.reference(template_path)
    pins.extend((x.reference(Path(__file__).resolve()),template_ref))
    def cas():
        for ref in pins:x.checked(x.ROOT/ref['path'],ref['sha256'])
        deployed_binding(x,observe)
    original_window=runner.check_native_window
    def window(directory):
        original_window(directory);cas()
        x.validate_revision(x.ROOT,revision,datetime.now(timezone.utc),allow_expired=observe)
    def reserve(root,directory,path,value):
        with runner.R.locked(x.STATE/'.native-call-reservations.lock'):
            cas()
            _,inventory=x.validate_revision(root,revision,datetime.now(timezone.utc),allow_expired=observe)
            require(path==intent and directory==control and value['unit']=='qf-native-'+run_id,
                'same_planned_runtime_identity')
            require(value['authorization_ref']=='manifest-sha256:'+x.MANIFEST_PIN,
                'same_frozen_subject')
            if path.exists():
                require(observe,'no_relaunch')
                old=json.loads(x.checked(path))
                require(all(old.get(k)==value.get(k) for k in ('unit','authorization_ref','status'))
                    and old.get('resource_revision')==x.reference(x.REVISION),'existing_native_intent_identity')
                return False
            require(not observe,'observe_cannot_reserve')
            x.require_quiet(phase)
            require(len(inventory)==12,'exact_twelve_prior_debits')
            runner.R.freeze(control/'provider-availability-before-call.json',x.availability())
            runner.R.freeze(path,dict(value,resource_revision=x.reference(x.REVISION)))
            return True
    runner.check_native_window=window;runner.reserve_native=reserve
    report=x.BASE/'independent-runtime-review-r13'
    report.mkdir(parents=True,exist_ok=True)
    with runner.R.locked(x.STATE/'.lock'):
        cas();x.require_quiet(phase,observe=observe);runner.protected(x.ROOT,control)
        config=x.checked(HERE/'baseline-config.json',x.CONFIG_PIN)
        runner.R.freeze(control/'config.json',config)
        received=dict(config_sha256=runner.R.sha(config),resource_revision=x.reference(x.REVISION),
            request=x.reference(HERE/'request-runtime.txt'),manifest=x.reference(x.MANIFEST),
            builder_initiated_engineering_review=True,automatic_research_successor_proof=False,
            transport_adapter=x.reference(Path(__file__).resolve()),
            qualified_live_validator=x.reference(x.ROOT/'10_scripts/research_supply_migration.py'),
            new_budget=False,original_purpose_preserved=True)
        runner.R.freeze(control/'received.json',received)
        runner.R.freeze(report/'resource-binding.json',received)
        runner.R.freeze(HERE/'runtime-entry-repair.json',received)
        try:
            receipt,final=runner.native(x.ROOT,report,template_ref,request,
                'manifest-sha256:'+x.MANIFEST_PIN,run_id,max_turns=48,control_dir=control)
            result=dict(status='NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE',receipt=x.reference(receipt),
                native_final=final,resource_revision=x.reference(x.REVISION))
        except Exception as exc:
            result=dict(status=getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),
                error=type(exc).__name__+':'+str(exc)[:1500],paid_retry=False,qualification_acceptance=False)
        runner.R.freeze(control/('entry-observation-'+str(time.time_ns())+'.json'),result)
        print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main('--observe' in sys.argv[1:])
