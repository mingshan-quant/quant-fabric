"""Fixed one-session R187 Owner Hub coordinator. Main uses --precheck only.
--adopt is exclusively the explicit Owner operation. No generic command input.
This file is a candidate until Main stages/pins it; construction did not run it.
"""
from pathlib import Path
from contextlib import ExitStack
from datetime import datetime,timedelta,timezone
import base64,hashlib,json,os,re,select,subprocess,sys,time
sys.dont_write_bytecode=True
WORK=Path(__file__).resolve().parent
OPERATOR=WORK/'OWNER_R187_R166_SPLIT_DRAFT.py'
OPERATOR_SHA256 = '7fa8ec37be78267677b87ab662398b123c6ea4cd103f3c6501f2253577d43240'
BEFORE_META_SHA256='3583b0df775595230f442c43faac7ec16a0ebb5cb8a6d7fca9a1dc2801df6bcb'
INPUT_TIMEOUT_SECONDS=600
# Leave time to resolve the original receipt before its signing quote expires.
PUBLICATION_RECOVERY_RESERVE_SECONDS=30
CURRENT_PREDECESSOR_PLAN_SHA256=None
FIXED={'source_commit': 'df6a8593828941eb58a8693c9ca04b83b562b893', 'tag': 'r55-frozen-checkpoint-renewal-20261112-r185', 'release': '/opt/quant-fabric/06_services/research-executor-v1/releases/r55-frozen-checkpoint-renewal-20261112-r185', 'standby': '/opt/quant-fabric/06_services/research-executor-v1/releases/r55-frozen-checkpoint-renewal-20261112-r185-standby', 'manifest_sha256': 'd605213fcd490c8bda16886c0520d5cc8ab5a660ad163c8236df139134271803', 'profile_sha256': 'de3fb5e07eae5ba5243e74a21a3800e9aeeb36c46d598689cbddc5b1c5058b3b', 'standby_profile_sha256': '50bb0b8d9bd92516488a10ff8997d98b38ec0165c7b6fb170f5cb27758e2800e', 'policy': {'algorithm': 'FORECAST_HORIZON_EXPOSURE_V1', 'capital_source': 'ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE', 'drawdown_fraction': '0.20', 'engine_stake_seed': '0.0001', 'max_execution_concurrency': 1, 'max_pending_intents': 1, 'risk_day': 'UTC', 'schema_version': 2, 'signal_ttl_seconds': 60, 'horizon_minutes': 60, 'prediction_column': '&-return_60m'}}
HELPER_PINS = {'R187_API_ADOPT_FIXED_CANDIDATE.py': 'ab67b62d03b051e777c6be14a83e6f6cc47c295688ff6c889a6251feaf74f2e9', 'R187_PREPARE_EXACT_CANDIDATE.py': '7c44b9cc04fb57d6c6a08a1ee2e95d398a6bb5a34924785356c8e72987dee273'}


def sha(raw):return hashlib.sha256(raw).hexdigest()
def need(ok,code):
    if not ok:raise RuntimeError(code)


def load_operator():
    raw=OPERATOR.read_bytes()
    need(len(raw)<=100000 and sha(raw)==OPERATOR_SHA256,'FIXED_OPERATOR_CHANGED')
    g={'__name__':'r187_frozen_operator','__file__':str(OPERATOR),
       '_PINNED_BEFORE_POST_META_SHA256':BEFORE_META_SHA256}
    # One actual globals dictionary, also used for the later dynamic META pin.
    exec(compile(raw,str(OPERATOR),'exec'),g)
    return g


def helper_source(g,name):
    path=WORK/name;raw=g['read'](path,maximum=100000)
    need(sha(raw)==HELPER_PINS[name],'FIXED_HELPER_CHANGED')
    return path,raw


def current_predecessor_plan(g):
    raw=g['read'](WORK/'CURRENT_PREDECESSOR_PLAN.json',maximum=10000)
    need(type(CURRENT_PREDECESSOR_PLAN_SHA256)is str and
         sha(raw)==CURRENT_PREDECESSOR_PLAN_SHA256,'CURRENT_PREDECESSOR_PLAN_CHANGED')
    plan=json.loads(raw)
    keys={'schema','source_commit','receiver_source_commit','tag','release','standby',
        'manifest_sha256','profile_sha256','standby_profile_sha256','old_release',
        'old_manifest_sha256','old_financial_source_commit','old_policy_hash','commission_source'}
    pair_key = 'required_execution_commission_pairs'
    need(keys <= set(plan) <= keys | {pair_key,'standby_manifest_sha256','expected_probe_plan_sha256','development_sample'}
         and plan['schema']=='R187_CURRENT_PREDECESSOR_PLAN_V1','CURRENT_PREDECESSOR_PLAN_CONTRACT')
    if 'standby_manifest_sha256'in plan:
        pin=plan['standby_manifest_sha256']
        need(type(pin)is str and re.fullmatch('[0-9a-f]{64}',pin),'STANDBY_MANIFEST_PIN_REQUIRED')
    if pair_key in plan:
        required_pairs = plan[pair_key]
        policy = plan['commission_source']
        coverage = policy.get('coverage') if type(policy) is dict else None
        covered_pairs = coverage.get('pairs') if type(coverage) is dict else None
        need(type(required_pairs) is list and len(required_pairs)>=2
             and all(type(pair) is str for pair in required_pairs)
             and len(set(required_pairs)) == len(required_pairs)
             and type(covered_pairs) is list and all(type(pair) is str for pair in covered_pairs)
             and set(required_pairs) <= set(covered_pairs), 'CURRENT_PLAN_REQUIRED_COMMISSION_PAIRS')
    if 'expected_probe_plan_sha256' in plan:
        pin=plan['expected_probe_plan_sha256']
        need(type(pin) is str and re.fullmatch('[0-9a-f]{64}',pin) and pair_key in plan,
             'CURRENT_PLAN_REGISTERED_PROBE_REQUIRED')
    if 'development_sample' in plan:
        sample=plan['development_sample']
        fields={'packet','evaluation_sha256'}
        need(type(sample) is dict and fields <= set(sample) <= fields | {'preparation_sha256'}
             and type(sample['evaluation_sha256']) is str and re.fullmatch('[0-9a-f]{64}',sample['evaluation_sha256'])
             and 'expected_probe_plan_sha256' not in plan and pair_key not in plan,'CURRENT_PLAN_DEVELOPMENT_SAMPLE')
        if 'preparation_sha256' in sample:
            pin=sample['preparation_sha256']
            need(type(pin)is str and re.fullmatch('[0-9a-f]{64}',pin),'CURRENT_PLAN_DEVELOPMENT_PREPARATION_PIN')
        validate_publication_fields(sample['packet'])
    for key in ('source_commit','receiver_source_commit','old_financial_source_commit'):
        need(type(plan[key])is str and re.fullmatch('[0-9a-f]{40}',plan[key]),'CURRENT_PLAN_SOURCE_REQUIRED')
    return plan


def verify_standby(g,m,manifest,profile):
    if 'standby_manifest_sha256'in m:
        verify=g.get('verify_standby_release')
        need(callable(verify),'STANDBY_ROLE_OPERATOR_REQUIRED')
        return verify(m,manifest,profile)
    # Frozen operators without a per-role pin still use their original shared manifest.
    return g['verify_release'](m['standby'],m['manifest_sha256'],
        m['source_commit'],m['standby_profile_sha256'])


def bind_current_predecessor(g):
    """Preview the current predecessor; only the target/identity plan is frozen early."""
    names=(g['BEFORE_POST_META_NAME'],g['META_NAME'],'ADOPTION_INTENT.json',
        'CUTOVER_IN_PROGRESS','APPLIED.json','R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json')
    need(not any(os.path.lexists(WORK/n)for n in names),'CURRENT_ATTEMPT_EXISTS_INSPECT')
    plan=current_predecessor_plan(g)
    manifest,profile=g['verify_release'](plan['release'],plan['manifest_sha256'],
        plan['source_commit'],plan['profile_sha256'])
    verify_standby(g,plan,manifest,profile)
    need(manifest['tag']==plan['tag'],'CURRENT_PLAN_TAG_CHANGED')
    g['verify_release'](plan['old_release'],plan['old_manifest_sha256'])
    before=g['read'](g['CONFIG']);cfg=json.loads(before);digest=cfg['selected_package_sha256']
    need(cfg['limits']['release_root']==plan['old_release'],'CURRENT_PLAN_OLD_RELEASE_CHANGED')
    with g['sql'](g['ROOT']/'consumer.sqlite3')as c:
        row=c.execute('SELECT run_id,status,record FROM runs WHERE digest=?',(digest,)).fetchone()
    need(row is not None and row[1]=='RUNNING','CURRENT_PREDECESSOR_NOT_RUNNING')
    record=json.loads(row[2]);oldraw=g['blob'](row[2]);oldbase=g['ROOT']/digest
    need(record['account_gate_scope']['source_commit']==plan['old_financial_source_commit'],
         'CURRENT_PLAN_OLD_FINANCIAL_SOURCE_CHANGED')
    need(g['read'](oldbase/'input/binding.json')==oldraw,'CURRENT_PREDECESSOR_BINDING_CHANGED')
    D=g['modules'](plan);scope=[record['account_gate_scope'][k]for k in('environment','exchange','account_id')]
    need(plan['commission_source']['account_scope']==scope and
         D['digest'](D['policy_for'](record['account_gate_scope']))==plan['old_policy_hash'],
         'CURRENT_PLAN_ACCOUNT_OR_POLICY_CHANGED')
    D['Controller'](root=g['HOME']).intake_ready(plan['receiver_source_commit'])
    paths={g[k]for k in('CONFIG','DEPLOY','SWITCH','DROP','WRAPPER','SELECTION')}
    paths|={oldbase/n for n in('input/binding.json','control/native_current_start_attempt.json',
        'control/native_rotation_clock.json','input/config.json','input/manifest.json')}
    pins={}
    for path in paths:
        if not os.path.lexists(path):need(path==g['SELECTION'],'CURRENT_PREIMAGE_MISSING');pins[str(path)]=None
        else:pins[str(path)]=sha(g['read'](path))
    need(g['read'](g['CONFIG'])==before,'CURRENT_CHANGED_DURING_PREVIEW')
    m={k:v for k,v in plan.items()if k not in('schema','old_financial_source_commit')}
    m.update(ready=True,work=str(WORK),operator_sha256=OPERATOR_SHA256,
        old_package_sha256=digest,old_run_id=row[0],old_record_sha256=sha(oldraw),
        account_scope=D['encoded'](scope),preimages=pins)
    preview=g['wire'](m)
    g['_READONLY_BEFORE_POST_META']=preview
    g['_PINNED_BEFORE_POST_META_SHA256']=sha(preview)


def bind_current_recovery(g):
    expected=globals().get('_EXPECTED_BEFORE_POST_META_SHA256')
    need(type(expected)is str and re.fullmatch('[0-9a-f]{64}',expected),
         'CURRENT_RESUME_REQUIRES_FROZEN_ORIGINAL')
    plan=current_predecessor_plan(g)
    g['_PINNED_BEFORE_POST_META_SHA256']=expected
    m,pin=g['before_post_meta']()
    need(pin==expected and m.get('standby_manifest_sha256')==plan.get('standby_manifest_sha256')
         and all(m.get(k)==value for k,value in plan.items()
             if k not in ('schema','old_financial_source_commit')),'CURRENT_RESUME_PLAN_CHANGED')
    return plan


def freeze_current_predecessor(g,p0):
    """The same Owner invocation binds its fresh preview once, before the original hold."""
    raw=g['_READONLY_BEFORE_POST_META'];expected=globals().get('_EXPECTED_BEFORE_POST_META_SHA256')
    need(type(expected)is str and re.fullmatch('[0-9a-f]{64}',expected)and
         sha(raw)==expected==p0['before_post_meta_sha256'],'CURRENT_PRECHECK_PREIMAGE_CHANGED')
    path=WORK/g['BEFORE_POST_META_NAME']
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    g['sync_directory'](WORK)
    need(g['read'](path,maximum=100000)==raw,'CURRENT_FROZEN_META_READBACK_CHANGED')
    del g['_READONLY_BEFORE_POST_META']
    g['_CURRENT_ADOPT_META_WRITTEN']=True


def prepare_checked(g,*,allow_exposure=False):
    # These deterministic checks used to run only after hold/API/POST/prepare.
    # Use the same candidate/profile policy before any of those mutations.
    p0=g['prepare_before_post'](allow_exposure=True)if allow_exposure else g['prepare_before_post']()
    helpers=('R187_PREPARE_EXACT_CANDIDATE.py',)if (p0['m'].get('uninitialized_predecessor')is not None
        or 'receiver_source_commit'in p0['m'])else HELPER_PINS
    for name in helpers:helper_source(g,name)
    return check_target(g,p0)


def target(p0):
    if p0['m'].get('uninitialized_predecessor')is None and 'receiver_source_commit'not in p0['m']:return FIXED
    m=p0['m'];keys=('source_commit','tag','release','standby','manifest_sha256','profile_sha256','standby_profile_sha256')
    need(all(k in m for k in keys),'FAILED_SUCCESSOR_TARGET_REQUIRED')
    need(m['standby']==m['release']+'-standby','FAILED_SUCCESSOR_STANDBY_REQUIRED')
    if 'standby_manifest_sha256'in m:keys+=('standby_manifest_sha256',)
    return {k:m[k]for k in keys}


def receiver_source(p0):
    # Receiver and execution releases are separate components. The already
    # adopted receiver remains pinned; repairing the executor does not adopt it.
    commit=p0['m'].get('receiver_source_commit',
        None if p0['m'].get('uninitialized_predecessor')is not None else FIXED['source_commit'])
    need(type(commit)is str and re.fullmatch('[0-9a-f]{40}',commit),'FAILED_SUCCESSOR_RECEIVER_SOURCE_REQUIRED')
    return commit


def check_probe_transition(p0,old,policy,pin):
    """Read the independently registered v2 plan before touching the predecessor."""
    from executor.native_prepare_profile import validate_execution_profile
    from executor.live_first_entry_v1 import PROBE
    from executor.position_policy import MINIMUM_ENTRY_SIZING, RULE_PROBE
    from producer.contract_v1 import canonical

    profile=p0['profile']
    prior=p0['oldscope']
    m=p0['m']
    previous=p0['D']['validate_policy'](old)
    same_registered=(previous['algorithm']==RULE_PROBE and previous==policy)
    forecast_transition=(previous['algorithm']=='FORECAST_HORIZON_EXPOSURE_V1'
                         and all(policy[k]==old[k] for k in old
                                 if k not in ('algorithm','horizon_minutes','prediction_column')))
    need('receiver_source_commit' in m and m.get('uninitialized_predecessor') is None
         and (same_registered or forecast_transition)
         and policy['algorithm']==RULE_PROBE and policy['rule_probe']['plan_sha256']==pin
         and prior.get('entry_sizing')==profile.get('entry_sizing')==MINIMUM_ENTRY_SIZING
         and profile.get('environment')==prior.get('environment')=='LIVE'
         and all(profile.get(k)==prior[k] for k in ('exchange','account_id','credentials_identity',
                 'credentials_file','live_switch_file')),
         'REGISTERED_PROBE_POLICY_TRANSITION_CHANGED')
    validate_execution_profile(profile['execution_profile'],version='2026.11')
    # This existing reader checks the Root registration, independent authority, paper,
    # plan hash and current window. A signed package cannot provide its own plan.
    plan,_,binding=p0['consumer']._probe_originals(pin,datetime.now(timezone.utc))
    pairs=m['required_execution_commission_pairs']
    need(plan['schema']=='qf.live.cost-probe-plan.v2' and plan['engine']=='2026.11'
         and plan['purpose']==PROBE and plan['entry_sizing']==MINIMUM_ENTRY_SIZING
         and plan['pairs']==pairs and binding['plan_sha256']==pin,
         'REGISTERED_PROBE_ORIGINAL_CHANGED')
    # Compare the canonical three inputs from this specific registered 1h rule
    # before the publisher signs. Actual signed bytes are rechecked at preparation.
    fragment=dict(pairs=pairs,timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE')
    members={'strategy.py':policy['rule_probe']['strategy_sha256'],'params.json':sha(b'{}\n'),
             'config_fragment.json':sha(canonical(fragment))}
    need(plan['candidate_sha256']==sha(canonical(members)),'REGISTERED_PROBE_CANDIDATE_CHANGED')


def check_target(g,p0):
    fixed=target(p0)
    for key in ('source_commit','tag','release','manifest_sha256','profile_sha256'):
        need(p0['m'][key]==fixed[key],'FIXED_CANDIDATE_META_CHANGED')
    policy=p0['D']['validate_policy'](p0['D']['policy_for'](p0['profile']))
    old=p0['D']['policy_for'](p0['oldscope'])
    need(p0['profile']['source_commit']==fixed['source_commit'],'FIXED_FINANCIAL_POLICY_OR_SOURCE_CHANGED')
    if 'expected_probe_plan_sha256' in p0['m']:
        check_probe_transition(p0,old,policy,p0['m']['expected_probe_plan_sha256'])
    elif 'development_sample' in p0['m']:
        from executor.native_prepare_profile import validate_execution_profile
        from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy
        profile=p0['profile']
        original_scope=p0['oldscope']
        expected=dynamic_policy(old['drawdown_fraction'])
        expected['signal_ttl_seconds']=old['signal_ttl_seconds']
        need('receiver_source_commit' in p0['m'] and p0['m'].get('uninitialized_predecessor') is None
             and policy==expected and profile.get('entry_sizing')==MINIMUM_ENTRY_SIZING
             and profile.get('daily_diagnostic') is False
             and all(profile[key]==original_scope[key] for key in
                     ('environment','exchange','account_id','credentials_file','credentials_identity','live_switch_file')),
             'DEVELOPMENT_TARGET_ACCOUNT_POLICY_CHANGED')
        validate_execution_profile(profile['execution_profile'],version='2026.11')
    else:
        expected=old if p0['m'].get('uninitialized_predecessor')or 'receiver_source_commit'in p0['m']else FIXED['policy']
        need(policy==expected,'FIXED_FINANCIAL_POLICY_OR_SOURCE_CHANGED')
    standby_manifest,standby=verify_standby(g,fixed,p0['manifest'],p0['profile'])
    need(p0['D']['validate_policy'](p0['D']['policy_for'](standby))==policy,
         'PARKED_FINANCIAL_POLICY_CHANGED')
    need(standby_manifest['tag']==p0['manifest']['tag']==fixed['tag'],'STAGED_TAG_CHANGED')
    need({k:v for k,v in standby.items()if k!='support_directory'}==
         {k:v for k,v in p0['profile'].items()if k!='support_directory'},'STANDBY_COMPATIBILITY_CHANGED')
    need(policy['drawdown_fraction']==old['drawdown_fraction'] and
         p0['D']['digest'](old)==p0['m']['old_policy_hash'],'POLICY_MIGRATION_BINDING')
    p0['target_policy']=policy
    return p0


def read_legacy_hold(g,m,work):
    pins={
        'ADOPTION_INTENT.json':'ae2743688e6f51239bda69877404a59521cb2dde38bcaed693608789a2467710',
        'BEFORE_POST_PARENT_HELD.json':'7d9310708f875501f920db16fcc807115f60f3a5677aa22b29ee02d9b8554b88',
        'R187_API_LOADED_BEFORE_MINI.json':'d6b538fbcc7defe3e897beb7f6013b1d8b8cfccd6a202eed0fd2c60f3ce87391'}
    originals={name:g['read'](work/name,maximum=100000)for name in pins}
    need(all(sha(originals[name])==pin for name,pin in pins.items()),'ORIGINAL_OWNER_PROGRESS_CHANGED')
    for name in ('R187_EXACT_PUBLICATION_RECEIVED.json',g['META_NAME'],
                 'PREPARED_NATIVE_LIVE_RUNTIME.json','PREPARATION_RESULT.json','FAILED_POST_INSPECT_ONLY.json',
                 'QUIET_COMMIT_INTENT.json','SQL_COMMITTED.json','SELECTION_COMMITTED.json',
                 'START_FENCE_CLEAR_INTENT.json','FAILED_INSPECT_ONLY.json','APPLIED.json'):
        need(not os.path.lexists(work/name),'LATER_STAGE_EXISTS_INSPECT_NO_REPLAY')
    need(not any(os.path.lexists(work/name)for name in ('R187_RESUME_R258_INTENT.json',
         'R187_HUB_RESUME_R258_FAILED_INSPECT_ONLY.json')),'R258_ALREADY_ATTEMPTED_INSPECT')
    resumed=os.path.lexists(work/'R187_RESUME_INTENT.json')
    r254=os.path.lexists(work/'R187_RESUME_R254_INTENT.json')
    need(r254==os.path.lexists(work/'R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY.json'),
         'R254_RESUME_STAGE_INCOMPLETE_INSPECT')
    need(not r254 or resumed,'R254_RESUME_WITHOUT_ORIGINAL_INSPECT')
    if resumed:
        prior=json.loads(g['read'](work/'R187_RESUME_INTENT.json',maximum=100000))
        failed=json.loads(g['read'](work/'R187_HUB_RESUME_FAILED_INSPECT_ONLY.json',maximum=100000))
        need(prior=={'api_repeated':False,'atUTC':'2026-11-13T09:20:34.878688+00:00',
            'old_run':m['old_run_id'],'parent_or_child_restarted':False,'source_commit':m['source_commit'],
            'state':'ORIGINAL_OWNER_HOLD_RECOVERED_READONLY'} and failed=={
            'atUTC':'2026-11-13T09:21:31.790259+00:00','error_code':'PUBLICATION_EOF_INSPECT_NO_REPLAY',
            'old_parent_auto_restart':False},'ORIGINAL_RESUME_FAILURE_CHANGED')
        if r254:
            current=json.loads(g['read'](work/'R187_RESUME_R254_INTENT.json',maximum=100000))
            failure=json.loads(g['read'](work/'R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY.json',maximum=100000))
            need(current==dict(prior,atUTC='2026-11-13T12:05:56.637942+00:00')
                 and failure==dict(failed,atUTC='2026-11-13T12:06:59.145635+00:00')
                 and current.get('api_repeated')is False and current.get('parent_or_child_restarted')is False
                 and failure.get('old_parent_auto_restart')is False,'R254_RESUME_FAILURE_CHANGED')
    return originals


CURRENT_PUBLICATION_ORIGINALS = (
    'ADOPTION_INTENT.json', 'BEFORE_POST_PARENT_HELD.json', 'R187_API_LOADED_BEFORE_MINI.json',
)
CURRENT_PUBLICATION_READY = 'R187_CURRENT_PUBLICATION_READY.json'
CURRENT_FIRST_PUBLICATION_INTENT = 'R187_CURRENT_FIRST_PUBLICATION_INTENT.json'
CURRENT_PUBLICATION_FAILURES = (
    'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json', 'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json',
)


def verify_pre_ready_quote_failure(m, failed, stop):
    need(bool(m.get('required_execution_commission_pairs'))
         and failed.get('error_type') == 'RuntimeError'
         and failed.get('possible_post') is False and failed.get('api_adoption_requested') is False
         and failed.get('old_parent_auto_restart') is False
         and stop.get('error_code') == 'CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING'
         and stop.get('old_parent_auto_restart') is False, 'CURRENT_PRE_READY_QUOTE_FAILURE_REQUIRED')


def current_held_publication(g,m,meta_pin):
    """Continue only the exactly recorded hold and publication phase."""
    work=Path(m['work'])
    for name in ('R187_EXACT_PUBLICATION_RECEIVED.json',g['META_NAME'],
                 'PREPARED_NATIVE_LIVE_RUNTIME.json','PREPARATION_RESULT.json','FAILED_POST_INSPECT_ONLY.json',
                 'QUIET_COMMIT_INTENT.json','SQL_COMMITTED.json','SELECTION_COMMITTED.json',
                 'START_FENCE_CLEAR_INTENT.json','FAILED_INSPECT_ONLY.json','APPLIED.json'):
        need(not os.path.lexists(work/name),'LATER_STAGE_EXISTS_INSPECT_NO_REPLAY')
    need(not os.path.lexists(work/'R187_CURRENT_RESUME_INTENT.json'),'CURRENT_RESUME_ALREADY_ATTEMPTED_INSPECT')
    originals={name:g['read'](work/name,maximum=100000) for name in CURRENT_PUBLICATION_ORIGINALS}
    intent,hold,api=(json.loads(raw) for raw in originals.values())
    need(intent['state']=='READ_ONLY_BEFORE_POST_PREPARED_NO_NEW_RUN' and
         (intent['old_run'],intent['old_package_sha256'],intent['source_commit'])==
         (m['old_run_id'],m['old_package_sha256'],m['source_commit']),'CURRENT_HELD_INTENT_CHANGED')
    need(all(hold.get(k)is True for k in ('old_parent_stopped','old_child_retained','start_fence_armed'))
         and all(hold.get(k)is False for k in ('old_child_quiet','old_new_entries_allowed','new_run_required')),
         'CURRENT_HOLD_RECEIPT_CHANGED')
    need(api['state']=='API_RECEIVER_ALREADY_LOADED' and api['source_commit']==m['receiver_source_commit']
         and api['api_adoption_performed']is False and api['intake_ready_passed']is True,
         'CURRENT_HELD_RECEIVER_CHANGED')
    ready=None
    if os.path.lexists(work/CURRENT_PUBLICATION_READY):
        raw=g['read'](work/CURRENT_PUBLICATION_READY,maximum=100000)
        originals[CURRENT_PUBLICATION_READY]=raw
        ready=json.loads(raw)
        boundary={name:sha(originals[name]) for name in CURRENT_PUBLICATION_ORIGINALS}
        need(ready['before_post_meta_sha256']==meta_pin and ready['originals']==boundary,
             'CURRENT_PUBLICATION_ORIGINAL_CHANGED')
    present=tuple(name for name in CURRENT_PUBLICATION_FAILURES if os.path.lexists(work/name))
    failures=[]
    if present:
        need(present==CURRENT_PUBLICATION_FAILURES,'CURRENT_HELD_TRANSPORT_FAILURE_INCOMPLETE')
        originals.update({name:g['read'](work/name,maximum=100000) for name in present})
        failures=[json.loads(originals[name]) for name in present]
    first_intent_exists=os.path.lexists(work/CURRENT_FIRST_PUBLICATION_INTENT)
    pre_ready_failure=ready is None or 'pre_ready_failure_hashes' in ready
    records=[intent,hold,api]
    if pre_ready_failure:
        need(bool(failures),'CURRENT_PRE_READY_QUOTE_FAILURE_REQUIRED')
        verify_pre_ready_quote_failure(m,*failures)
        records.extend(failures)
        failures_hash={name:sha(originals[name]) for name in present}
        if ready is None:
            need(not first_intent_exists,'CURRENT_FIRST_PUBLICATION_RESULT_UNKNOWN_INSPECT')
        else:
            need(first_intent_exists,'CURRENT_FIRST_PUBLICATION_INTENT_REQUIRED')
            first_raw=g['read'](work/CURRENT_FIRST_PUBLICATION_INTENT,maximum=100000)
            first=json.loads(first_raw)
            need(ready['pre_ready_failure_hashes']==failures_hash
                 and ready['first_publication_intent_sha256']==sha(first_raw)
                 and first['pre_ready_failure_hashes']==failures_hash
                 and first['before_post_meta_sha256']==meta_pin
                 and first['fee_sha256']==ready['commission']['sha256']
                 and first['publication_until']==ready.get('publication_until'),
                 'CURRENT_PRE_READY_FAILURE_ORIGINAL_CHANGED')
            records.extend((first,ready))
    else:
        need(not first_intent_exists,'CURRENT_FIRST_PUBLICATION_INTENT_UNKNOWN_INSPECT')
        records.append(ready)
        if failures:
            failed,stop=failures
            need(failed['error_type']=='RuntimeError' and failed['possible_post']is True
                 and failed['api_adoption_requested']is False and failed['old_parent_auto_restart']is False
                 and stop['error_code'] in ('PUBLICATION_EOF_INSPECT_NO_REPLAY','PUBLICATION_TIMEOUT_INSPECT_NO_REPLAY')
                 and stop['old_parent_auto_restart'] is False,'CURRENT_HELD_TRANSPORT_FAILURE_REQUIRED')
            records.extend(failures)
        else:
            # A later caller holds the same transition lock and rechecks the original hold.
            need('publication_until'in ready,'CURRENT_HELD_TRANSPORT_FAILURE_REQUIRED')
    stamps=[datetime.fromisoformat(item['atUTC']) for item in records]
    need(all(stamp.tzinfo is not None for stamp in stamps) and stamps==sorted(stamps),'CURRENT_HELD_TIME_ORDER')
    if ready is None:
        return originals,None
    fee=ready['commission']
    need(fee['state']=='CURRENT_EXECUTION_FEE_PUBLISHED' and fee['cache_published']is True
         and fee['reader_source_commit']==m['source_commit'] and
         re.fullmatch('[0-9a-f]{64}',fee['sha256']),'CURRENT_HELD_FEE_ORIGINAL_CHANGED')
    return originals,fee


def recover_held(g):
    """Read the already completed Owner hold/API stages; never repeat them.

    Original metadata, intent, failed attempt and fence remain untouched. Only
    the pending publication/prepare/selection can later resume under the same
    transition lock. A later stage already present requires inspecting it.
    """
    m,meta_pin=g['before_post_meta']();work=Path(m['work'])
    current=CURRENT_PREDECESSOR_PLAN_SHA256 is not None
    for name in (('R187_PREPARE_EXACT_CANDIDATE.py',) if current else HELPER_PINS):
        helper_source(g,name)
    if current:
        originals,fee=current_held_publication(g,m,meta_pin)
    else:
        originals=read_legacy_hold(g,m,work)
    manifest,profile=g['verify_release'](m['release'],m['manifest_sha256'],m['source_commit'],m['profile_sha256'])
    old_manifest,old_profile=g['verify_release'](m['old_release'],m['old_manifest_sha256'])
    D=g['modules'](m);consumer=D['ReadOnlyConsumer']();oldbase=g['ROOT']/m['old_package_sha256']
    # Recover the exact old bytes from the observed fenced file, then prove the
    # original pre-hold hash. No reconstruction is written to the running node.
    drop=g['read'](g['DROP']);suffix=b'\n\n[Unit]\nConditionPathExists=!'+str(work/'CUTOVER_IN_PROGRESS').encode()+b'\n'
    need(drop.endswith(suffix),'ORIGINAL_START_FENCE_CHANGED')
    old_drop=drop[:-len(suffix)]+b'\n'
    need(sha(old_drop)==m['preimages'][str(g['DROP'])] and g['fenced_drop'](old_drop,work/'CUTOVER_IN_PROGRESS')==drop,
         'ORIGINAL_DROP_PREIMAGE_NOT_RECOVERABLE')
    physical=dict(m,preimages=dict(m['preimages'],**{str(g['DROP']):sha(drop)}))
    previous=g['read_preimages'](physical,oldbase,before_post=True);previous[g['DROP']]=old_drop
    cfg=json.loads(previous[g['CONFIG']]);deployment=json.loads(previous[g['DEPLOY']]);switch=json.loads(previous[g['SWITCH']])
    need(cfg['selected_package_sha256']==m['old_package_sha256'] and cfg['limits']['release_root']==m['old_release'],
         'OLD_SELECTION_CHANGED')
    need(switch['enabled']is True and switch['manage_existing']is True and switch['phase']=='ON'
         and switch['run_id']==m['old_run_id']and switch['package_sha256']==m['old_package_sha256'],'OLD_LIVE_ON_REQUIRED')
    with consumer.connect()as c:
        oldrec,oldrow=g['record'](c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],'RUNNING')
        g['no_pending'](c,m)
        need(c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()==
             (m['old_policy_hash'],),'POLICY_CHANGED_INSPECT')
        need(not c.execute("SELECT 1 FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>?",
             (m['old_run_id'],)).fetchone(),'OTHER_LIVE_SLOT_OCCUPIED')
    need(g['blob'](oldrow[3])==previous[oldbase/'input/binding.json'],'OLD_RECORD_BINDING_BYTES_CHANGED')
    oldrec=consumer._authoritative(oldrec);oldscope=oldrec['account_gate_scope']
    need(oldrec['mode']=='LIVE'and D['encoded']([oldscope[k]for k in('environment','exchange','account_id')])==m['account_scope'],
         'OLD_ACCOUNT_SCOPE_CHANGED')
    previous_selection = None
    if cfg.get('preflight',{}).get('schema') == 'native_live_maintenance_ft11_v1':
        old, _, previous_selection = g['predecessor_runtime'](D['N'], consumer, cfg, oldrec, old_manifest,
                                                              old_profile, deployment, switch)
        g['check_prior_selection'](previous[g['SELECTION']], m['old_package_sha256'], previous_selection)
    else:
        need(g['old_financial_source_matches'](oldscope['source_commit'],deployment['source_commit'],switch['source_commit'],
                                             old_manifest,old_profile,oldrec.get('native_profile_sha256')),
             'OLD_RELEASE_SOURCE_CHANGED')
        old=D['N'].NativeSupervisor(consumer,D['N'].NativeLimits(**cfg['limits']))
    hold=json.loads(originals['BEFORE_POST_PARENT_HELD.json'])
    p0=dict(m=m,work=work,manifest=manifest,profile=profile,D=D,R=D['R'],consumer=consumer,old=old,oldbase=oldbase,
        oldrec=oldrec,oldscope=oldscope,previous=previous,before_post=True,before_post_meta_sha256=meta_pin,
        post_possible=not current or fee is not None,api_adoption_requested=not current or fee is not None,
        entry_closed_at=hold['atUTC'],previous_selection=previous_selection,
        before_post_hold_receipt=originals['BEFORE_POST_PARENT_HELD.json'])
    need(g['read'](work/'CUTOVER_IN_PROGRESS')==g['marker_bytes'](p0),'ORIGINAL_START_MARKER_CHANGED')
    p0['start_fence_marker_bytes']=g['marker_bytes'](p0)
    g['preimages_equal'](p0,fenced=True);g['held_old_management'](p0)
    D['Controller'](root=g['HOME']).intake_ready(receiver_source(p0))
    p0['api']=json.loads(originals['R187_API_LOADED_BEFORE_MINI.json'])
    p0['public']={'state':'ORIGINAL_OWNER_HOLD_RECOVERED_READONLY','old_run':m['old_run_id'],
        'source_commit':m['source_commit'],'api_repeated':False,'parent_or_child_restarted':False}
    if current:
        plan=current_predecessor_plan(g)
        need(oldscope['source_commit']==plan['old_financial_source_commit'],'CURRENT_PLAN_OLD_FINANCIAL_SOURCE_CHANGED')
        if fee is None:
            p0['pre_ready_failure_hashes']={name:sha(originals[name]) for name in CURRENT_PUBLICATION_FAILURES}
            return check_target(g,p0)
        p0['original_fee_publication']=fee
        p0['public']['current_execution_commission']=fee
        ready=json.loads(originals[CURRENT_PUBLICATION_READY])
        if 'publication_until'in ready:
            observed,until,expiry=(
                datetime.fromisoformat(value.replace('Z','+00:00'))
                for value in (fee['observed_at'],ready['publication_until'],fee['valid_until']))
            published=datetime.fromisoformat(ready['atUTC'])
            need(all(stamp.tzinfo is not None for stamp in (observed,published,until,expiry))
                 and observed<=published<until<expiry,'CURRENT_HELD_PUBLICATION_WINDOW_CHANGED')
            p0.update(publication_until=ready['publication_until'], publication_ready_at=published)
    return check_target(g,p0)


def failed_selected_hold_exists():
    return any(os.path.lexists(WORK/name)for name in
        ('ADOPTION_INTENT.json','CUTOVER_IN_PROGRESS','BEFORE_POST_PARENT_HELD.json',
         'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json','R187_HUB_RESUME_FAILED_INSPECT_ONLY.json',
         'R187_HELD_RESUME_INTENT.json','R187_HELD_RESUME_FAILED_INSPECT_ONLY.json'))


def recover_failed_selected_hold(g):
    """Reconstruct the known held UNVERIFIED predecessor; never repeat hold/API.

    EOF does not prove Mini never uploaded. The original receipt lookup and
    exact-package path remain responsible for reusing any durable publication.
    """
    m,meta_pin=g['before_post_meta']();work=Path(m['work'])
    need(work==WORK and g['predecessor_status'](m)=='UNVERIFIED','FAILED_HELD_SCOPE_REQUIRED')
    for name in ('R187_EXACT_PUBLICATION_RECEIVED.json',g['META_NAME'],
                 'PREPARED_NATIVE_LIVE_RUNTIME.json','PREPARATION_RESULT.json','FAILED_POST_INSPECT_ONLY.json',
                 'QUIET_COMMIT_INTENT.json','SQL_COMMITTED.json','SELECTION_COMMITTED.json',
                 'START_FENCE_CLEAR_INTENT.json','FAILED_INSPECT_ONLY.json','APPLIED.json',
                 'R187_HELD_RESUME_INTENT.json','R187_HELD_RESUME_FAILED_INSPECT_ONLY.json'):
        need(not os.path.lexists(work/name),'LATER_HELD_STAGE_EXISTS_INSPECT_NO_REPLAY')
    originals={name:g['read'](work/name,maximum=100000)for name in
        ('ADOPTION_INTENT.json','BEFORE_POST_PARENT_HELD.json',
         'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json','R187_HUB_RESUME_FAILED_INSPECT_ONLY.json')}
    intent,hold,failed,eof=(json.loads(raw)for raw in originals.values())
    need(intent.get('state')=='READ_ONLY_BEFORE_POST_PREPARED_NO_NEW_RUN'
         and all(intent.get(k)==m[v]for k,v in
             (('source_commit','source_commit'),('old_run','old_run_id'),('old_package_sha256','old_package_sha256'))),
         'FAILED_HELD_INTENT_CHANGED')
    need(all(hold.get(k)is True for k in ('old_parent_stopped','old_child_quiet','start_fence_armed'))
         and all(hold.get(k)is False for k in ('old_child_retained','old_new_entries_allowed','new_run_required')),
         'FAILED_HELD_RECEIPT_CHANGED')
    need(failed.get('error_type')=='RuntimeError'and failed.get('possible_post')is True
         and failed.get('api_adoption_requested')is False and failed.get('old_parent_auto_restart')is False
         and eof.get('error_code')=='PUBLICATION_EOF_INSPECT_NO_REPLAY'
         and eof.get('old_parent_auto_restart')is False,'FAILED_HELD_EOF_REQUIRED')
    times=[datetime.fromisoformat(v['atUTC'])for v in (intent,hold,failed,eof)]
    need(all(t.tzinfo is not None for t in times)and times==sorted(times),'FAILED_HELD_TIME_ORDER')
    helper_source(g,'R187_PREPARE_EXACT_CANDIDATE.py')
    manifest,profile=g['verify_release'](m['release'],m['manifest_sha256'],m['source_commit'],m['profile_sha256'])
    old_manifest,old_profile=g['verify_release'](m['old_release'],m['old_manifest_sha256'])
    D=g['modules'](m);consumer=D['ReadOnlyConsumer']();oldbase=g['ROOT']/m['old_package_sha256']
    drop=g['read'](g['DROP']);suffix=b'\n\n[Unit]\nConditionPathExists=!'+str(work/'CUTOVER_IN_PROGRESS').encode()+b'\n'
    need(drop.endswith(suffix),'FAILED_HELD_FENCE_CHANGED');logical=drop[:-len(suffix)]+b'\n'
    need(sha(logical)==m['preimages'][str(g['DROP'])]
         and g['fenced_drop'](logical,work/'CUTOVER_IN_PROGRESS')==drop,'FAILED_HELD_LOGICAL_PREIMAGE_CHANGED')
    physical=dict(m,preimages=dict(m['preimages'],**{str(g['DROP']):sha(drop)}))
    previous=g['read_preimages'](physical,oldbase,before_post=True);previous[g['DROP']]=logical
    cfg=json.loads(previous[g['CONFIG']]);deployment=json.loads(previous[g['DEPLOY']]);switch=json.loads(previous[g['SWITCH']])
    need(cfg['selected_package_sha256']==m['old_package_sha256']and cfg['limits']['release_root']==m['old_release'],
         'OLD_SELECTION_CHANGED')
    need(switch['enabled']is True and switch['manage_existing']is True and switch['phase']=='ON'
         and switch['run_id']==m['old_run_id']and switch['package_sha256']==m['old_package_sha256'],'OLD_LIVE_ON_REQUIRED')
    with consumer.connect()as c:
        oldrec,oldrow=g['record'](c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],'UNVERIFIED')
        g['no_pending'](c,m)
        need(c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()==
             (m['old_policy_hash'],),'POLICY_CHANGED_INSPECT')
        need(not c.execute("SELECT 1 FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>?",
             (m['old_run_id'],)).fetchone(),'OTHER_LIVE_SLOT_OCCUPIED')
    need(g['blob'](oldrow[3])==previous[oldbase/'input/binding.json'],'OLD_RECORD_BINDING_BYTES_CHANGED')
    oldrec=consumer._authoritative(oldrec);scope=oldrec['account_gate_scope']
    need(oldrec['mode']=='LIVE'and D['encoded']([scope[k]for k in('environment','exchange','account_id')])==m['account_scope'],
         'OLD_ACCOUNT_SCOPE_CHANGED')
    need(g['old_financial_source_matches'](scope['source_commit'],deployment['source_commit'],switch['source_commit'],
                                         old_manifest,old_profile,oldrec.get('native_profile_sha256')),
         'OLD_RELEASE_SOURCE_CHANGED')
    old=D['N'].NativeSupervisor(consumer,D['N'].NativeLimits(**cfg['limits']))
    p0=dict(m=m,work=work,manifest=manifest,profile=profile,D=D,R=D['R'],consumer=consumer,
        old=old,oldbase=oldbase,oldrec=oldrec,oldscope=scope,previous=previous,
        before_post=True,before_post_meta_sha256=meta_pin,post_possible=True,api_adoption_requested=False,
        before_post_hold_receipt=originals['BEFORE_POST_PARENT_HELD.json'],recovered_failed_hold=True)
    need(g['read'](work/'CUTOVER_IN_PROGRESS')==g['marker_bytes'](p0),'ORIGINAL_START_MARKER_CHANGED')
    p0['start_fence_marker_bytes']=g['marker_bytes'](p0)
    p0=check_target(g,p0);g['preimages_equal'](p0,fenced=True);g['held_old_management'](p0)
    p0['flat']=g['old_flat'](p0);p0['venue']=g['venue_flat'](p0)
    p0['public']={'state':'FAILED_SELECTED_HELD_RECOVERED_READONLY','source_commit':m['source_commit'],
        'old_run':m['old_run_id'],'old_package_sha256':m['old_package_sha256'],
        'flat':p0['flat'],'venue':p0['venue'],'completed_hold_reused':True,
        'publication_outcome':'INSPECT_ORIGINAL_RECEIPT_NOT_PROVEN_ABSENT',
        'api_repeated':False,'parent_or_child_restarted':False}
    g['current_execution_commission'](p0)
    return p0



def require_original_fee_carrier(g,p0):
    fee=p0['original_fee_publication']
    name='COMMISSION_CANDIDATE.json' if p0.get('active_prehold_candidate') else 'COMMISSION_CURRENT.json'
    carrier=g['read'](g['ROOT']/'live_sources'/name,maximum=50000)
    need(sha(carrier)==fee['sha256'],'CURRENT_HELD_FEE_CARRIER_CHANGED_INSPECT')


def require_original_fee_current(g,p0):
    require_original_fee_carrier(g,p0)
    fee=p0['original_fee_publication']
    expiry=datetime.fromisoformat(fee['valid_until'].replace('Z','+00:00'))
    need(datetime.now(timezone.utc)<expiry,'CURRENT_HELD_FEE_EXPIRED_INSPECT_NO_REPLAY')

def publish_failed_selected_commission(g,p0):
    """Bind the cutoff to the quote actually replaced by this publication."""
    try:prior=g['read'](g['ROOT']/'live_sources/COMMISSION_CURRENT.json',maximum=50000)
    except FileNotFoundError:prior=None
    before_sha256=None if prior is None else sha(prior)
    fee=g['current_execution_commission'](p0,publish=True)
    cutoff=datetime.now(timezone.utc)
    capture=p0['_current_fee_capture']
    published=capture['raw']
    need(sha(published)==fee['sha256'] and fee['cache_published']
         and capture['before_sha256']==before_sha256,
         'FAILED_SELECTED_FEE_PUBLICATION_CHANGED_INSPECT')
    # PREVIOUS has no cutoff from its own rotation. This publication cannot prove it.
    p0['recovery_commission']=(cutoff,published,{} if prior is None else {before_sha256:prior})


OBSERVING_READY='R187_OBSERVING_PUBLICATION_READY.json'
OBSERVING_FAILURE='R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json'


def coordinator_utc(value):
    """Protected coordinator events use UTC isoformat(); signed wire timestamps use Z."""
    need(type(value) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)',value),
         'ORIGINAL_COORDINATOR_UTC_REQUIRED')
    return datetime.fromisoformat(value.replace('Z','+00:00'))


def unique_observing_receipt(g,opened,until):
    """Compare exact UTC instants; SQLite's date filter only narrows the search."""
    with g['sql'](g['HOME']/'14_ledgers/research_intake_v1/intake.sqlite3')as c:
        rows=c.execute("""SELECT p.digest,p.receipt,e.at FROM events e JOIN packages p ON p.receipt=e.receipt
            WHERE p.producer='research-01' AND e.status='VERIFIED'
            AND julianday(e.at) BETWEEN julianday(?) AND julianday(?)""",(opened.isoformat(),until.isoformat()))
        matches=[(digest,receipt) for digest,receipt,at in rows
                 if opened<=datetime.fromisoformat(at.replace('Z','+00:00'))<until]
        need(len(matches)==1,'ORIGINAL_OBSERVING_RECEIPT_MISSING_OR_AMBIGUOUS')
        digest,receipt=matches[0]
        row=c.execute("SELECT manifest,archive FROM packages WHERE digest=? AND status='VERIFIED'",(digest,)).fetchone()
        need(row is not None and row[1] and receipt=='package-'+digest,'ORIGINAL_OBSERVING_RECEIPT_CHANGED')
    return dict(digest=digest,receipt_id=receipt,archive_sha256=sha(row[1]),expires_at=json.loads(row[0])['expires_at'])


def observing_recovery(g):
    """Reconstruct a terminated pre-HOLD publication under the original transition lock."""
    for name in ('ADOPTION_INTENT.json','CUTOVER_IN_PROGRESS','START_FENCE_ARMED.json','BEFORE_POST_PARENT_HELD.json',
                 'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json','R187_API_LOADED_BEFORE_MINI.json',
                 'R187_CURRENT_RESUME_INTENT.json','R187_CURRENT_RESUME_FAILED_INSPECT_ONLY.json',
                 'R187_EXACT_PUBLICATION_RECEIVED.json',g['META_NAME'],'PREPARATION_RESULT.json',
                 'PREPARED_NATIVE_LIVE_RUNTIME.json','FAILED_POST_INSPECT_ONLY.json','QUIET_COMMIT_INTENT.json',
                 'SQL_COMMITTED.json','SELECTION_COMMITTED.json','START_FENCE_CLEAR_INTENT.json',
                 'FAILED_INSPECT_ONLY.json','APPLIED.json'):
        need(not os.path.lexists(WORK/name),'LATER_STAGE_EXISTS_INSPECT_NO_REPLAY')
    raw=g['read'](WORK/OBSERVING_READY,maximum=100000)
    ready=json.loads(raw)
    failed_raw=g['read'](WORK/OBSERVING_FAILURE,maximum=100000)
    failed=json.loads(failed_raw)
    opened=coordinator_utc(ready['atUTC'])
    until=coordinator_utc(ready['publication_until'])
    stopped=coordinator_utc(failed['atUTC'])
    fee=ready['current_execution_commission']
    need(failed['error_code'] in ('PUBLICATION_EOF_INSPECT_NO_REPLAY','PUBLICATION_TIMEOUT_INSPECT_NO_REPLAY')
         and failed['old_parent_auto_restart'] is False and opened<=stopped<=datetime.now(timezone.utc)
         and opened<until<datetime.fromisoformat(fee['valid_until'].replace('Z','+00:00')),
         'ORIGINAL_OBSERVING_TRANSPORT_FAILURE_REQUIRED')
    p0=prepare_checked(g)
    m=p0['m']
    active=ready.get('entries_closed') is False
    need(ready['state']=='HUB_OBSERVING_READY_FOR_REGISTERED_MINI' and type(ready.get('entries_closed')) is bool
         and active == (p0.get('original_active_child') is not None)
         and ready['parent_stopped'] is False and ready['start_fence_armed'] is False
         and ready['source_commit']==m['source_commit'] and ready['receiver_source_commit']==receiver_source(p0)
         and ready['meta_sha256']==p0['before_post_meta_sha256'] and ready['rule_plan_sha256']==m['expected_probe_plan_sha256']
         and ready['old_run_id']==m['old_run_id'] and observing_predecessor(g,p0)==ready['original'],
         'PREHOLD_READY_IDENTITY_CHANGED')
    need(fee['state']=='CURRENT_EXECUTION_FEE_PUBLISHED' and fee['cache_published'] is True
         and fee['producer_id']=='research-01' and fee['reader_source_commit']==m['source_commit']
         and fee['account_scope']==m['commission_source']['account_scope']
         and set(m['required_execution_commission_pairs'])<=set(fee['obtained_pairs']),
         'CURRENT_HELD_FEE_ORIGINAL_CHANGED')
    # Durable bytes retained from the original protected carrier, recoverable
    # even after CURRENT and PREVIOUS rotate. The name alone grants no provenance.
    if active:
        retained=json.loads(g['read'](WORK/'R187_ACTIVE_CANDIDATE_FEE_ORIGINAL.json',maximum=100000))
        historical=base64.b64decode(retained['body_base64'],validate=True)
        need(retained['sha256']==fee['sha256'],'ORIGINAL_OBSERVING_FEE_CARRIER_CHANGED')
    else:
        historical=g['read'](WORK/'R187_REGISTERED_ORIGINAL_FEE_CARRIER.json',maximum=50000)
    need(sha(historical)==fee['sha256'],'ORIGINAL_OBSERVING_FEE_CARRIER_CHANGED')
    packet=unique_observing_receipt(g,opened,until)
    fresh=p0['_current_fee_capture']['raw']
    p0.update(publication_ready_at=opened,publication_until=ready['publication_until'],prehold_publication=True,
              post_possible=True,original_fee_publication=fee,active_prehold_candidate=active,
              recovery_commission=(until,fresh,{fee['sha256']:historical}))
    exact_receipt(g,p0,packet,record=False)
    answer=dict(state='ORIGINAL_OBSERVING_VERIFIED_RECEIPT_READONLY',before_post_meta_sha256=ready['meta_sha256'],
                current_predecessor_plan_sha256=CURRENT_PREDECESSOR_PLAN_SHA256,old_run=m['old_run_id'],
                source_commit=m['source_commit'],ready=ready,original_ready_sha256=sha(raw),
                original_failure_sha256=sha(failed_raw),packet=packet,financial_write=False)
    return p0,answer


def resume_observing_receipt(g):
    expected=globals().get('_EXPECTED_OBSERVING_READY_SHA256')
    need(type(expected) is str and re.fullmatch('[0-9a-f]{64}',expected),'ORIGINAL_OBSERVING_READY_PIN_REQUIRED')
    packet=read_publication(sys.stdin.fileno())
    with ExitStack() as held:
        with ExitStack() as transition:
            transition.enter_context(g['existing_lock'](g['CFGDIR']/'live_transition.lock'))
            p0,check=observing_recovery(g)
            need(check['original_ready_sha256']==expected,
                 'ORIGINAL_OBSERVING_READY_CHANGED_RECHECK')
            need(check['packet']==packet,'ORIGINAL_OBSERVING_RECEIPT_CHANGED')
            captured=p0['_current_fee_capture']
            g['event'](WORK,'R187_CURRENT_RESUME_INTENT',dict(packet=packet,original_ready_sha256=check['original_ready_sha256'],
                original_failure_sha256=check['original_failure_sha256'],before_post_meta_sha256=p0['before_post_meta_sha256'],
                historical_fee_sha256=p0['original_fee_publication']['sha256'],current_fee_sha256=sha(captured['raw'])))
            g['_CURRENT_RESUME_INTENT_WRITTEN']=True
            need(datetime.now(timezone.utc)<coordinator_utc(captured['packet']['valid_until']),
                 'CURRENT_RESUME_FEE_EXPIRED_INSPECT')
            active=p0.get('active_prehold_candidate') is True
            if not active:
                need(p0['_current_fee_provider'].publish(captured)=='RECEIVED','CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT')
            lock='COMMISSION_CANDIDATE.lock' if active else 'COMMISSION_CURRENT.lock'
            with g['existing_lock'](g['ROOT']/'live_sources'/lock):
                require_handoff_fee_carrier(g,p0)
                exact_receipt(g,p0,packet)
                need(observing_predecessor(g,p0)==check['ready']['original'],'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT')
                transition.close()
                held.enter_context(g['hold_before_post'](p0))
                api_adopt(g,p0)
                require_handoff_fee_carrier(g,p0)
                if active:
                    current=g['current_execution_commission'](p0,publish=True,refresh=True)
                    actual=g['read'](g['ROOT']/'live_sources/COMMISSION_CURRENT.json',maximum=50000)
                    need(sha(actual)==current['sha256'] and current['cache_published'] is True,
                         'CANDIDATE_RUNTIME_FEE_PUBLICATION_CHANGED_INSPECT')
                print(json.dumps(dict(state='ORIGINAL_VERIFIED_RECEIPT_HELD',packet=packet,
                      original_ready_sha256=check['original_ready_sha256']),sort_keys=True),flush=True)
        return finish_exact_publication(g,p0,packet)


def require_handoff_fee_carrier(g,p0):
    if p0.get('active_prehold_candidate') and 'recovery_commission' in p0:
        retained=json.loads(g['read'](WORK/'R187_ACTIVE_CANDIDATE_FEE_ORIGINAL.json',maximum=100000))
        raw=base64.b64decode(retained['body_base64'],validate=True)
        need(retained['sha256']==p0['original_fee_publication']['sha256']==sha(raw),
             'ORIGINAL_OBSERVING_FEE_CARRIER_CHANGED')
    elif 'recovery_commission' in p0 and p0.get('prehold_publication'):
        current=g['read'](g['ROOT']/'live_sources/COMMISSION_CURRENT.json',maximum=50000)
        need(current==p0['recovery_commission'][1],'CURRENT_RESUME_FEE_CARRIER_CHANGED_INSPECT')
    else:
        require_original_fee_carrier(g,p0)


def resume_precheck(g):
    applied=WORK/'APPLIED.json'
    if os.path.lexists(applied):
        raw=g['read'](applied,maximum=100000);prior=json.loads(raw)
        need(prior.get('state')=='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','APPLIED_RESULT_UNKNOWN_INSPECT')
        status=json.loads(g['command'](['/usr/local/sbin/qf-live','status']))
        result={'state':'ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY','applied_sha256':sha(raw),
                'current_status':status,'financial_write':False}
        if os.path.lexists(WORK/OBSERVING_READY) and os.path.lexists(WORK/'R187_CURRENT_RESUME_INTENT.json'):
            intent=json.loads(g['read'](WORK/'R187_CURRENT_RESUME_INTENT.json',maximum=100000))
            received=json.loads(g['read'](WORK/'R187_EXACT_PUBLICATION_RECEIVED.json',maximum=100000))
            selection=json.loads(g['read'](WORK/'SELECTION_COMMITTED.json',maximum=100000))
            packet={k:received[k] for k in ('digest','receipt_id','archive_sha256','expires_at')}
            pin=sha(g['read'](WORK/OBSERVING_READY,maximum=100000))
            expected=globals().get('_EXPECTED_OBSERVING_READY_SHA256')
            loaded=prior['business_after']['loaded']
            need((expected is None or expected==pin) and intent['original_ready_sha256']==pin
                 and intent['packet']==packet and loaded['package_sha256']==packet['digest']
                 and loaded['run_id']==selection['new_run']==status.get('run_id') and status.get('phase')=='ON'
                 and status.get('actual_loaded_live') is True,'ORIGINAL_OBSERVING_APPLIED_CHANGED')
            result.update(original_ready_sha256=pin,packet=packet)
        elif globals().get('_EXPECTED_OBSERVING_READY_SHA256') is not None:
            raise RuntimeError('ORIGINAL_OBSERVING_APPLIED_CHANGED')
        return result
    m,_=g['before_post_meta']()
    if 'development_sample' in m:
        if os.path.lexists(WORK/'PREPARATION_RESULT.json') and not os.path.lexists(WORK/'ADOPTION_INTENT.json'):
            return prepared_development_resume(g,m,readonly=True)
        return {'state':'DEVELOPMENT_HANDOFF_INSPECT_ORIGINAL_NO_REPLAY',
                'old_run':m['old_run_id'],'packet':m['development_sample']['packet'],
                'current_status':json.loads(g['command'](['/usr/local/sbin/qf-live','status'])),
                'financial_write':False}
    if os.path.lexists(WORK/OBSERVING_READY) and not os.path.lexists(WORK/'ADOPTION_INTENT.json'):
        if os.path.lexists(WORK/OBSERVING_FAILURE) and CURRENT_PREDECESSOR_PLAN_SHA256 is not None:
            with g['existing_lock'](g['CFGDIR']/'live_transition.lock'):
                return observing_recovery(g)[1]
        raw=g['read'](WORK/'R187_OBSERVING_PUBLICATION_READY.json',maximum=100000)
        ready=json.loads(raw)
        need(ready.get('meta_sha256')==g['_PINNED_BEFORE_POST_META_SHA256'] and
             ready.get('rule_plan_sha256')==m.get('expected_probe_plan_sha256'),'PREHOLD_READY_IDENTITY_CHANGED')
        return {'state':'ORIGINAL_PREHOLD_PUBLICATION_INSPECT_OUTBOX_AND_INTAKE_NO_REPLAY',
                'original_ready_sha256':sha(raw),'publication_opened_at':ready['atUTC'],
                'old_run':m['old_run_id'],'current_status':json.loads(g['command'](['/usr/local/sbin/qf-live','status'])),
                'financial_write':False}
    if m.get('uninitialized_predecessor')is not None:
        if failed_selected_hold_exists():
            with g['existing_lock'](g['CFGDIR']/'live_transition.lock'):
                p0=recover_failed_selected_hold(g)
        else:p0=prepare_checked(g)
        receiver=receiver_source(p0)
        p0['D']['Controller'](root=g['HOME']).intake_ready(receiver)
        with p0['consumer'].connect()as c:
            consumed=[r[0]for r in c.execute("SELECT digest FROM runs WHERE status IN ('STOPPED','RUNNING','STARTING','UNVERIFIED')")]
        return dict(p0['public'],state='FAILED_SELECTED_READONLY_READY_FOR_EXISTING_MINI',
            target_policy=p0['target_policy'],receiver_source_commit=receiver,
            before_post_meta_sha256=p0['before_post_meta_sha256'],operator_sha256=OPERATOR_SHA256,
            financial_write=False,consumed_digests=consumed)
    if CURRENT_PREDECESSOR_PLAN_SHA256 is not None:
        with g['existing_lock'](g['CFGDIR']/'live_transition.lock'):
            p0=recover_held(g)
            if 'pre_ready_failure_hashes' in p0:
                fee=g['current_execution_commission'](p0,refresh=True)
                return dict(p0['public'],state='ORIGINAL_OWNER_HOLD_AWAITS_FIRST_PUBLICATION_READONLY',
                    before_post_meta_sha256=p0['before_post_meta_sha256'],
                    current_predecessor_plan_sha256=CURRENT_PREDECESSOR_PLAN_SHA256,
                    current_execution_commission=fee,financial_write=False)
            if 'publication_until'in p0:
                require_original_fee_carrier(g,p0)
            else:
                require_original_fee_current(g,p0)
    else:
        p0=recover_held(g)
    answer=dict(p0['public'],target_policy=p0['target_policy'],financial_write=False,
                held=ready_frame(g,p0,p0['api']))
    if CURRENT_PREDECESSOR_PLAN_SHA256 is not None:
        answer.update(before_post_meta_sha256=p0['before_post_meta_sha256'],
                      current_predecessor_plan_sha256=CURRENT_PREDECESSOR_PLAN_SHA256)
    return answer


def resume(g):
    """Owner-only continuation after the inspected publication timeout."""
    if os.path.lexists(WORK/'APPLIED.json'):return resume_precheck(g)
    m,_=g['before_post_meta']()
    if 'development_sample' in m:
        return prepared_development_resume(g,m,readonly=False)
    if globals().get('_EXPECTED_OBSERVING_READY_SHA256') is not None:
        need(CURRENT_PREDECESSOR_PLAN_SHA256 is not None and os.path.lexists(WORK/OBSERVING_READY)
             and os.path.lexists(WORK/OBSERVING_FAILURE) and not os.path.lexists(WORK/'ADOPTION_INTENT.json'),
             'ORIGINAL_OBSERVING_RESUME_PHASE_CHANGED')
    if os.path.lexists(WORK/OBSERVING_READY) and not os.path.lexists(WORK/'ADOPTION_INTENT.json'):
        if os.path.lexists(WORK/OBSERVING_FAILURE) and CURRENT_PREDECESSOR_PLAN_SHA256 is not None:
            return resume_observing_receipt(g)
        return resume_precheck(g)
    if m.get('uninitialized_predecessor')is not None:
        recovered=failed_selected_hold_exists()
        p0=None if recovered else prepare_checked(g)
        if not recovered:p0['D']['Controller'](root=g['HOME']).intake_ready(receiver_source(p0))
        context=g['existing_lock'](g['CFGDIR']/'live_transition.lock')if recovered else g['hold_before_post'](p0)
        with context as held:
            if recovered:
                p0=recover_failed_selected_hold(g);p0['transition_fd']=held
                p0['D']['Controller'](root=g['HOME']).intake_ready(receiver_source(p0))
                g['window']()
                g['event'](WORK,'R187_HELD_RESUME_INTENT',p0['public'])
                held=p0
            # The existing Mini is already publishing. No API/Host/sign replay.
            if 'commission_source'in m:
                publish_failed_selected_commission(g,p0)
            p0['post_possible']=True
            print(json.dumps(ready_frame(g,p0,None),sort_keys=True),flush=True)
            packet=read_publication(sys.stdin.fileno())
            exact_receipt(g,p0,packet);result=prepare_exact(g,packet,p0=p0)
            bind_dynamic_meta(g,p0,packet,result)
            loaded=g['finish_after_post'](g['prepare'](held=held),held['transition_fd'])
            return {'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','loaded':loaded}
    with g['existing_lock'](g['CFGDIR']/'live_transition.lock')as transition_fd:
        p0=recover_held(g);g['window']()
        current=CURRENT_PREDECESSOR_PLAN_SHA256 is not None
        first_publication=current and 'pre_ready_failure_hashes' in p0
        if current:
            need(globals().get('_EXPECTED_FIRST_PUBLICATION',False) is first_publication,
                 'CURRENT_RESUME_PHASE_CHANGED_RECHECK')
        if first_publication:
            p0['transition_fd']=transition_fd
            publish_current_ready(g,p0)
            return complete_first_publication(g,p0,p0['api'])
        timed='publication_until'in p0
        if current:
            packet=read_publication(sys.stdin.fileno())
            check_fee=require_original_fee_carrier if timed else require_original_fee_current
            check_fee(g,p0)
            exact_receipt(g,p0,packet,record=False)
            g['event'](WORK,'R187_CURRENT_RESUME_INTENT',p0['public'])
            g['_CURRENT_RESUME_INTENT_WRITTEN']=True
        elif not os.path.lexists(WORK/'R187_RESUME_INTENT.json'):
            g['event'](WORK,'R187_RESUME_INTENT',p0['public'])
        elif not os.path.lexists(WORK/'R187_RESUME_R254_INTENT.json'):
            g['event'](WORK,'R187_RESUME_R254_INTENT',p0['public'])
        else:g['event'](WORK,'R187_RESUME_R258_INTENT',p0['public'])
        p0['transition_fd']=transition_fd
        if not current and 'commission_source'in m:
            g['current_execution_commission'](p0,publish=True)
        print(json.dumps(ready_frame(g,p0,p0['api']),sort_keys=True),flush=True)
        if current:check_fee(g,p0)
        else:packet=read_publication(sys.stdin.fileno())
        exact_receipt(g,p0,packet);result=prepare_exact(g,packet,p0=p0)
        if timed:require_original_fee_carrier(g,p0)
        bind_dynamic_meta(g,p0,packet,result)
        loaded=g['finish_after_post'](g['prepare'](held=p0),transition_fd)
        return {'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','loaded':loaded}


def precheck(g,*,allow_flat_wait=False):
    try:
        p0=prepare_checked(g,allow_exposure=True)if allow_flat_wait else prepare_checked(g)
    except RuntimeError as error:
        if not allow_flat_wait or str(error)!='READONLY_LOCAL_CHANGED_RECHECK':raise
        # One complete fresh read, including Gate/source/worker/permissions.
        # A second failure propagates; this never retries the financial handoff.
        p0=prepare_checked(g,allow_exposure=True)
    state='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION'
    if allow_flat_wait and any(p0['wait_counts'].values()):
        state='BEFORE_POST_READONLY_WAIT_FLAT_NO_HOLD_NO_SIGN_NO_ADOPTION'
    result={'state':state,
        'operator_sha256':OPERATOR_SHA256,'meta_sha256':p0['before_post_meta_sha256'],'work':str(WORK),
        'current_predecessor_plan_sha256':CURRENT_PREDECESSOR_PLAN_SHA256,
        'public':p0['public'],'target_policy':p0['target_policy'],
        'profile_sha256':target(p0)['profile_sha256'],'standby_profile_sha256':target(p0)['standby_profile_sha256'],
        'new_run_required':False,'financial_write':False,'parent_stopped':False}
    if 'development_sample' in p0['m']:
        sample=p0['m']['development_sample'];packet=sample['packet']
        publication_current(packet)
        exact_receipt(g,p0,packet,record=False)
        result['development_received']=dict(digest=packet['digest'],expires_at=packet['expires_at'])
        if 'preparation_sha256' in sample:
            prepared=read_prepared_development(g,sample,target(p0))
            result['development_prepared']=dict(run_id=prepared['run_id'],record_sha256=prepared['record_sha256'])
    if (p0['m'].get('expected_probe_plan_sha256') or 'development_sample' in p0['m']) and state=='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION':
        result['observing_predecessor']=observing_predecessor(g,p0)
    if allow_flat_wait:result.update(wait_counts=p0['wait_counts'],observed_at=p0['venue']['observed_at'])
    return result


def api_adopt(g,p0):
    if 'receiver_source_commit'in p0['m']:
        receiver=receiver_source(p0)
        p0['D']['Controller'](root=g['HOME']).intake_ready(receiver)
        g['held_old_management'](p0)
        answer={'state':'API_RECEIVER_ALREADY_LOADED','source_commit':receiver,'api_adoption_performed':False}
        g['event'](WORK,'R187_API_LOADED_BEFORE_MINI',dict(answer,intake_ready_passed=True))
        return answer
    path,_raw=helper_source(g,'R187_API_ADOPT_FIXED_CANDIDATE.py')
    argv=[sys.executable,'-I','-B',str(path)]
    # The original fixed helper's stdout never enters the engineering protocol.
    stdout=WORK/'R187_API_ADOPT_COORDINATOR.stdout';stderr=WORK/'R187_API_ADOPT_COORDINATOR.stderr'
    def exclusive(name):return os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    p0['api_adoption_requested']=True
    with os.fdopen(exclusive(stdout),'wb')as out,os.fdopen(exclusive(stderr),'wb')as err:
        result=subprocess.run(argv,stdout=out,stderr=err,timeout=180,
            env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'})
        out.flush();os.fsync(out.fileno());err.flush();os.fsync(err.fileno())
    g['sync_directory'](WORK)
    raw=g['read'](stdout,maximum=250000);lines=[line for line in raw.splitlines()if line.strip()]
    need(result.returncode==0 and len(lines)==1,'API_HELPER_RESULT_UNKNOWN_INSPECT')
    answer=json.loads(lines[0])
    need(answer.get('state')=='API_RECEIVER_ADOPTED'and answer.get('source_commit')==FIXED['source_commit'],
        'API_NOT_ADOPTED_INSPECT')
    p0['D']['Controller'](root=g['HOME']).intake_ready(FIXED['source_commit'])
    g['held_old_management'](p0)
    g['event'](WORK,'R187_API_LOADED_BEFORE_MINI',{'state':answer['state'],'source_commit':answer['source_commit'],
        'api_pid':answer['api_pid'],'helper_stdout_sha256':sha(raw),'intake_ready_passed':True})
    return answer


def ready_frame(g,p0,api):
    raw=g['read'](WORK/'BEFORE_POST_PARENT_HELD.json',maximum=100000)
    need(raw==p0['before_post_hold_receipt'],'HOLD_ORIGINAL_CHANGED')
    original=json.loads(raw)
    # Current observations, not invented readiness booleans.
    g['held_old_management'](p0)
    fixed=target(p0)
    receiver=receiver_source(p0)
    p0['D']['Controller'](root=g['HOME']).intake_ready(receiver)
    if p0['m'].get('uninitialized_predecessor')is not None:
        answer={'state':'HUB_HELD_READY_FOR_EXISTING_MINI','source_commit':fixed['source_commit'],
            'old_run_id':p0['m']['old_run_id'],'parent_stopped':original['old_parent_stopped'],
            'child_quiet':original.get('old_child_quiet'),'child_managing':original['old_child_retained'],
            'entries_closed':original['old_new_entries_allowed']is False,
            'start_fence_armed':original['start_fence_armed'],
            'receiver_source_commit':receiver,'intake_ready':True}
        need(answer['child_managing']is False and all(answer[k]is True for k in
            ('parent_stopped','child_quiet','entries_closed','start_fence_armed','intake_ready')),
            'FAILED_HUB_HOLD_NOT_CONFIRMED_INSPECT')
        if 'commission_source'in p0['m']:
            answer['current_execution_commission']=p0['public']['current_execution_commission']
        return answer
    answer={'state':'HUB_HELD_READY_FOR_MINI','source_commit':fixed['source_commit'],
        'old_run_id':p0['m']['old_run_id'],'parent_stopped':original['old_parent_stopped'],
        'child_managing':original['old_child_retained'],'entries_closed':original['old_new_entries_allowed']is False,
        'start_fence_armed':original['start_fence_armed'],
        'receiver_source_commit':receiver,
        'api_candidate_loaded':api['state']in('API_RECEIVER_ADOPTED','API_RECEIVER_ALREADY_LOADED')and api['source_commit']==receiver}
    need(all(answer[k]is True for k in('parent_stopped','child_managing','entries_closed','start_fence_armed','api_candidate_loaded')),
        'HUB_HOLD_NOT_CONFIRMED_INSPECT')
    if 'commission_source'in p0['m']:
        answer['current_execution_commission']=p0['public']['current_execution_commission']
    if 'publication_until'in p0:
        answer['publication_until']=p0['publication_until']
    return answer


def read_publication(fd,timeout=INPUT_TIMEOUT_SECONDS):
    """Exactly one small JSON line, bounded even when a sender omits newline."""
    deadline=time.monotonic()+timeout;raw=bytearray()
    while b'\n'not in raw:
        remaining=deadline-time.monotonic()
        need(remaining>0,'PUBLICATION_TIMEOUT_INSPECT_NO_REPLAY')
        readable,_,_=select.select([fd],[],[],remaining)
        need(readable,'PUBLICATION_TIMEOUT_INSPECT_NO_REPLAY')
        part=os.read(fd,4097-len(raw));need(part,'PUBLICATION_EOF_INSPECT_NO_REPLAY');raw.extend(part)
        need(len(raw)<=4096,'PUBLICATION_INPUT_BOUND')
    line,tail=bytes(raw).split(b'\n',1);need(not tail.strip(),'ONE_PUBLICATION_JSON_ONLY')
    value=json.loads(line)
    publication_current(value)
    return value


def validate_publication_fields(value):
    need(type(value)is dict and set(value)=={'digest','receipt_id','archive_sha256','expires_at'},'FIXED_PUBLICATION_FIELDS_ONLY')
    for key in('digest','archive_sha256'):need(type(value[key])is str and re.fullmatch('[0-9a-f]{64}',value[key]),'PUBLICATION_HASH_REQUIRED')
    need(value['receipt_id']=='package-'+value['digest'],'PUBLICATION_RECEIPT_BINDING')
    need(type(value['expires_at'])is str and value['expires_at'].endswith('Z'),'PUBLICATION_UTC_REQUIRED')


def publication_current(value):
    validate_publication_fields(value)
    need(datetime.now(timezone.utc)<datetime.fromisoformat(value['expires_at'].replace('Z','+00:00')),'PUBLICATION_EXPIRED')


def exact_receipt(g,p0,packet,*,record=True):
    timed='publication_until'in p0
    recovery=p0.get('recovery_commission')
    with g['sql'](g['HOME']/'14_ledgers/research_intake_v1/intake.sqlite3')as c:
        rows=c.execute('SELECT receipt,status,manifest,archive FROM packages WHERE digest=?',(packet['digest'],)).fetchall()
        old_rows=(c.execute('SELECT receipt,status,manifest FROM packages WHERE digest=?',
                            (p0['m']['old_package_sha256'],)).fetchall()
                  if p0.get('active_prehold_candidate') else None)
        if timed or recovery is not None:
            stamps=c.execute('SELECT at FROM events WHERE receipt=? AND status=? ORDER BY id LIMIT 2',
                             (packet['receipt_id'],'VERIFIED')).fetchall()
            key=c.execute('SELECT pubkey FROM producers WHERE producer=?',('research-01',)).fetchone()
    need(len(rows)==1,'EXACT_RECEIPT_MISSING_OR_DUPLICATED')
    receipt,status,manifest_raw,archive=rows[0]
    need(receipt==packet['receipt_id']and status=='VERIFIED'and archive and sha(archive)==packet['archive_sha256'],
        'EXACT_RECEIPT_ARCHIVE_CHANGED')
    manifest=json.loads(g['blob'](manifest_raw))
    need(p0['D']['identity_hash'](manifest)==packet['digest']and manifest['expires_at']==packet['expires_at']
        and manifest['producer_id']=='research-01','EXACT_SIGNED_MANIFEST_CHANGED')
    p0['D']['validate_manifest'](manifest)
    fee=p0.get('original_fee_publication')
    if fee is not None or recovery is not None:
        signed,files=p0['D']['unpack'](archive)
        p0['D']['validate_contents'](manifest,files)
        evidence=json.loads(files['evidence.json'])
        need(signed==manifest and (fee is None or evidence.get('execution_fee_basis')==fee['sha256']),
             'ORIGINAL_PUBLICATION_FEE_CHANGED_INSPECT')
        if p0.get('active_prehold_candidate'):
            predecessor=evidence.get('active_handoff_predecessor')
            need(type(predecessor) is dict and len(old_rows)==1,'ACTIVE_PREDECESSOR_ORIGINAL_MISSING')
            old_receipt,old_status,old_raw=old_rows[0]
            old_manifest=json.loads(g['blob'](old_raw))
            need(set(predecessor)=={'checkpoint_id','prepared_sha256','manifest_sha256','receipt_sha256',
                                    'expires_at','handoff','not_before'}
                 and all(type(predecessor.get(k)) is str and re.fullmatch('[0-9a-f]{64}',predecessor[k])
                         for k in ('checkpoint_id','prepared_sha256','manifest_sha256','receipt_sha256'))
                 and old_status=='VERIFIED' and old_receipt=='package-'+p0['m']['old_package_sha256']
                 and p0['D']['identity_hash'](old_manifest)==p0['m']['old_package_sha256']
                 and predecessor.get('handoff')=='ACTIVE_CONFIRMED_V1'
                 and predecessor.get('manifest_sha256')==p0['m']['old_package_sha256']
                 and predecessor.get('expires_at')==old_manifest['expires_at']==p0['oldrec']['expires_at']
                 and predecessor.get('not_before')==old_manifest['generated_at'],
                 'ACTIVE_PREDECESSOR_IDENTITY_CHANGED')
    proof={}
    if recovery is not None:
        from executor.current_commission import quotes,read_policy
        need(len(stamps)==1 and key is not None,'CURRENT_ORIGINAL_VERIFIED_EVENT_REQUIRED')
        p0['D']['verify'](manifest,key[0])
        received=datetime.fromisoformat(stamps[0][0].replace('Z','+00:00'))
        generated,expires=(datetime.fromisoformat(manifest[k].replace('Z','+00:00'))
                           for k in ('generated_at','expires_at'))
        now=datetime.now(timezone.utc)
        need(received.tzinfo is not None and generated<=received<=now<expires,
             'FAILED_SELECTED_RECEIPT_TIME_INSPECT')
        cutoff,published,retained=recovery
        basis=evidence.get('execution_fee_basis')
        need(isinstance(basis,str),'FAILED_SELECTED_FEE_ORIGINAL_MISSING_INSPECT')
        historical=basis!=sha(published)
        source=retained.get(basis) if historical else published
        need(source is not None and (not historical or received<cutoff),
             'FAILED_SELECTED_FEE_ORIGINAL_MISSING_INSPECT')
        pairs=json.loads(files['config_fragment.json'])['pairs']
        required=p0['m'].get('required_execution_commission_pairs')
        need(required is None or set(pairs)==set(required),'CURRENT_RECEIPT_REQUIRED_COMMISSION_PAIRS_CHANGED')
        policy=read_policy(evidence.get('execution_commission_read'),
            producer=manifest['producer_id'],scope=p0['m']['commission_source']['account_scope'],pairs=pairs)
        need(policy['reader_source_commit']==p0['m']['source_commit']
             and set(quotes(source,policy,at=received.isoformat()))==set(pairs),
             'CURRENT_RECEIPT_RUNTIME_QUOTE_BINDING')
        need(set(quotes(published,policy,at=now.isoformat()))==set(pairs),
             'FAILED_SELECTED_CURRENT_FEE_COVERAGE_INSPECT')
        p0['receipt_commission_policy']=policy
        proof.update(verified_at=received.isoformat(),execution_fee_basis=basis,
                     recovery_commission='HISTORICAL' if historical else 'PUBLISHED',
                     runtime_commission=policy['mode'])
    if timed:
        need(fee is not None and len(stamps)==1 and key is not None,'CURRENT_ORIGINAL_VERIFIED_EVENT_REQUIRED')
        received=datetime.fromisoformat(stamps[0][0].replace('Z','+00:00'))
        expiry=datetime.fromisoformat(fee['valid_until'].replace('Z','+00:00'))
        now=datetime.now(timezone.utc)
        need(received.tzinfo is not None and expiry.tzinfo is not None
             and p0['publication_ready_at']<=received<expiry and received<=now,
             'CURRENT_RECEIPT_OUTSIDE_ORIGINAL_FEE_WINDOW')
        p0['D']['verify'](manifest,key[0])
        # Historical capture proves this receipt only. The adopted package must
        # separately require the existing fresh Root quote for each live entry.
        from executor.current_commission import read_policy
        pairs=json.loads(files['config_fragment.json'])['pairs']
        required_pairs = p0['m'].get('required_execution_commission_pairs')
        need(required_pairs is None or set(pairs) == set(required_pairs),
             'CURRENT_RECEIPT_REQUIRED_COMMISSION_PAIRS_CHANGED')
        policy=read_policy(evidence.get('execution_commission_read'),
            producer=manifest['producer_id'],scope=fee['account_scope'],pairs=pairs)
        need(policy['reader_source_commit']==fee['reader_source_commit']==p0['m']['source_commit']
             and set(pairs)<=set(fee['obtained_pairs']),'CURRENT_RECEIPT_RUNTIME_QUOTE_BINDING')
        if p0.get('prehold_publication'):
            from executor.live_first_entry_v1 import verified_probe_candidate
            from producer.contract_v1 import utc
            pin=p0['m']['expected_probe_plan_sha256']
            plan,prereg,registration=p0['consumer']._probe_originals(pin,now)
            if recovery is not None:
                from executor.current_commission import REGISTERED_RULE_FEES
                need(policy['mode']==REGISTERED_RULE_FEES and policy['plan_sha256']==pin
                     and policy['plan_valid_until']==plan['end'] and utc(manifest['expires_at'])<=utc(plan['end']),
                     'ORIGINAL_OBSERVING_REGISTERED_FEE_POLICY_CHANGED')
            signed_at=utc(manifest['generated_at'])
            need(p0['publication_ready_at'].replace(microsecond=0)<=signed_at<=received and
                 received<coordinator_utc(p0['publication_until']) and registration['plan_sha256']==pin,
                 'REGISTERED_PUBLICATION_OUTSIDE_ORIGINAL_WINDOW')
            verified_probe_candidate(files,plan,prereg,signed_at,utc(registration['registered_at']))
        p0['receipt_commission_policy']=policy
        proof.update(verified_at=received.isoformat(),execution_fee_basis=fee['sha256'],
                     historical_quote_expired=now>=expiry,runtime_commission=policy['mode'])
    if record:g['event'](WORK,'R187_EXACT_PUBLICATION_RECEIVED',
                         dict(packet,producer_id=manifest['producer_id'],**proof))
    return manifest


def read_prepared_development(g,sample,fixed):
    """Read the exact earlier prepare result. The operator still revalidates the live plan."""
    raw=g['read'](WORK/'PREPARATION_RESULT.json',maximum=100000)
    need(sha(raw)==sample['preparation_sha256'],'DEVELOPMENT_PREPARATION_ORIGINAL_CHANGED')
    result=json.loads(raw)
    packet=sample['packet']
    record=result['record'];admission=record.get('live_entry_admission',{})
    need(result['state']=='UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED'
         and result['work']==str(WORK) and result['source_commit']==fixed['source_commit']
         and result['profile_sha256']==record['native_profile_sha256']==fixed['profile_sha256']
         and result['package_sha256']==record['package_sha256']==packet['digest']
         and result['run_id']==record['run_id']
         and result['receipt_id']==record['receipt_id']==packet['receipt_id']
         and result['archive_sha256']==packet['archive_sha256'] and record['expires_at']==packet['expires_at']
         and admission.get('kind')=='FROZEN_DEVELOPMENT_MINIMUM_V1'
         and admission.get('original_sha256')==sample['evaluation_sha256']
         and re.fullmatch('[0-9a-f]{64}',result.get('development_receipt_sha256','')) is not None
         and admission.get('receipt_sha256')==result['development_receipt_sha256'],
         'DEVELOPMENT_PREPARATION_BINDING_CHANGED')
    return result


def prepare_exact(g,packet,*,p0=None):
    fixed=target(p0)if p0 is not None else FIXED
    extra={}
    if p0 is not None and (p0['m'].get('uninitialized_predecessor')is not None or 'receiver_source_commit'in p0['m']):
        extra={'target':{k:fixed[v]for k,v in (('release','release'),('source','source_commit'),
                ('manifest','manifest_sha256'),('profile','profile_sha256'))},
            ('predecessor'if p0['m'].get('uninitialized_predecessor')is not None else'current'):
                {k:p0['m'][k]for k in ('old_package_sha256','old_run_id','old_record_sha256')}}
        extra['expected_archive_sha256']=packet['archive_sha256']
    if p0 is not None and 'commission_source'in p0['m']:
        extra['commission_source']=p0['m']['commission_source']
    if p0 is not None and 'required_execution_commission_pairs'in p0['m']:
        extra['required_execution_commission_pairs']=p0['m']['required_execution_commission_pairs']
    if p0 is not None and 'expected_probe_plan_sha256'in p0['m']:
        extra['expected_probe_plan_sha256']=p0['m']['expected_probe_plan_sha256']
    if p0 is not None and 'development_sample' in p0['m']:
        sample=p0['m']['development_sample']
        need(packet==sample['packet'],'EXACT_DEVELOPMENT_PUBLICATION_CHANGED')
        if 'preparation_sha256' in sample:
            return read_prepared_development(g,sample,fixed)
        extra['development_evaluation_sha256']=sample['evaluation_sha256']
    path,raw=helper_source(g,'R187_PREPARE_EXACT_CANDIDATE.py')
    namespace={'__name__':'r187_exact_prepare_helper','__file__':str(path)}
    exec(compile(raw,str(path),'exec'),namespace)
    result=namespace['prepare_exact_unselected'](packet['digest'],str(WORK),**extra)
    need(result['state']=='UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED'and result['source_commit']==fixed['source_commit'],
        'EXACT_PREPARATION_NOT_PROVEN')
    need(result['package_sha256']==packet['digest']and result['receipt_id']==packet['receipt_id']
        and result['archive_sha256']==packet['archive_sha256']and result['record']['expires_at']==packet['expires_at'],
        'EXACT_PREPARATION_RECEIPT_CHANGED')
    return result


def bind_dynamic_meta(g,p0,packet,result):
    fixed=target(p0)
    scope=result['record']['account_gate_scope'];policy=p0['D']['validate_policy'](p0['D']['policy_for'](scope))
    expected=p0['target_policy']
    need(policy==expected and scope['source_commit']==fixed['source_commit'],'FIXED_FINANCIAL_POLICY_OR_SOURCE_CHANGED')
    need(result['profile_sha256']==fixed['profile_sha256'],'EXACT_PREPARATION_PROFILE_CHANGED')
    if 'receipt_commission_policy'in p0:
        need(result['record'].get('execution_commission_read')==p0['receipt_commission_policy'],
             'PREPARED_RUNTIME_QUOTE_POLICY_CHANGED')
    standby_pin=sha(g['read'](Path(fixed['standby'])/'live-profile.json',maximum=16384))
    need(standby_pin==fixed['standby_profile_sha256'],'PARKED_PROFILE_CHANGED')
    keys=('old_release','old_manifest_sha256','old_package_sha256','old_run_id','old_record_sha256','account_scope','old_policy_hash')
    m={k:p0['m'][k]for k in keys}
    m['receiver_source_commit']=receiver_source(p0)
    m.update({k:fixed[k]for k in ('source_commit','tag','release','standby','manifest_sha256','profile_sha256','standby_profile_sha256')})
    if 'standby_manifest_sha256'in fixed:
        m['standby_manifest_sha256']=fixed['standby_manifest_sha256']
    if p0['m'].get('uninitialized_predecessor')is not None:
        m['uninitialized_predecessor']=p0['m']['uninitialized_predecessor']
    if 'commission_source'in p0['m']:m['commission_source']=p0['m']['commission_source']
    for key in('package_sha256','run_id','producer_id','receipt_id','archive_sha256','record_sha256',
               'new_prepared_at','new_runtime_sha256','new_state_image'):m[key]=result[key]
    # record_sha256 is the helper's actual runs BLOB hash, not result.record re-encoded.
    m.update(ready=True,work=str(WORK),operator_sha256=OPERATOR_SHA256,new_policy_hash=p0['D']['digest'](policy))
    m['preimages']={str(path):(None if raw is None else sha(raw))for path,raw in p0['previous'].items()}
    base=g['ROOT']/packet['digest'];binding=base/'input/binding.json';worker=base/'control/owner_live_switch.json'
    need(not os.path.lexists(worker),'NEW_WORKER_SWITCH_ALREADY_EXISTS_INSPECT')
    m['preimages'][str(binding)]=sha(g['read'](binding));m['preimages'][str(worker)]=None
    need(m['preimages'][str(binding)]==result['record_sha256'],'NEW_BINDING_AND_RUN_BLOB_DIFFER')
    name=Path(g['META_NAME']).stem;g['event'](WORK,name,m)
    meta_raw=g['read'](WORK/g['META_NAME'],maximum=100000)
    g['_PINNED_META_SHA256']=sha(meta_raw)
    return m


def publish_current_ready(g,p0):
    # The precheck is read-only. Use a fresh original for the signing window.
    first_after_failure='pre_ready_failure_hashes' in p0
    fee=(g['current_execution_commission'](p0,refresh=True) if first_after_failure
         else g['current_execution_commission'](p0,publish=True,refresh=True))
    now=datetime.now(timezone.utc)
    expiry=datetime.fromisoformat(fee['valid_until'].replace('Z','+00:00'))
    reserve=timedelta(seconds=PUBLICATION_RECOVERY_RESERVE_SECONDS)
    until=min(now+timedelta(seconds=INPUT_TIMEOUT_SECONDS),expiry-reserve)
    need(until-now>reserve,'CURRENT_PUBLICATION_WINDOW_EXHAUSTED_BEFORE_READY')
    p0['publication_until']=until.isoformat()
    originals={name:sha(g['read'](WORK/name,maximum=100000)) for name in CURRENT_PUBLICATION_ORIGINALS}
    ready={'originals':originals,'publication_until':p0['publication_until'],
           'before_post_meta_sha256':p0['before_post_meta_sha256']}
    if first_after_failure:
        hashes=p0['pre_ready_failure_hashes']
        intent={'before_post_meta_sha256':p0['before_post_meta_sha256'],
                'pre_ready_failure_hashes':hashes,'fee_sha256':fee['sha256'],
                'publication_until':p0['publication_until']}
        g['event'](WORK,Path(CURRENT_FIRST_PUBLICATION_INTENT).stem,intent)
        intent_raw=g['read'](WORK/CURRENT_FIRST_PUBLICATION_INTENT,maximum=100000)
        ready.update(pre_ready_failure_hashes=hashes,first_publication_intent_sha256=sha(intent_raw))
        # Publish the exact complete capture made by the original frozen operator.
        # Its public publish mode may recapture silently if that quote has expired.
        captured=p0['_current_fee_capture']
        need(sha(captured['raw'])==intent['fee_sha256']
             and captured['packet']['valid_until']==fee['valid_until']
             and datetime.now(timezone.utc)<until-reserve,
             'CURRENT_FIRST_PUBLICATION_WINDOW_OR_CAPTURE_CHANGED')
        provider=p0['_current_fee_provider']
        need(provider.publish(captured)=='RECEIVED','CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT')
        need(datetime.now(timezone.utc)<until-reserve,'CURRENT_PUBLICATION_WINDOW_EXHAUSTED_BEFORE_READY')
        fee=dict(fee,state='CURRENT_EXECUTION_FEE_PUBLISHED',cache_published=True)
        p0['public']['current_execution_commission']=fee
    ready['commission']=fee
    g['event'](WORK,Path(CURRENT_PUBLICATION_READY).stem,ready)
    ready=json.loads(g['read'](WORK/CURRENT_PUBLICATION_READY,maximum=100000))
    p0['publication_ready_at']=datetime.fromisoformat(ready['atUTC'])
    p0['original_fee_publication']=fee


def complete_first_publication(g,p0,api):
    # A durable READY always requires checking the original receipt after interruption.
    p0['post_possible']=True
    print(json.dumps(ready_frame(g,p0,api),sort_keys=True),flush=True)
    if 'publication_until'in p0:
        until=datetime.fromisoformat(p0['publication_until'])
        remaining=(until-datetime.now(timezone.utc)).total_seconds()
        need(remaining>0,'PUBLICATION_TIMEOUT_INSPECT_NO_REPLAY')
        packet=read_publication(sys.stdin.fileno(),timeout=remaining)
        require_original_fee_carrier(g,p0)
    else:
        packet=read_publication(sys.stdin.fileno())
    exact_receipt(g,p0,packet)
    return finish_exact_publication(g,p0,packet)


def finish_exact_publication(g,p0,packet):
    result=prepare_exact(g,packet,p0=p0)
    if 'publication_until'in p0:require_handoff_fee_carrier(g,p0)
    bind_dynamic_meta(g,p0,packet,result)
    p=g['prepare'](held=p0)
    loaded=g['finish_after_post'](p,p0['transition_fd'])
    return {'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','loaded':loaded}


def predecessor_identity(g,p0):
    """Verify the selected run and its services without a second account read."""
    m=p0['m'];now=datetime.now(timezone.utc)
    active=(p0['previous_selection'] is None and p0['old'].maintenance is None
            and datetime.fromisoformat(p0['oldrec']['expires_at'].replace('Z','+00:00'))>now)
    need(active or (p0['previous_selection'] is not None and p0['old'].maintenance
         and datetime.fromisoformat(p0['oldrec']['expires_at'].replace('Z','+00:00'))<=now),
         'EXPIRED_MANAGEMENT_ONLY_PREDECESSOR_REQUIRED')
    g['preimages_equal'](p0)
    child=(g['active_child'](p0['old'],p0['oldrec']) if active
           else g['maintenance_child'](p0['old'],p0['oldrec']))
    need(child==p0['original_active_child' if active else 'original_child'],
         'ACTIVE_CHILD_CHANGED_BEFORE_PUBLICATION' if active else 'MAINTENANCE_CHILD_CHANGED_BEFORE_PUBLICATION')
    status=json.loads(g['command'](['/usr/local/sbin/qf-live','status']))
    need(status.get('phase')=='ON' and status.get('actual_loaded_live') is True
         and status.get('run_id')==m['old_run_id'] and status.get('reconciliation')=='PASS'
         and status.get('new_entries_allowed') is active
         and status.get('live_maintenance_sha256')==p0['old'].maintenance,
         'ORIGINAL_MANAGEMENT_OBSERVATION_REQUIRED')
    parent=g['command'](['/usr/bin/systemctl','show',g['PARENT'],'--property=ActiveState,MainPID,InvocationID']).decode()
    fields=dict(line.split('=',1) for line in parent.splitlines())
    need(fields['ActiveState']=='active' and int(fields['MainPID'])>0
         and re.fullmatch('[0-9a-f]{32}',fields['InvocationID']) and fields['InvocationID']!='0'*32,
         'ORIGINAL_OBSERVING_PARENT_REQUIRED')
    return {'parent_invocation':fields['InvocationID'],'parent_pid':int(fields['MainPID']),
            'child':child,'run_id':m['old_run_id'],'package_sha256':m['old_package_sha256']}


def observing_predecessor(g,p0):
    identity=predecessor_identity(g,p0)
    g['old_flat'](p0);g['venue_flat'](p0);g['window']()
    return identity


def publish_with_observing_parent(g,p0):
    """For the registered rule, keep actual account observations until verified intake."""
    with ExitStack() as held:
        with ExitStack() as transition:
            transition.enter_context(g['existing_lock'](g['CFGDIR']/'live_transition.lock'))
            original=observing_predecessor(g,p0)
            receiver=receiver_source(p0)
            p0['D']['Controller'](root=g['HOME']).intake_ready(receiver)
            active=p0.get('original_active_child') is not None
            fee=g['current_execution_commission'](p0,publish=True,refresh=True,
                                                   **({'candidate':True} if active else {}))
            # publish() acquired and released this exact lock. A competing old writer
            # between its return and reacquisition must be detected before READY.
            lock='COMMISSION_CANDIDATE.lock' if active else 'COMMISSION_CURRENT.lock'
            with g['existing_lock'](g['ROOT']/'live_sources'/lock):
                p0['original_fee_publication']=fee
                p0['active_prehold_candidate']=active
                require_original_fee_current(g,p0)
                if active:
                    raw=p0['_candidate_fee_capture']['raw']
                    need(sha(raw)==fee['sha256'],'ORIGINAL_OBSERVING_FEE_CARRIER_CHANGED')
                    g['event'](WORK,'R187_ACTIVE_CANDIDATE_FEE_ORIGINAL',
                               dict(sha256=fee['sha256'],body_base64=base64.b64encode(raw).decode()))
                now=datetime.now(timezone.utc)
                expiry=datetime.fromisoformat(fee['valid_until'].replace('Z','+00:00'))
                reserve=timedelta(seconds=PUBLICATION_RECOVERY_RESERVE_SECONDS)
                until=min(now+timedelta(seconds=INPUT_TIMEOUT_SECONDS),expiry-reserve)
                need(until-now>reserve,'CURRENT_PUBLICATION_WINDOW_EXHAUSTED_BEFORE_READY')
                frame={'state':'HUB_OBSERVING_READY_FOR_REGISTERED_MINI','source_commit':p0['m']['source_commit'],
                       'receiver_source_commit':receiver,'old_run_id':original['run_id'],'original':original,
                       'entries_closed':not active,'parent_stopped':False,'start_fence_armed':False,
                       'rule_plan_sha256':p0['m']['expected_probe_plan_sha256'],
                       'meta_sha256':p0['before_post_meta_sha256'],'publication_until':until.isoformat(),
                       'current_execution_commission':fee}
                g['event'](WORK,'R187_OBSERVING_PUBLICATION_READY',frame)
                ready=json.loads(g['read'](WORK/'R187_OBSERVING_PUBLICATION_READY.json',maximum=100000))
                p0.update(publication_ready_at=datetime.fromisoformat(ready['atUTC']),
                          publication_until=until.isoformat(),prehold_publication=True,post_possible=True)
                print(json.dumps(ready,sort_keys=True),flush=True)
                packet=read_publication(sys.stdin.fileno(),timeout=(until-datetime.now(timezone.utc)).total_seconds())
                require_original_fee_current(g,p0)
                exact_receipt(g,p0,packet)
                need(observing_predecessor(g,p0)==original,'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT')
                # The original hold rechecks the old process, database, venue and exact
                # preimages under the selection and single-bot locks; never hold those
                # locks while the publisher or receiver carries out its own POST.
                transition.close()
                held.enter_context(g['hold_before_post'](p0))
                api_adopt(g,p0)
                # Intake proved timeliness before the hold. Recheck the exact archived
                # carrier here; each later entry requires its own current Root quote.
                require_original_fee_carrier(g,p0)
                if active:
                    # The original parent is held only after an exact receipt.
                    # Capture a fresh runtime quote for the new source; the
                    # signed candidate remains separately pinned for recovery.
                    current=g['current_execution_commission'](p0,publish=True,refresh=True)
                    actual=g['read'](g['ROOT']/'live_sources/COMMISSION_CURRENT.json',maximum=50000)
                    need(sha(actual)==current['sha256'] and current['cache_published'] is True,
                         'CANDIDATE_RUNTIME_FEE_PUBLICATION_CHANGED_INSPECT')
        return finish_exact_publication(g,p0,packet)


def prepared_development_resume(g,original,*,readonly):
    """Resume a verifiably prepared development cutover that never held the old writer."""
    need(original['work']==str(WORK),'PREPARED_DEVELOPMENT_WORK_CHANGED')
    need(globals().get('_EXPECTED_OBSERVING_READY_SHA256') is None
         and not os.path.lexists(WORK/OBSERVING_READY),'PREPARED_DEVELOPMENT_OBSERVING_BRANCH_CONFLICT')
    for name in ('ADOPTION_INTENT.json','CUTOVER_IN_PROGRESS','QUIET_COMMIT_INTENT.json',
                 'SQL_COMMITTED.json','SELECTION_COMMITTED.json','FAILED_INSPECT_ONLY.json','APPLIED.json',
                 'R187_CURRENT_RESUME_INTENT.json','R187_CURRENT_RESUME_FAILED_INSPECT_ONLY.json'):
        need(not os.path.lexists(WORK/name),'DEVELOPMENT_LATER_STAGE_INSPECT_NO_REPLAY')
    failed_raw=g['read'](WORK/'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json',maximum=8192)
    failed=json.loads(failed_raw)
    failed_pin=sha(failed_raw)
    need(failed.get('error_code')=='ReadError' and 'operator_restore_evidence' in failed
         and failed['operator_restore_evidence'] is None,'PREPARED_DEVELOPMENT_ORIGINAL_FAILURE_CHANGED')
    need(readonly or globals().get('_EXPECTED_PREPARED_FAILURE_SHA256')==failed_pin,
         'PREPARED_DEVELOPMENT_FAILURE_PIN_CHANGED')
    packet=original['development_sample']['packet']
    publication_current(packet)
    meta_raw=g['read'](WORK/g['META_NAME'],maximum=100000)
    pin=sha(meta_raw)
    need(readonly or globals().get('_EXPECTED_PREPARED_META_SHA256')==pin,
         'PREPARED_DEVELOPMENT_META_CHANGED')
    g['_PINNED_META_SHA256']=pin
    prepared=g['prepare']()
    meta=prepared['m']
    immutable=('old_run_id','old_package_sha256','old_record_sha256','old_release',
               'old_manifest_sha256','old_policy_hash','account_scope','source_commit','receiver_source_commit',
               'release','standby','manifest_sha256','profile_sha256','standby_profile_sha256','commission_source')
    need(all(meta[key]==original[key] for key in immutable)
         and (meta['package_sha256'],meta['receipt_id'],meta['archive_sha256'])
             ==(packet['digest'],packet['receipt_id'],packet['archive_sha256']),
         'PREPARED_DEVELOPMENT_RECIPE_CHANGED')
    receipt=json.loads(g['read'](WORK/'R187_EXACT_PUBLICATION_RECEIVED.json',maximum=100000))
    result=json.loads(g['read'](WORK/'PREPARATION_RESULT.json',maximum=100000))
    need(all(receipt[key]==packet[key] for key in packet)
         and result['state']=='UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED'
         and all(result[key]==meta[key] for key in ('package_sha256','run_id','record_sha256',
             'new_prepared_at','new_runtime_sha256','new_state_image')),
         'PREPARED_DEVELOPMENT_ORIGINAL_RECEIPT_CHANGED')
    proof=prepared['newrec']['live_entry_admission']
    need(proof['kind']=='FROZEN_DEVELOPMENT_MINIMUM_V1'
         and proof['original_sha256']==original['development_sample']['evaluation_sha256'],
         'PREPARED_DEVELOPMENT_EVIDENCE_CHANGED')
    exact_receipt(g,prepared,packet,record=False)
    through=datetime.now(timezone.utc)+timedelta(seconds=120+30+120+g['DEVELOPMENT_STARTUP_RESERVE_SECONDS'])
    need(prepared['consumer'].check_live_selection(packet['digest'],now=through,
         predecessor=meta['old_package_sha256'])==prepared['selection']['live_entry_admission_sha256'],
         'LIVE_ENTRY_ADMISSION_CHANGED')
    prepared['original_active_child']=g['active_child'](prepared['old'],prepared['oldrec'])
    identity=predecessor_identity(g,prepared)
    g['window']()
    if readonly:
        return dict(state='PREPARED_DEVELOPMENT_UNHELD_RESUME_READONLY',financial_write=False,
                    packet=packet,prepared_meta_sha256=pin,original_failure_sha256=failed_pin,
                    new_run=meta['run_id'],old_run=meta['old_run_id'])

    def same_observer():
        need(predecessor_identity(g,prepared)==identity,'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT')
        g['window']()
        # The operator calls this with the transition locks held, after the
        # exchange read. A lock or account-read failure leaves no resume intent.
        g['event'](WORK,'R187_CURRENT_RESUME_INTENT',dict(
            packet=packet,prepared_meta_sha256=pin,original_failure_sha256=failed_pin,
            old_run=meta['old_run_id'],new_run=meta['run_id']))
        g['_CURRENT_RESUME_INTENT_WRITTEN']=True

    loaded=g['apply_prepared'](prepared,active=identity['child'],observe=same_observer)
    return {'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','loaded':loaded}


def adopt_received_development(g,p0):
    # Complete the exact operator's read-only preparation with the old writer up.
    packet=p0['m']['development_sample']['packet']
    original=observing_predecessor(g,p0)
    publication_current(packet)
    exact_receipt(g,p0,packet,record=False)
    result=prepare_exact(g,packet,p0=p0)
    bind_dynamic_meta(g,p0,packet,result)
    prepared=g['prepare']()
    def same_observer():
        # prepare() and apply_prepared() each check current local and venue exposure.
        # Comparing the observer here must not send a second account snapshot.
        need(predecessor_identity(g,p0)==original,'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT')
        g['window']()
    same_observer()
    through=datetime.now(timezone.utc)+timedelta(seconds=120+30+120+g['DEVELOPMENT_STARTUP_RESERVE_SECONDS'])
    need(prepared['consumer'].check_live_selection(packet['digest'],now=through,
         predecessor=p0['m']['old_package_sha256'])==prepared['selection']['live_entry_admission_sha256'],
         'LIVE_ENTRY_ADMISSION_CHANGED')
    freeze_current_predecessor(g,p0)
    exact_receipt(g,p0,packet)
    g['_DEVELOPMENT_EXACT_SWITCH']=True
    loaded=g['apply_prepared'](prepared,active=original['child'],observe=same_observer)
    return {'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','loaded':loaded}


def adopt(g):
    p0=prepare_checked(g)
    need(p0['m'].get('uninitialized_predecessor')is None,'COMMITTED_SELECTION_REQUIRES_RESUME')
    current=CURRENT_PREDECESSOR_PLAN_SHA256 is not None
    if current:
        if 'development_sample' in p0['m']:
            return adopt_received_development(g,p0)
        need(p0['m']['commission_source']['max_age_seconds']>2*PUBLICATION_RECOVERY_RESERVE_SECONDS,
             'CURRENT_FEE_MAX_AGE_TOO_SHORT_BEFORE_HOLD')
        freeze_current_predecessor(g,p0)
        if 'expected_probe_plan_sha256' in p0['m']:
            return publish_with_observing_parent(g,p0)
    with g['hold_before_post'](p0):
        api=api_adopt(g,p0)
        if current:publish_current_ready(g,p0)
        elif 'commission_source'in p0['m']:g['current_execution_commission'](p0,publish=True)
        return complete_first_publication(g,p0,api)


def main():
    g=None
    try:
        need(sys.argv[1:]in(['--precheck'],['--resume-precheck'],['--adopt'],['--resume']),'USE_PRECHECK_OR_EXPLICIT_OWNER_ADOPT')
        g=load_operator()
        if CURRENT_PREDECESSOR_PLAN_SHA256 is not None:
            if sys.argv[1] in ('--resume-precheck','--resume'):
                bind_current_recovery(g)
            else:
                bind_current_predecessor(g)
        answer=(precheck(g,allow_flat_wait=True)if sys.argv[1:]==['--precheck']and globals().get('_OWNER_WAIT_FLAT_READONLY')is True else
                precheck(g)if sys.argv[1:]==['--precheck']else
                resume_precheck(g)if sys.argv[1:]==['--resume-precheck']else
                resume(g)if sys.argv[1:]==['--resume']else adopt(g))
        print(json.dumps(answer,sort_keys=True),flush=True);return 0
    except BaseException as error:
        code=str(error)if re.fullmatch('[A-Z0-9_]{1,160}',str(error))else type(error).__name__
        # The original hold/finish functions retain their fence and original events.
        if (g is not None and sys.argv[1:]==['--adopt']
                and (CURRENT_PREDECESSOR_PLAN_SHA256 is None or g.get('_CURRENT_ADOPT_META_WRITTEN')is True)):
            failure={'error_code':code}
            if g.get('_DEVELOPMENT_EXACT_SWITCH'):
                receipt=WORK/'FAILED_INSPECT_ONLY.json'
                failure['operator_restore_evidence']=receipt.name if os.path.lexists(receipt) else None
            else:
                failure['old_parent_auto_restart']=False
            try:g['event'](WORK,'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY',failure)
            except BaseException:pass
        if g is not None and sys.argv[1:]==['--resume'] and CURRENT_PREDECESSOR_PLAN_SHA256 is not None:
            if g.get('_CURRENT_RESUME_INTENT_WRITTEN')is True:
                try:g['event'](WORK,'R187_CURRENT_RESUME_FAILED_INSPECT_ONLY',{'error_code':code,'old_parent_auto_restart':False})
                except BaseException:pass
        elif g is not None and sys.argv[1:]==['--resume']:
            failure=('R187_HELD_RESUME_FAILED_INSPECT_ONLY'if os.path.lexists(WORK/'R187_HELD_RESUME_INTENT.json')else
                     'R187_HUB_RESUME_R258_FAILED_INSPECT_ONLY'if os.path.lexists(WORK/'R187_RESUME_R258_INTENT.json')else
                     'R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY'if os.path.lexists(WORK/'R187_RESUME_R254_INTENT.json')else'R187_HUB_RESUME_FAILED_INSPECT_ONLY')
            try:g['event'](WORK,failure,{'error_code':code,'old_parent_auto_restart':False})
            except BaseException:pass
        print(json.dumps({'state':'UNKNOWN_INSPECT_NO_REPLAY','error':code,'work':str(WORK)}),file=sys.stderr,flush=True)
        return 1


if __name__=='__main__':raise SystemExit(main())
