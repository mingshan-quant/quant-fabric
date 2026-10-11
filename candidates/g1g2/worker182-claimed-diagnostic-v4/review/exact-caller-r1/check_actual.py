"""Residual actual182 binding only; no application, database or process invocation."""
import base64
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import types
from unittest import mock

HERE=Path(__file__).resolve().parent
WORK=next(p for p in HERE.parents if p.name=='r10-r2-business-continuation-20261010')
OLD=WORK/'windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1'
TRANS=OLD/'collector-v4-candidate-r1/transport182-r1'
TEMPLATE=TRANS/'caller-template-r1'
ACTUAL=TEMPLATE/'actual-bound-r1'
BASE=ACTUAL/'bundle'
FIX=WORK/'windows-adoption/host177-handoff/release180-preparation/caller-forward-api28-r1/fixtures'
PRIOR=HERE.parent/'caller-collector-template-review-r1/REVIEW.json'
SHA=lambda b:hashlib.sha256(b).hexdigest()
ENC=lambda x:(json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
CHECKED={}
CHECKS=[]

def audit(event,args):
    if event.startswith(('socket.','subprocess.')) or event in ('sqlite3.connect','os.system','os.fork','os.posix_spawn'):
        raise RuntimeError('NO_EXTERNAL_EFFECT')
    if event=='import' and str(args[0]).split('.')[0] in {'hermes','openai','requests','httpx','fastapi'}:
        raise RuntimeError('NO_APPLICATION_IMPORT')
    if event=='open' and isinstance(args[0],(str,bytes)):
        path=Path(os.fsdecode(args[0]));mode,flags=args[1:3]
        if str(path).startswith('/opt/quant-fabric/'):
            raise RuntimeError('NO_PRODUCTION_READ')
        writing=any(c in (mode or '') for c in 'wax+') or flags&(os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR)
        if writing and not path.resolve().is_relative_to(HERE):raise RuntimeError('NO_FOREIGN_WRITE')
sys.addaudithook(audit)
def raw(p):
    b=p.read_bytes();CHECKED[str(p)]={'bytes':len(b),'sha256':SHA(b)};return b
def load(p):
    m=types.ModuleType('independent_'+p.stem);m.__file__=str(p)
    exec(compile(raw(p),str(p),'exec'),m.__dict__);return m
def reject(fn,code):
    try:fn()
    except ValueError as e:assert code in str(e);return
    raise AssertionError('required_refusal_absent:'+code)
def passed(name,detail):
    CHECKS.append({'name':name,'status':'PASS','detail':detail})
    print(json.dumps(CHECKS[-1]),flush=True)

manifest_raw=raw(ACTUAL/'MANIFEST.json')
assert SHA(manifest_raw)=='50ebf31ed561fdc310edbaf39cf21eb488c32baa00e087a0155ec5207dc2fd3f'
manifest=json.loads(manifest_raw);total=0
for row in manifest['files']:
    p=ACTUAL/row['path'];s=p.lstat();b=raw(p)
    assert stat.S_ISREG(s.st_mode) and s.st_nlink==1
    assert (len(b),SHA(b))==(row['bytes'],row['sha256'])
    assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1']
    total+=len(b)
assert (len(manifest['files']),total)==(41,2555120)
assert SHA(raw(PRIOR))=='d50dfa6e482befbccf0d7efdf0ff7a450cdb90465df75446915423ff0d033d98'
assert json.loads(raw(PRIOR))['verdict']=='LIMITED_CALLER_TEMPLATE_AND_COLLECTOR_V4_GO'
template_manifest=json.loads(raw(TEMPLATE/'CALLER_TEMPLATE_MANIFEST.json'))
assert SHA(raw(TEMPLATE/'CALLER_TEMPLATE_MANIFEST.json'))=='0f3057f9053ec669c0e67100888e98b031f2f9d732d87190c21a4ce91d5e1960'
for row in template_manifest['files']:
    assert SHA(raw(TEMPLATE/row['path']))==row['sha256']
    if (BASE/row['path']).exists():assert raw(BASE/row['path'])==raw(TEMPLATE/row['path'])
passed('01_frozen_actual_closure_and_template_reuse',{'actual_files':41,'actual_bytes':total,'template29_unchanged':True,'source_suites_rerun':False})

caller=load(BASE/'preflight182_once.py');pub=caller.pub
cfg,ident,generation,binding_sha=caller.materials(BASE)
assert generation=='4de80c3fb0264eaf8ce6652b947ffca9'
assert cfg['task_id']=='qf-r10r2-claimed-preflight182-v4-20261012-001'
assert cfg['input_sha256']=='bec8e84f89ef206356fb9cf95754470158a6a3853fc0d5f3f8bd07206f46ea23'
assert binding_sha=='8355387aa98c3cbafc1495f0d09159de1f8578da095774c75b4355742451d136'
contract=json.loads(raw(BASE/'preflight/REVIEW_CONTRACT.json'))
assert contract['reviewer_thread_id']=='01a12469-ab95-7950-b017-861ed7189976'
required=contract['required_fields']
assert set(required['files'])==set(caller.FILES) and len(caller.FILES)==18
for name in caller.FILES:assert SHA(raw(BASE/name))==required['files'][name]
task=json.loads(raw(BASE/'preflight/INPUT.json'))
assert task==caller.payload(BASE,ident,cfg['task_id'])
assert task['params']['D_source_preflight']=='original_ft2026_8_claimed_source_preflight_v4_shared180'
assert task['params']['read_only'] is True and task['params']['no_model_call'] is True
assert not {'claim_id','nonce','lease_token','grant_id'}&set(task['params'])
oldtask=json.loads(raw(OLD/'bundle/preflight/INPUT.json'))['task_id']
assert cfg['task_id']!=oldtask
assert not (BASE/'preflight/REVIEW.json').exists()
assert not any((BASE/'preflight'/f).exists() for f in ('dryrun.intent.json','ingest.intent.json','dryrun.result.json','ingest.result.json','invocation.lock'))
passed('02_exact18_files_full_INPUT_and_new_task',{'files':18,'input_sha256':cfg['input_sha256'],'generation':generation,'old181_task_distinct':True,'no_author_review_or_attempt':True})

activation=raw(BASE/'preflight/ACTIVATION.json')
assert SHA(activation)=='d26cfe074da226ae38b19e2ddc930542c07e49f50f5bc36aee55271fd32db123'
assert activation==raw(TRANS/'MAIN_ACTIVATION_IDLE_0017.json')
sample=json.loads(activation);worker=sample['worker'];durable=sample['durable_worker']
assert all(not n.get(k) for n in (worker,durable) for k in ('current_task','current_claim_id'))
assert durable['blockers']==[] and durable['canonical_authoritative'] is True
for key in ('worker_version','package_hash','runtime_source_hash','runtime_instance_id'):
    assert durable[key]==worker[key]
assert worker['worker_generation']==generation and not worker['identity_conflict']
assert len(sample['pin_sources'])==9
for name,row in sample['raw_publication_files'].items():
    b=base64.b64decode(row['base64'],validate=True)
    assert (len(b),SHA(b))==(row['bytes'],row['sha256'])
    assert b==raw(BASE/name)
assert SHA(raw(BASE/'review/results.json'))=='7a516283fb2497a8f2ca3042d6b1fcdfcc35df712fd8147f69ddb0457ede4c1e'
publication=json.loads(raw(BASE/'publication.json'))
assert SHA(raw(BASE/'publication.json'))=='fdf57c11d62675e410f78675983cdabadf3db7f7f9fc74b4577dd90ebe5bbe6d'
assert publication['phase']=='PUBLISHED_PENDING_NATIVE_ACTIVATION' and publication['review_sha256']==cfg['publication_review_sha256']
assert all(publication[k]==ident[k] for k in ('package_sha256','manifest_sha256','source_hash','manifest_identity_hash','binding_delta_manifest_sha256'))
original,cfg,_=caller.load_caller(BASE)
observed=datetime.fromisoformat(sample['observed_utc'])
original.fresh(worker,observed)
assert 0<=(observed-datetime.fromisoformat(sample['durable_generated_at'])).total_seconds()<300
busy=json.loads(raw(TRANS/'MAIN_ACTIVATION_FULL_0015.json'))
reject(lambda:original.fresh(busy['worker'],datetime.fromisoformat(busy['observed_utc'])),'worker_busy_no_intent')
reject(lambda:original.fresh(worker,observed+timedelta(seconds=120)),'worker_not_fresh')
passed('03_original_Main0017_publication_and_actual_generation',{'observed_utc':sample['observed_utc'],'historical_idle':True,'not_current_reservation':True,'busy0015_and_stale_refused':True})

common=load(FIX/'maintenance010_common.py')
api=load(BASE/'api28_binding.py')
bodies={str(common.OWNER):raw(FIX/'old-maintenance-owner.json'),str(common.SCOPE):raw(FIX/'signed24-scope.json'),
    str(api.API_BASE/'consumer_owner_scope.json'):raw(FIX/'api28-owner.json'),str(api.API_BASE/'consumer_migration_scope.json'):raw(FIX/'api28-scope.json'),
    api.MAIN:raw(FIX/'api28-main.py'),str(common.BOOT):raw(FIX/'bootstrap.py'),str(common.CLI):raw(FIX/'safe_task_ingestion.py'),
    str(original.ROOT/'10_scripts/worker_dispatch_gate.py'):raw(FIX/'worker_dispatch_gate.py'),
    str(original.ROOT/'11_packages/local-worker-client_windows_v1.zip'):raw(BASE/'local-worker-client_windows_v1.1.23.182.zip'),
    str(original.ROOT/'11_packages/local-worker-client_windows_v1_manifest.json'):raw(BASE/'local-worker-client_windows_v1.1.23.182_manifest.json')}
for row in sample['pin_sources']:
    actual_bytes=raw(FIX/'maintenance010_common.py') if row['path'].endswith('/maintenance010_common.py') else bodies[row['path']]
    assert (len(actual_bytes),SHA(actual_bytes))==(row['bytes'],row['sha256'])
read=common.read
common.read=lambda p:bodies[str(p)] if str(p) in bodies else read(p)
common=caller.bind_common(common,BASE)
fixture_review=dict(required,reviewer_thread_id=contract['reviewer_thread_id'],synthetic_test_only=True)
fixture_raw=ENC(fixture_review);fixture_sha=SHA(fixture_raw)
cpin,ppin=common.pinned,pub.pinned
def with_review(original_pin):
    def pinned(path,digest,*args,**kwargs):
        if Path(path)==BASE/'preflight/REVIEW.json':
            assert digest==fixture_sha
            return fixture_raw
        return original_pin(path,digest,*args,**kwargs)
    return pinned
collector=load(BASE/'collect_preflight182.py');runner=load(BASE/'run_bounded182.py')
stable=runner.stable
with mock.patch.object(common,'pinned',with_review(cpin)),mock.patch.object(pub,'pinned',with_review(ppin)),mock.patch.object(runner,'stable',side_effect=lambda p,n:fixture_raw if Path(p)==BASE/'preflight/REVIEW.json' else stable(p,n)):
    caller.validate(original,common,cfg,ident,fixture_sha,BASE)
    reader,readcfg=collector.load_reader(BASE,caller,fixture_sha)
    runner.reviewed_launch(fixture_sha,BASE)
    assert reader.TASK==cfg['task_id'] and reader.GENERATION==generation and reader.INPUT_SHA==cfg['input_sha256']
    assert reader.IDENTITY['package_hash']==ident['package_sha256'] and reader.archive_result.references==[]
    assert readcfg==cfg
    bad=dict(fixture_review,reviewer_thread_id=pub.AUTHOR)
    reject(lambda:pub.forbid_authority(bad,ident['author_thread_ids']),'actual_non_author')
command=original.original_response(common)['command'](common,True)
assert command[:3]==[str(common.PYTHON),'-B',str(common.BOOT)] and command[-1]=='--dry-run'
assert str(BASE/'consumer_owner_scope.json') in command and str(api.API_BASE/'consumer_migration_scope.json') in command
passed('04_actual_contract_consumed_by_caller_runner_collector',{'in_memory_fixture_review_only':True,'all9_actual_pins_match_original_API28_fixtures':True,'three_consumers_accept_exact18':True,'database_collect_and_invoke_not_called':True})

stage=json.loads(raw(ACTUAL/'STAGE_PLAN.json'));commands=json.loads(raw(ACTUAL/'MAIN_CALLER_COMMANDS.json'))
assert stage['hub_base']==str(pub.HUB_RELEASE) and stage['overwrite'] is False
assert len(stage['files'])==31
assert sum(r['disposition']=='VERIFY_EXISTING_IDENTICAL_NO_REPLACE' for r in stage['files'])==17
assert sum(r['disposition']=='CREATE_ONLY_OR_VERIFY_IDENTICAL_NO_REPLACE' for r in stage['files'])==14
for row in stage['files']:
    assert (len(raw(BASE/row['path'])),SHA(raw(BASE/row['path'])))==(row['bytes'],row['sha256'])
for phase in ('dryrun','ingest','capture'):
    argv=commands[phase]
    assert argv[:3]==[str(runner.PYTHON),'-B',str(pub.HUB_RELEASE/'run_bounded182.py')]
    assert argv[3]==phase and argv[4]=='--attempt'
    assert argv[argv.index('--review-sha256')+1]=='<EXACT_POPPER_CALLER_REVIEW_SHA256>'
    if phase!='capture':assert argv[5]=='1'
assert commands['input_sha256']==cfg['input_sha256'] and commands['generation']==generation
assert commands['limits']['caller_stdout_drain_seconds']==runner.DEADLINE==180
assert commands['limits']['stdout_bytes']==commands['limits']['stderr_bytes']==runner.LIMIT==2097152
for p,info in CHECKED.items():
    b=Path(p).read_bytes();assert (len(b),SHA(b))==(info['bytes'],info['sha256'])
passed('05_stage_commands_and_postcheck',{'stage17_existing_14_candidate':True,'no_overwrite':True,'attempt1_only_dryrun_ingest':True,'bounded_capture_real_floor_and_intent_required':True,'all_read_files_unchanged':len(CHECKED)})
result={'schema':'independent182_exact_residual_binding_v1','passed':5,'failed':0,'checks':CHECKS,'read_identities':CHECKED,
    'actual_input_sha256':cfg['input_sha256'],'actual_generation':generation,'actual_task_id':cfg['task_id'],
    'reused_static_review_sha256':SHA(raw(PRIOR)),'effects':{'Hub':0,'Windows':0,'Provider':0,'network':0,'SQLite':0,'actual_children':0,'dispatch':0},
    'author24_rerun':False,'native_or_future_result_required':False}
with (HERE/'RESULTS.json').open('xb') as f:f.write(ENC(result))
