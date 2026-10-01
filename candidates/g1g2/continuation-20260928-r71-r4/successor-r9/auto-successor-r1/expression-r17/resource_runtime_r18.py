"""Two scoped native reviews under the continuing delegation; old debits remain.

No signer, economic allocator, trading, provider fallback or automatic retry.
Uses the immutable original native transport and its permission sandbox.
"""
from datetime import datetime, timezone, timedelta
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OLD=BASE/'expression-r17'
HERE=OLD/'rollout-r18'
RESOURCE=HERE/'review/resource.json'
STATE=ROOT/'09_configs/research_settlement_receiver_state'
CONFIG_PIN='a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
GUARD_PIN='b0d68e61cc504158039bdfa64774ffbabc026f3e86bfcb75cea0f502f07fbf50'
ENTRY_PIN='a904b5a31e71ff9894f3d0ec1082e7f35f62130e30ee47445cca41f3fa30379e'
RECEIVED_PIN='ab56a92d66c35e66808354ee2f128efe67753033047b71358c0aa45a59257156'

def require(ok, reason):
    if not ok: raise ValueError('r17_resource:'+reason)

def raw(path, limit=2097152):
    require(path.resolve()==path and path.is_file() and path.stat().st_size<=limit, 'bounded_physical_file')
    return path.read_bytes()

def sha(data): return hashlib.sha256(data).hexdigest()
def enc(value): return (json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+'\n').encode()
def ref(path): return dict(path=str(path.relative_to(ROOT)),sha256=sha(raw(path)))
def checked(reference):
    require(set(reference)=={'path','sha256'} and not Path(reference['path']).is_absolute()
            and '..' not in Path(reference['path']).parts, 'reference')
    data=raw(ROOT/reference['path']);require(sha(data)==reference['sha256'], 'reference_identity')
    return data
def freeze(path, value):
    data=value if isinstance(value,bytes) else enc(value)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists(): require(raw(path)==data,'immutable_conflict:'+str(path))
    else:
        with path.open('xb') as stream: stream.write(data);stream.flush();os.fsync(stream.fileno())

def retained():
    # This is the accepted immutable entry, not a rewritten native launcher.
    path=BASE/'choices-compat-r16/operating_entry.py'
    source=raw(path);require(sha(source)==ENTRY_PIN,'accepted_entry_pin')
    entry=types.ModuleType('r17_retained_operating_entry');entry.__file__=str(path)
    exec(compile(source,str(path),'exec',dont_inherit=True),entry.__dict__)
    guard=entry.module(BASE/'choices-compat-r16/operating_resource.py',GUARD_PIN,'r17_parent_resource')
    return entry,guard

def prepare():
    entry,guard=retained()
    baseline=ROOT/'09_configs/research_settlement_receiver.json'
    require(sha(raw(baseline))==CONFIG_PIN,'receiver_config_drift')
    source=OLD/'evidence/RECEIVED.txt'
    require(sha(raw(source))==RECEIVED_PIN,'actual_received_source')
    before=json.loads(raw(baseline))
    parent_ref=before['operating_resource_revision']
    previous=entry.module(OLD/'resource_runtime.py',
        '25a2aef9a0ebcddb034c6e034b9950f6f56f28500126d63e827ce67352a10f30',
        'r18_previous_scoped_resource')
    _,_,prior,inventory=previous.validate(ref(OLD/'review/manifest.json'),observe=True)
    history=list(json.loads(checked(prior['historical_debits'])))
    run='expression-r17-qualification-qual'
    intent=STATE/'scoped-reviews-r17'/run/'native-attempts/acceptor/launch-intent.json'
    captures=list((OLD/'native/qualification/capture').glob('*/*/receipt.json'))
    require(len(captures)==1,'completed_r17_qualification_capture')
    history.append(dict(intent=ref(intent),receipt=ref(captures[0])))
    require(len(history)==19 and len(inventory)==19,'exact_19_historical_debits')
    freeze(HERE/'review/native-history.json',history)
    freeze(HERE/'review/config-before.json',raw(baseline))
    freeze(HERE/'review/native-invocation.json',raw(BASE/'choices-compat-r16/native-invocation.json'))
    now=datetime.now(timezone.utc); deadline=datetime.fromisoformat(before['expires_at'])
    require(now<deadline,'original_receiver_window_expired')
    resource=dict(schema_version='receiver_scoped_review_resource_v1',
        source=ref(source),quantity_basis=guard.QUANTITY_BASIS,
        parent=parent_ref,parent_acceptance=ref(BASE/'choices-compat-r16/review-r16/actor-receipt.json'),
        historical_debits=ref(HERE/'review/native-history.json'),original_config=ref(HERE/'review/config-before.json'),
        at=now.isoformat(),expires_at=min(now+timedelta(hours=4),deadline).isoformat(),
        limits=dict(historical_debits=19,additional_calls=2,global_total=21,parallel=1,paid_retries=0,
                    max_turns=48,per_native_seconds=450),
        purposes=['expression-r18-qualification-qual','expression-r18-runtime-qual'],
        revision_basis='CONTINUING_DELEGATION_MAIN_BOUNDED_SELECTION_NOT_OWNER_LITERAL_COUNTS',
        superseded_unreserved_purpose='expression-r17-runtime-qual',
        economic_allocation=False,refund=False,refill=False,
        runtime=ref(HERE/'resource_runtime.py'))
    freeze(RESOURCE,resource)
    return resource

def validate(manifest_ref, observe=False):
    entry,guard=retained()
    manifest=json.loads(checked(manifest_ref)); resource=manifest['scoped_review_resource']
    files=manifest.get('files')
    require(isinstance(files,list) and 1<=len(files)<=128,'manifest_file_bound')
    require(len({x.get('path') for x in files})==len(files),'manifest_unique_files')
    for item in files:
        data=checked({k:item[k] for k in ('path','sha256')})
        require(type(item.get('bytes')) is int and len(data)==item['bytes'],'manifest_file_size')
    require(resource==json.loads(raw(RESOURCE)),'frozen_resource')
    require(resource['source']==dict(path=str((OLD/'evidence/RECEIVED.txt').relative_to(ROOT)),sha256=RECEIVED_PIN), 'received_binding')
    checked(resource['source']); checked(resource['runtime'])
    require(resource['runtime']==ref(HERE/'resource_runtime.py')
        and resource['limits']==dict(historical_debits=19,additional_calls=2,global_total=21,parallel=1,
                                    paid_retries=0,max_turns=48,per_native_seconds=450), 'bounded_resource')
    require(all(resource[k] is False for k in ('economic_allocation','refund','refill')),'no_economic_grant')
    deadline=datetime.fromisoformat(resource['expires_at'])
    created=datetime.fromisoformat(resource['at']); now=datetime.now(timezone.utc)
    require(created<=now and created<deadline<=created+timedelta(hours=4)
            and (observe or now<deadline),'resource_window')
    history=json.loads(checked(resource['historical_debits']))
    require(len(history)==19 and len({x['intent']['path'] for x in history})==19,'history')
    for row in history:
        intent=json.loads(checked(row['intent'])); receipt=json.loads(checked(row['receipt']))
        receipt_path=ROOT/row['receipt']['path'];binding=receipt.get('binding',{})
        require(receipt.get('schema')=='native-run/v1'
                and binding.get('run_id')==intent.get('unit','').removeprefix('qf-native-')
                and binding.get('authorization_ref')==intent.get('authorization_ref')
                and binding.get('task_id')=='CODEX-QUANT-ROOT-ASCENT-20260909'
                and binding.get('source_id')=='existing-hermes-governance-acceptor','historical_capture_binding')
        require(receipt.get('authority')=='capture_only_not_acceptance'
                and receipt.get('execution',{}).get('raw_complete') is True
                and type(receipt['execution'].get('native_exit_code')) is int,'terminal_capture')
        captured_manifest=json.loads(guard.captured(receipt_path,dict(file='manifest.json',sha256=receipt['manifest_sha256'])))
        require(captured_manifest.get('binding')==binding and captured_manifest.get('schema')=='native-run/v1',
                'historical_capture_manifest')
        execution=receipt['execution']
        require(json.loads(raw(receipt_path.parent/'execution.json'))==execution
                and execution.get('origin')=='observed_process','historical_execution')
        for stream in ('stdout','stderr'):guard.captured(receipt_path,receipt['raw'][stream])
        if receipt.get('result_available') is True:guard.captured(receipt_path,receipt['result_slice'])
        reason=execution.get('reason')
        require(reason=='exited' and execution.get('error') is None and execution.get('wrapper_signal') is None
                or reason=='timeout' and execution['native_exit_code']==-9
                and intent['unit'] in ('qf-native-consumer-migration-r11-qual','qf-native-consumer-choices-r16-qual'),
                'historical_preserved_terminal_reason')
    parent=json.loads(checked(resource['parent']))
    identity=guard.module(ROOT,guard.IDENTITY,guard.IDENTITY_PIN)
    release=identity.release(ROOT,ROOT/identity.RELEASE,identity.RELEASE_SHA)
    registry=identity.authority_registry(ROOT,release)
    identity.acceptance(ROOT,release,registry)
    h,adapter=identity.original(ROOT)
    guard.actor(ROOT,parent,(h,adapter,registry,release['source_pins']))
    require(resource['parent_acceptance']==ref(BASE/'choices-compat-r16/review-r16/actor-receipt.json'),'parent_actor_binding')
    inv=guard.inventory(ROOT); historical={x['intent']['path'] for x in history}
    planned={str((STATE/'scoped-reviews-r18'/run/'native-attempts/acceptor/launch-intent.json').relative_to(ROOT)):run
             for run in resource['purposes']}
    require(historical<=set(inv) and (set(inv)-historical)<=set(planned) and len(inv)<=21,'global_inventory')
    for path in set(inv)-historical:
        require(inv[path].get('unit')=='qf-native-'+planned[path]
            and inv[path].get('resource_revision')==ref(RESOURCE),'durable_intent_binding')
    return entry,guard,resource,inv

def run(phase,observe=False):
    manifest_path=HERE/'review/manifest.json'; manifest_ref=ref(manifest_path)
    entry,guard,resource,inv=validate(manifest_ref,observe)
    runner,_=entry.retained() if phase=='qualification' else retained_after_migration(entry,manifest_ref)
    run_id='expression-r18-'+phase+'-qual'
    require(run_id in resource['purposes'],'review_purpose')
    control=STATE/'scoped-reviews-r18'/run_id
    directory=HERE/'native'/phase
    intent=control/'native-attempts/acceptor/launch-intent.json'
    require(intent.exists()==observe,'observe_only_or_missing')
    baseline=json.loads(checked(resource['original_config']))
    baseline['expires_at']=resource['expires_at']; baseline['authorization']['native_max_calls']=21
    baseline['operating_resource_revision']=ref(RESOURCE)
    request_path=HERE/('request-'+phase+'.txt')
    original_window=runner['check_native_window']
    def reserve(root,folder,path,value):
        with runner['R'].locked(STATE/'.native-call-reservations.lock'):
            _,g,res,inventory=validate(manifest_ref)
            if phase=='runtime':retained_after_migration(entry,manifest_ref)
            require(path==intent and folder==control and value['unit']=='qf-native-'+run_id
                and value['authorization_ref']=='manifest-sha256:'+manifest_ref['sha256'],'exact_submission')
            if path.exists(): return False
            g.quiet(ROOT,dict(run_id=run_id,control=str(control.relative_to(ROOT))))
            require(len(inventory)<21,'total_exhausted')
            require(json.loads(raw(folder/'config.json'))==baseline,'frozen_config')
            actual=json.loads(raw(path.parent/'invocation.json'))
            args=actual['args']
            for flag,wanted in [('--max-turns','48'),('--run-budget','450'),('--timeout','480')]:
                require(args.count(flag)==1 and args[args.index(flag)+1]==wanted,'native_bounds')
            require('--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args,'sandbox')
            runner['R'].freeze(path,{**value,'resource_revision':ref(RESOURCE)})
            return True
    def window(folder):
        original_window(folder);validate(manifest_ref)
        if phase=='runtime':retained_after_migration(entry,manifest_ref)
    runner['reserve_native']=reserve;runner['check_native_window']=window
    with runner['R'].locked(STATE/'.lock'):
        runner['protected'](ROOT,control)
        runner['R'].freeze(control/'config.json',enc(baseline))
        runner['R'].freeze(control/'received.json',dict(config_sha256=sha(enc(baseline)),
            manifest=manifest_ref,resource=ref(RESOURCE),builder_initiated_review=True))
        try:
            receipt,final=runner['native'](ROOT,directory,ref(HERE/'review/native-invocation.json'),
                raw(request_path).decode(),'manifest-sha256:'+manifest_ref['sha256'],run_id,
                max_turns=48,control_dir=control)
            outcome=dict(status='NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE',receipt=ref(receipt),native_final=final)
        except Exception as exc:
            outcome=dict(status=getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),error=type(exc).__name__+':'+str(exc)[:2000],automatic_retry=False)
        freeze(control/('observation-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'),outcome)
        print(json.dumps(outcome,ensure_ascii=False),flush=True)

def retained_after_migration(entry,manifest_ref):
    # The immutable entry cannot authorize changed bytes: require the current
    # independently signed scope before loading the same immutable runner.
    import ast
    sys.path.insert(0,str(ROOT/'10_scripts'))
    scope_ref=json.loads(raw(ROOT/'09_configs/research_programs_v1.json'))['development_supply']['consumer_migration']
    migration=json.loads(checked(scope_ref));scope=migration['scope']
    frozen=json.loads(checked(manifest_ref))
    require(scope==frozen.get('consumer_migration_scope'),'this_frozen_runtime_scope')
    _,guard=retained();identity=guard.module(ROOT,guard.IDENTITY,guard.IDENTITY_PIN)
    old=identity.release(ROOT,ROOT/identity.RELEASE,identity.RELEASE_SHA)
    registry=identity.authority_registry(ROOT,old);h,adapter=identity.original(ROOT)
    accepted=json.loads(checked(migration['acceptance']))
    signature=json.loads(checked(accepted['signature']))
    require(Path(signature['manifest_path'])==ROOT/manifest_ref['path']
            and signature['manifest_sha256']==manifest_ref['sha256'],'this_frozen_acceptance_identity')
    envelope=json.loads(checked({'path':str(Path(signature['manifest_path']).relative_to(ROOT)),
                                'sha256':signature['manifest_sha256']}))
    require(envelope.get('consumer_migration_scope')==scope,'signed_scope_before_import')
    adapter._accepted(h,registry,ROOT,Path(signature['manifest_path']),
        ROOT/accepted['signature']['path'],json.loads(checked(accepted['registry_readback']))['event_id'])
    require(all(scope['replacement_source_pins'][name]==old['source_pins'][name]
                for name in identity.TRUSTED_UNCHANGED),'unchanged_authority_sources')
    identity.install_loader(ROOT,scope['replacement_source_pins'])
    import research_supply_migration as M
    pointer=json.loads(raw(ROOT/'09_configs/research_programs_v1.json'))['development_supply']
    policy=json.loads(checked({k:pointer[k] for k in ('path','sha256')}))
    require(M.resolve(ROOT,policy)==scope,'accepted_live_scope')
    path=ROOT/'10_scripts/research_settlement_runner_r1.py'
    source=entry.checked(path,entry.RUNNER_PIN);tree=ast.parse(source,str(path))
    value={'__name__':'retained_r17_accepted_runner','__file__':str(path)}
    exec(compile(ast.Module(body=tree.body[:-1],type_ignores=[]),str(path),'exec'),value)
    return value,tree.body[-1]

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--phase',choices=['qualification','runtime']);parser.add_argument('--observe',action='store_true')
    args=parser.parse_args()
    if args.prepare: print(json.dumps(prepare(),ensure_ascii=False))
    else: run(args.phase,args.observe)
