"""Original finite research data construction, never sign/CAS/dispatch/load.

Four explicit phases keep actual criteria freeze before manifest construction
and actual engineering reviews after that manifest. Main executes this Source.
"""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path,PurePosixPath
from types import SimpleNamespace
import argparse,ast,hashlib,json,os,re,stat

PAIRS=('BNB/USDT:USDT','BTC/USDT:USDT','ETH/USDT:USDT')
MISSION='CODEX-QUANT-ROOT-ASCENT-20260909';BATCH='g1g2-ascent-20260926'
AUTHOR='/root/r19_v2_root_contract_audit'
MAIN={'path':'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json','bytes':3765,'sha256':'2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}
CAPTURE={'path':'MAIN_OWNED_V2_FIRST_COST_BUDGET_AND_INITIAL_CAPTURE_R1.json','bytes':3574,'sha256':'e01d4a0bf763d6e3070099281f7275a531ccdb2baa9d42abdf857eba2cf2eee1'}
SHA=re.compile('[0-9a-f]{64}')
ROOT=None;OUT=None;FILES={}

def need(ok,code):
    if not ok:raise ValueError('original_threeleaf_subject:'+code)
def enc(v):return (json.dumps(v,ensure_ascii=True,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def compact(v):return json.dumps(v,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(v):return hashlib.sha256(v).hexdigest()
def digest(v):return sha(compact(v))
def at(v):
    need(type(v)is str and len(v)<=64,'UTC_STRING')
    x=datetime.fromisoformat(v.replace('Z','+00:00'));need(x.tzinfo is not None,'UTC_AWARE')
    return x.astimezone(timezone.utc)
def now():return datetime.now(timezone.utc)
def relative(v):
    need(type(v)is str and 0<len(v)<=1024 and '\\'not in v and ':'not in v and
        not v.startswith('/')and all(x not in ('','.','..')for x in v.split('/')),'SAFE_REF_PATH')
    need(not any(x in v.lower()for x in ('credential','secret','token','.env','acceptance.key','shadow','passwd')),'NO_SECRET_PATH')
    return v
def ref2(v):
    need(type(v)is dict and set(v)in ({'path','sha256'},{'path','bytes','sha256'})and
        type(v['sha256'])is str and SHA.fullmatch(v['sha256']),'WHOLE_REF')
    relative(v['path']);return {'path':v['path'],'sha256':v['sha256']}
def read(v,cap=131072):
    ref2(v);p=ROOT/v['path'];need(p.resolve(strict=True)==p,'NO_ALIAS')
    for q in (p,*p.parents):need(not stat.S_ISLNK(q.lstat().st_mode),'NO_PARENT_ALIAS')
    before=p.lstat();key=lambda s:(s.st_dev,s.st_ino,s.st_uid,s.st_mode,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(stat.S_ISREG(before.st_mode)and before.st_uid==os.geteuid()and not before.st_mode&0o022 and
        before.st_nlink==1 and 0<before.st_size<=cap,'BOUNDED_OWNED_INPUT')
    with os.fdopen(os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)),'rb')as stream:
        need(key(os.fstat(stream.fileno()))==key(before),'OPEN_CHANGED');raw=stream.read(cap+1)
        need(key(os.fstat(stream.fileno()))==key(before)==key(p.lstat()),'READ_CHANGED')
    need(len(raw)==before.st_size and sha(raw)==v['sha256']and ('bytes'not in v or type(v['bytes'])is int and len(raw)==v['bytes']),'WHOLE_CHANGED')
    return raw
def obj(v,cap=131072):
    def unique(items):
        out={}
        for k,v in items:need(k not in out,'DUPLICATE_JSON');out[k]=v
        return out
    return json.loads(read(v,cap),object_pairs_hook=unique,parse_constant=lambda _:need(False,'NONFINITE'))
def put(name,v):
    name=relative(name);raw=v if type(v)is bytes else enc(v);need(0<len(raw)<=262144,'OUTPUT_BOUND')
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with p.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    need(p.read_bytes()==raw,'OUTPUT_READBACK');r={'path':str(p.relative_to(ROOT)),'bytes':len(raw),'sha256':sha(raw)};FILES[name]=r;return r
def source_functions(raw,names,scope):
    nodes=[n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)and n.name in names]
    need({n.name for n in nodes}==set(names),'FIXED_PURE_FUNCTIONS')
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<whole-pinned original pure Source>','exec'),scope)
def literal(raw,name):
    rows=[n for n in ast.parse(raw).body if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id==name]
    need(len(rows)==1,'SOURCE_LITERAL:'+name);n=rows[0].value
    if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='loads':return json.loads(ast.literal_eval(n.args[0]))
    return ast.literal_eval(n)

def recovery_request(q,code):
    """Data-only fixed recovery dependency; Native/issuer still authenticate it."""
    entry=code('research_deterministic_grant.py')
    decision_ref=ref2(q['recovery_authorization_ref'])
    need(decision_ref['path']==literal(entry,'RECOVERY_DECISION'),'FIXED_RECOVERY_DECISION_PATH')
    decision=obj(decision_ref)
    fields={'schema_version','mission','batch','owner_source','Main_scope_ref','initial_budget_ref',
        'decided_by','decided_at','old_grant','old_policy','old_delegation','old_registration_intent',
        'old_revocation','old_publication_intent','old_active_program','new_profile','new_generation',
        'limits','absence_cut','original_T_run_and_deadlines_unchanged','old_unknown_not_refunded',
        'old_failed_tasks_not_retried'}
    need(set(decision)==fields and decision['schema_version']=='Main_R8e1_unmaterialized_recovery_v1'and
        decision['mission']==MISSION and decision['batch']==BATCH and decision['decided_by']=='Main'and
        decision['owner_source']=={'path':'04_reports/finite-source3-parentless/owner-source.txt',
        'sha256':'4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'}and
        all(decision[k]is True for k in ('original_T_run_and_deadlines_unchanged',
        'old_unknown_not_refunded','old_failed_tasks_not_retried')),'FINITE_RECOVERY_DECISION_FIELDS')
    need(decision['Main_scope_ref']==ref2(MAIN)and decision['initial_budget_ref']==ref2(CAPTURE)and
        enc(decision['limits'])==enc(literal(entry,'RECOVERY_LIMITS'))and
        decision['absence_cut']==literal(entry,'RECOVERY_CUT_SPEC'),'FINITE_RECOVERY_MAIN_BOUNDS')
    need(type(decision['new_generation'])is int and decision['new_generation']>8 and
        decision['new_generation']==q['revocation_generation']and
        decision['new_profile']==ref2(q['run_profile_ref'])and
        at(decision['decided_at'])<=at(q['epoch_start_utc']),'FINITE_RECOVERY_PROFILE_GENERATION')
    need(decision['old_grant']==literal(entry,'RECOVERY_OLD_GRANT')and
        decision['old_policy']==literal(entry,'RECOVERY_OLD_POLICY')and
        decision['old_revocation']=={'path':decision['old_policy']['path'].rsplit('/',1)[0]+'/revocation.json',
        'sha256':'61c79279623c4bdfaa6b90e8cab49fe90e88a73b5923846e6cf56f9b80dac712'},'FIXED_OLD_R8E1')
    prior=obj(decision['old_policy']);old_base=decision['old_policy']['path'].rsplit('/',1)[0]
    need(prior['epoch']==1 and prior['revocation_generation']==8 and
        prior['delegation']==decision['old_delegation']and
        decision['old_registration_intent']['path']==old_base+'/registration-intent.json'and
        decision['old_publication_intent']['path']==old_base+'/requests/001/publication-intent.json'and
        decision['old_active_program']['path']==old_base+'/requests/001/active-program.json','FIXED_OLD_RECOVERY_REFS')
    for name in ('owner_source','Main_scope_ref','initial_budget_ref','old_grant','old_policy','old_delegation',
                 'old_registration_intent','old_revocation','old_publication_intent','old_active_program'):
        read(decision[name],16777216)
    # Builder neither verifies a custody claim nor creates a signed cut. Those
    # remain original qualified issuer responsibilities under its writer locks.
    return decision_ref


def expired_recovery_request(q,code):
    """Whole-read h-v2 data only; the original issuer authenticates custody."""
    entry=code('research_deterministic_grant.py');decision_ref=ref2(q['recovery_authorization_ref'])
    need(decision_ref['path']==literal(entry,'EXPIRED_RECOVERY_DECISION'),'FIXED_EXPIRED_RECOVERY_DECISION_PATH')
    decision=obj(decision_ref)
    fields={'schema_version','mission','batch','owner_source','Main_scope_ref','initial_budget_ref',
        'decided_by','decided_at','old_grant','old_policy','old_delegation','old_registration_intent',
        'old_revocation','new_profile','new_generation','limits','absence_cut','disposition',
        'original_T_run_and_deadlines_unchanged','old_unknown_not_refunded','old_failed_tasks_not_retried'}
    need(set(decision)==fields and decision['schema_version']=='Main_expired_unmaterialized_recovery_v2'and
        decision['mission']==MISSION and decision['batch']==BATCH and decision['decided_by']=='Main'and
        decision['owner_source']=={'path':'04_reports/finite-source3-parentless/owner-source.txt',
        'sha256':'4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'}and
        all(decision[k]is True for k in ('original_T_run_and_deadlines_unchanged',
        'old_unknown_not_refunded','old_failed_tasks_not_retried')),'FINITE_EXPIRED_RECOVERY_DECISION_FIELDS')
    limits=decision['limits'];base=literal(entry,'EXPIRED_RECOVERY_LIMITS')
    need(type(limits)is dict and set(limits)==set(base)|{'epoch_window_seconds'}and
        enc({k:limits[k]for k in base})==enc(base)and type(limits['epoch_window_seconds'])is int and
        900<=limits['epoch_window_seconds']<=28800 and q['epoch_seconds']==limits['epoch_window_seconds']and
        enc(decision['disposition'])==enc(literal(entry,'EXPIRED_DISPOSITION'))and
        decision['absence_cut']==literal(entry,'RECOVERY_CUT_SPEC'),'FINITE_EXPIRED_RECOVERY_MAIN_BOUNDS')
    need(decision['Main_scope_ref']==ref2(MAIN)and decision['initial_budget_ref']==ref2(CAPTURE)and
        type(decision['new_generation'])is int and decision['new_generation']>9 and
        decision['new_generation']==q['revocation_generation']and
        decision['new_profile']==ref2(q['run_profile_ref'])and
        at(decision['decided_at'])<=at(q['epoch_start_utc']),'FINITE_EXPIRED_RECOVERY_PROFILE_GENERATION')
    fixed={'old_grant':'EXPIRED_OLD_GRANT','old_policy':'EXPIRED_OLD_POLICY',
        'old_delegation':'EXPIRED_OLD_DELEGATION','old_registration_intent':'EXPIRED_OLD_INTENT',
        'old_revocation':'EXPIRED_OLD_REVOCATION'}
    need(all(decision[k]==literal(entry,n)for k,n in fixed.items()),'FIXED_OLD_REGISTERED_H1')
    prior=obj(decision['old_policy'])
    need(prior['epoch']==1 and prior['revocation_generation']==9 and
        prior['delegation']==decision['old_delegation'],'FIXED_EXPIRED_OLD_POLICY')
    for name in ('owner_source','Main_scope_ref','initial_budget_ref',*fixed):read(decision[name],16777216)
    return decision_ref


def published_recovery_request(q,code):
    """Whole-read explicit k-v3 data; builder cannot sign/retire/claim."""
    entry = code('research_deterministic_grant.py')
    decision_ref = ref2(q['recovery_authorization_ref'])
    need(decision_ref['path'] == literal(entry,'PUBLISHED_RECOVERY_DECISION'),
        'FIXED_PUBLISHED_K_RECOVERY_DECISION_PATH')
    decision = obj(decision_ref)
    fields = {'schema_version','status','mission','batch','owner_source','Main_scope_ref','initial_budget_ref',
        'decided_by','decided_at','old_grant','old_policy','old_delegation','old_registration_intent',
        'old_publication','old_program','old_program_publication','old_revocation','new_profile',
        'new_generation','new_observer_owner','limits','absence_cut','disposition','fixed_worker',
        'fresh_upper_bounds','retirement','original_T_run_and_deadlines_unchanged',
        'old_unknown_not_refunded','old_failed_tasks_not_retried'}
    need(type(decision) is dict and set(decision) == fields and
        decision['schema_version'] == 'Main_k_published_unmaterialized_recovery_v3' and
        decision['status'] == 'FINITE_REVIEWED_NOT_RUNTIME_ACCEPTANCE' and
        decision['mission'] == MISSION and decision['batch'] == BATCH and decision['decided_by'] == 'Main' and
        decision['owner_source'] == {'path':'04_reports/finite-source3-parentless/owner-source.txt',
        'sha256':'4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'} and
        all(decision[k] is True for k in ('original_T_run_and_deadlines_unchanged',
        'old_unknown_not_refunded','old_failed_tasks_not_retried')), 'FINITE_PUBLISHED_K_DECISION_NOT_DRAFT')
    limits = decision['limits'];base = literal(entry,'PUBLISHED_RECOVERY_LIMITS')
    need(type(limits) is dict and set(limits) == set(base)|{'epoch_window_seconds'} and
        enc({k:limits[k] for k in base}) == enc(base) and
        type(limits['epoch_window_seconds']) is int and 900 <= limits['epoch_window_seconds'] <= 28800 and
        q['epoch_seconds'] == limits['epoch_window_seconds'] and
        enc(decision['disposition']) == enc(literal(entry,'PUBLISHED_DISPOSITION')),
        'FINITE_PUBLISHED_K_OLD3_NEW3_CUMULATIVE6')
    need(decision['Main_scope_ref'] == ref2(MAIN) and decision['initial_budget_ref'] == ref2(CAPTURE) and
        type(decision['new_generation']) is int and decision['new_generation'] == q['revocation_generation'] == 13 and
        decision['new_profile'] == ref2(q['run_profile_ref']) and
        decision['new_observer_owner'] == q['consumer_owners']['observer_candidate_bridge'] and
        at(decision['decided_at']) <= at(q['epoch_start_utc']), 'FINITE_PUBLISHED_K_PROFILE_GENERATION_OWNER')
    fixed = {'old_grant':'PUBLISHED_OLD_GRANT','old_policy':'PUBLISHED_OLD_POLICY',
        'old_delegation':'PUBLISHED_OLD_DELEGATION','old_registration_intent':'PUBLISHED_OLD_INTENT',
        'old_publication':'PUBLISHED_OLD_REGISTRATION','old_program':'PUBLISHED_OLD_ACTIVE',
        'old_program_publication':'PUBLISHED_OLD_PUBLICATION'}
    need(all(decision[k] == literal(entry,n) for k,n in fixed.items()), 'FIXED_OLD_REGISTERED_PUBLISHED_K')
    prior = obj(decision['old_policy']);basepath = decision['old_policy']['path'].rsplit('/',1)[0]
    need(prior['epoch'] == 1 and prior['revocation_generation'] == 12 and
        prior['delegation'] == decision['old_delegation'] and
        decision['old_revocation']['path'] == basepath+'/revocation.json', 'FIXED_PUBLISHED_K_OLD_SCOPE')
    for name in ('owner_source','Main_scope_ref','initial_budget_ref',*fixed,'old_revocation'):
        read(decision[name],16777216)
    upper = decision['fresh_upper_bounds']
    need(type(upper) is dict and type(upper.get('measurement_ref')) is dict,
        'PUBLISHED_K_FRESH_BUDGET_REF_REQUIRED')
    read(upper['measurement_ref'],65536)
    # Qualified issuer alone verifies HMAC/complete canonical two-frontier cut
    # and performs the original locked create-only retirement/CAS before issue.
    return decision_ref


def scope_phase(q):
    fields={'schema','run_profile_ref','leaf_refs','original_program_ref','legacy_obligations_ref','policy_scope_decision_ref',
        'Main_scope_ref','initial_capture_ref','Root_active_sha256','current_worker','issuer_python','consumer_owners',
        'epoch_start_utc','epoch_seconds','revision','revocation_generation'}
    published_recovery=q.get('schema')=='Main_original_threeleaf_scope_k_published_unmaterialized_recovery_v3'
    expired_recovery=q.get('schema')=='Main_original_threeleaf_scope_expired_unmaterialized_recovery_v2'
    recovery=q.get('schema')=='Main_original_threeleaf_scope_unmaterialized_R8e1_recovery_v1'or expired_recovery or published_recovery
    need((not recovery and set(q)==fields and q['schema']=='Main_original_threeleaf_scope_construction_v1')or
        (recovery and set(q)==fields|{'recovery_authorization_ref'}),'SCOPE_REQUEST_FIELDS')
    need(q['Main_scope_ref']==MAIN and q['initial_capture_ref']==CAPTURE and type(q['Root_active_sha256'])is str and SHA.fullmatch(q['Root_active_sha256']),'MAIN_SOURCE_REFS')
    for r in (MAIN,CAPTURE,q['policy_scope_decision_ref'],q['legacy_obligations_ref']):read(r)
    profile=obj(q['run_profile_ref']);need(profile['schema_version']=='deterministic_RUN_role_source_profile_v2_owned_leaf'and
        {k:len(v)for k,v in profile['profiles'].items()}=={'control':35,'material':32,'result':34},'FINAL101_PROFILE')
    runtime=profile['source_directory'];relative(runtime)
    pins=profile['profiles']['control'];code=lambda name:read({'path':runtime+'/'+name,'sha256':next(g[name]for g in profile['profiles'].values()if name in g)},524288)
    recovery_ref=published_recovery_request(q,code)if published_recovery else expired_recovery_request(q,code)if expired_recovery else recovery_request(q,code)if recovery else None
    econ=code('qf_owned_leaf_economics_v2.py');presets=literal(econ,'PRESETS');need(set(presets)==set(PAIRS)and all(type(v)is dict for v in presets.values()),'FORMAL_BOUND_ECON')
    facts=literal(econ,'STRATEGY_BUILD_FACTS_REF')
    need(type(facts)is dict and set(facts)=={'filename','bytes','sha256'}and facts['filename']=='OWNED_V2_STRATEGY_BUILD_FACTS.json','ACTUAL_STRATEGY_FACTS_BOUND')
    built=obj(dict(path=runtime+'/'+facts['filename'],bytes=facts['bytes'],sha256=facts['sha256']),65536)
    need(built['schema']=='r19_fixed_threeleaf_strategy_build_facts_v1'and built['compiler']=={'implementation':'cpython','version':[3,11,15]}and
        set(built['leaves'])==set(PAIRS)and all(built['leaves'][p]['strategy_sha256']==presets[p]['strategy_sha256']and
        built['leaves'][p]['original_deterministic_compiler_qualified']is True for p in PAIRS),'ACTUAL_THREE_STRATEGY_FACTS_JOIN')
    need(literal(code('qf_ft9_received_cost_r1.py'),'PINS')['qf_owned_leaf_economics_v2']==sha(econ),'ACTUAL_COST_PINS_CLOSED')
    old=obj(q['original_program_ref']);need(old['program_id']=='ft9-first-real-research-20261018-r1'and old['research_only']is True,'ORIGINAL_PROGRAM')
    worker=q['current_worker'];identity_keys={'worker_version','package_hash','source_hash','runtime_source_hash','manifest_identity_hash'}
    need(type(worker)is dict and set(worker)==identity_keys|{'runtime_instance_id','runtime_pid'}and
        type(worker['runtime_pid'])is int and 0<worker['runtime_pid']<=4294967295 and
        all(type(worker[k])is str and worker[k]for k in identity_keys|{'runtime_instance_id'})and
        all(SHA.fullmatch(worker[k])for k in identity_keys-{'worker_version'}),'ACTUAL_CURRENT_WORKER_PUBLIC_FIELDS')
    identity={k:worker[k]for k in identity_keys};need(set(q['leaf_refs'])==set(PAIRS),'EXACT3_LEAVES')
    leaves={p:obj(q['leaf_refs'][p])for p in PAIRS};budgets=[v['resource_policy']for v in leaves.values()]
    need(all(v['Main_scope_ref']==MAIN and v['resource_policy']==budgets[0]for v in leaves.values()),'SAME_FINITE_BUDGET')
    b=budgets[0];need(b['schema']=='owned_worker_job_fixed_leaf_namespace_resources_v3'and type(b['job_active_process_limit'])is int and
        b['job_active_process_limit']==2 and b['ram_peak_bytes']==2147483648 and b['output_limit_bytes']==134217728 and
        b['persistent_limit_bytes']==268435456 and b['temporary_peak_bytes']==536870912 and
        b['cpu']['max_cpu_100ns']==1800000000 and b['cpu']['max_wall_ms']==300000,'MAIN_FIRST_COST_BUDGET')
    start=at(q['epoch_start_utc']);seconds=q['epoch_seconds'];need(type(seconds)is int and 900<=seconds<=28800 and
        now()-timedelta(minutes=5)<=start<=now()+timedelta(hours=1),'EXPLICIT_FINITE_EPOCH_TIME')
    end=start+timedelta(seconds=3*seconds);begin=min(now(),start)
    need((end-begin).total_seconds()<=86400,'ENVELOPE_AT_MOST_ONE_DAY')
    revision=q['revision'];need(type(revision)is str and re.fullmatch('[a-z0-9]{1,16}',revision),'FINITE_NEW_IDENTITY')
    need(type(q['revocation_generation'])is int and q['revocation_generation']>=0,'REVOCATION_INTEGER')
    actor=dict(schema='owned_leaf_canonical_runtime_actor_v1',node_id='local-01',worker_generation=worker['runtime_instance_id'],
        canonical_runtime_pid=worker['runtime_pid'],worker_identity=identity,Main_initial_capture_ref=CAPTURE)
    common={'Main_scope_ref':MAIN,'policy_scope_decision_ref':q['policy_scope_decision_ref']}
    api=literal(code('qf_owned_leaf_source_v2.py'),'ROOT_API_SOURCE_SHA256');reader=sha(code('qf_owned_leaf_resource_v2.py'))
    native=leaves[PAIRS[0]]['actor_policy_ref']
    records={'qualification':put('Main-qualification.json',dict(common,schema='Main_owned_leaf_qualification_v2',role='qualification',
        Root_api_source_sha256=api,Root_resource_reader_source_sha256=reader,qualified_native_policy_ref=native,canonical_runtime_actor=actor)),
        'declaration':put('Main-declaration.json',dict(common,schema='Main_owned_leaf_declaration_v2',role='declaration',
        old_failed_tasks_not_retried=True,old_unknown_not_refunded=True))}
    envelope=dict(schema='original_program_owned_leaf_daily_envelope_v2',envelope_id='r19-owned-v2-'+revision,
        not_before=begin.isoformat(),expires_at=end.isoformat(),max_total_executions=3,max_parallel_research_claims=1,
        cpu_100ns_limit=3*b['cpu']['max_cpu_100ns'],output_bytes_limit=3*b['output_limit_bytes'],
        persistent_bytes_limit=3*b['persistent_limit_bytes'],temporary_peak_bytes=b['temporary_peak_bytes'],ram_peak_bytes=b['ram_peak_bytes'],api_calls_limit=0,
        epoch_leaf_map=[{'epoch':i,'pair':p,'task_id':leaves[p]['trial_task_id'],'leaf_source_sha256':leaves[p]['sealed_source_sha256']}for i,p in enumerate(PAIRS,1)],
        issuer_scope_source_ref=leaves[PAIRS[0]]['issuer_scope_ref'],Main_scope_ref=MAIN)
    envref=put('daily-envelope.json',envelope)
    records['control']=put('Main-control.json',dict(common,schema='Main_owned_leaf_control_v2',role='control',daily_envelope_ref=envref))
    authority=dict(schema='original_signed_catalog_owned_leaf_authority_inputs_v2',Main_scope_ref=MAIN,Main_record_refs=records,
        leaf_source_refs=q['leaf_refs'],daily_envelope_ref=envref,legacy_obligations_ref=q['legacy_obligations_ref'],
        qualified_native_policy_ref=native,policy_scope_decision_ref=q['policy_scope_decision_ref'])
    adapter=code('ft9_original_qf_ft9_exact_r4_adapter_r2.py');expected=literal(adapter,'EXPECTED_NATIVE')
    pure={'deepcopy':deepcopy,'need':need,'EXPECTED_NATIVE':expected,'BASELINE':literal(adapter,'BASELINE')}
    source_functions(adapter,{'derive_cashflow_v2'},pure);source_functions(econ,{'applicable_cashflow_v2'},pure)
    limits=dict(max_executions=1,max_task_seconds=300,max_concurrent_executions=1,
        max_project_bytes_per_business_day=3*b['persistent_limit_bytes'],max_output_bytes_per_execution=b['output_limit_bytes'],
        temporary_peak_bytes=b['temporary_peak_bytes'],ram_peak_bytes=b['ram_peak_bytes'],max_epoch_seconds=seconds,max_lease_seconds=300)
    epochs=[]
    for i,pair in enumerate(PAIRS,1):
        leaf=leaves[pair];preset=presets[pair];baseline=deepcopy(preset['baseline']);read(preset['task_ref'])
        need(digest(baseline)==leaf['original_params_sha256']and baseline['pairs']==[pair]and
            preset['source_revision']==leaf['source_revision'],'LEAF_FORMAL_ECON_JOIN')
        control=dict(schema='exact_original_R4_typed_execution_v2',adapter_id=literal(adapter,'ADAPTER_ID'),original_task_ref=preset['task_ref'],
            original_params_sha256=digest(baseline),native_execution_contract=expected,native_profile_evidence_ref=leaf['profile_ref'],
            derived_cashflow_contract_sha256=digest(pure['applicable_cashflow_v2'](baseline,expected,pure['derive_cashflow_v2'])),
            actor_transport_binding=dict(schema='qf_actor_transport_binding_v2_owned_leaf',**{k:identity[k]for k in identity_keys-{'runtime_source_hash'}}),runtime_control_forward=None)
        params=dict(baseline,source_revision=deepcopy(leaf['source_revision']),typed_R4_execution=control,owned_leaf_authority_inputs=authority,
            D_ft_child_export='typed-FT9-native-CLI-parent-capture-r19-v1',runtime_profile='freqtrade-2026.9-staged-v1',timeout_seconds=300,
            require_cashflow_worker_identity=dict(version=identity['worker_version'],**{k:identity[k]for k in ('source_hash','package_hash','manifest_identity_hash')}))
        task=dict(task_id=leaf['trial_task_id'],task_type='freqtrade_min_backtest',target_node='local-01',priority=80,
            require_worker_version=identity['worker_version'],required_capabilities=['freqtrade_trade_cashflow_evidence_v1'],params=params)
        program=deepcopy(old)
        program.pop('preregistration',None);program.pop('deterministic_grant',None)
        program.update(program_id=leaf['source_revision']['identity']['candidate_id']+'-program',enabled=False,registered=False,
            status='FINITE_SOURCE_PREPARED_NOT_ISSUED_NOT_REGISTERED',expires_at=(start+timedelta(seconds=i*seconds)).isoformat(),
            budget={'max_executions':1,'max_task_seconds':limits['max_task_seconds']},cost_model=deepcopy(baseline['cost_model']),
            original_preregistration_ref=q['original_program_ref'],source_revision=deepcopy(leaf['source_revision']))
        trial=deepcopy(old['trials'][0]);trial.update(trial_id=leaf['trial_task_id'],depends_on=[],research_identity=deepcopy(baseline['research_identity']),
            parent_lineage=baseline['research_identity']['parent_lineage'],
            fresh_reason='Explicit Main three-leaf version-bound research; original DSL/cost/data identities retained, no independent-information claim.')
        trial.pop('when',None);program['trials']=[trial]
        original_contract=leaf['source_revision']['strategy_contract_ref'];original_strategy=leaf['source_revision']['strategy_ref']
        contract_raw=read(original_contract);contract_data=json.loads(contract_raw);strategy_raw=read(original_strategy)
        material='materials/'+pair.split('/')[0].lower()+'/'
        relative(contract_data['artifact_file'])
        contract=put(material+'strategy.contract.json',contract_raw)
        strategy=put(material+contract_data['artifact_file'],strategy_raw)
        program['trials'][0].update(strategy_contract_path=contract['path'],strategy_contract_sha256=contract['sha256'])
        # Original closed execution-input refs are data; no arbitrary command interface.
        execution={'template':ref2(put(pair.split('/')[0].lower()+'.template.json',{'schema_version':'deterministic_research_template_v1',
                'family':'reversion','model_generated_slots':False,'economic_source_ref':preset['task_ref']})),
            'cost':ref2(put(pair.split('/')[0].lower()+'.cost.json',baseline['cost_model'])),
            'strategy':ref2(strategy),'data':ref2(leaf['input_manifest_ref']),'engine':ref2(leaf['profile_ref'])}
        params['deterministic_execution_inputs']=execution
        # Re-create the task once with its execution refs; never overwrite a partial output.
        taskref=put(pair.split('/')[0].lower()+'.execution-task.json',task)
        program['trials'][0].update(task_payload_path=taskref['path'],task_payload_sha256=taskref['sha256'])
        programref=put(pair.split('/')[0].lower()+'.execution-program.json',program)
        refs=[*records.values(),*q['leaf_refs'].values(),MAIN,envref,q['legacy_obligations_ref'],native,q['policy_scope_decision_ref'],CAPTURE,
            *execution.values(),taskref,programref,contract,*[leaf[k]for k in ('original_task_ref','issuer_scope_ref','profile_ref','input_manifest_ref','output_namespace_authorization_ref')]]
        if recovery_ref is not None and i==1:refs.append(recovery_ref)
        dependencies=list({v['path']:ref2(v)for v in refs}.values())
        need(len(dependencies)<=64,'CATALOG_CLOSED_LIMIT')
        epochs.append(dict(epoch=i,policy_id='economic-loop-c01-finite-det-r19v2-'+revision+'-e'+str(i),grant_id='r19v2-'+revision+'-g'+str(i),
            resource_id='r19v2-'+revision+'-r'+str(i),not_before=(start+timedelta(seconds=(i-1)*seconds)).isoformat(),
            expires_at=(start+timedelta(seconds=i*seconds)).isoformat(),limits=deepcopy(limits),
            catalog=[{'family':'reversion','program':ref2(programref),'dependencies':dependencies,'execution_inputs':{k:ref2(v)for k,v in execution.items()}}]))
    plan={'schema_version':'deterministic_finite_epoch_plan_v2','epochs':epochs};planref=put('epoch-plan.json',plan)
    scope=dict(schema_version='hermes_deterministic_RUN_role_delegation_v3',mission=MISSION,batch=BATCH,
        owner_source={'path':'04_reports/finite-source3-parentless/owner-source.txt','sha256':'4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'},
        issuer='cloud-hub-01 / Hermes',issuer_uid=0,issuer_entry={'path':runtime+'/research_deterministic_grant.py','sha256':pins['research_deterministic_grant.py']},
        issuer_python=q['issuer_python'],source_pins=pins,consumer_owners=q['consumer_owners'],not_before=begin.isoformat(),expires_at=end.isoformat(),
        max_epochs=3,max_total_executions=6 if published_recovery else 5 if expired_recovery else 4 if recovery else 3,limits=limits,operations=['issue','revoke'],revocation_generation=q['revocation_generation'],
        catalog_sha256=digest(plan),epoch_plan=ref2(planref),consumer_load_profile=ref2(q['run_profile_ref']))
    scope_ref=put('scope.json',scope)
    # The existing RUN loader accepts the protected API owner, not a second
    # scheduler or an invented role. The scope still binds both original owners.
    main_owner=ref2(q['consumer_owners']['main'])
    owner_scope=put('RUN-owner-scope.json',dict(schema_version='research_consumer_owner_scope_v1',
        entrypoints={},import_modules={'main':dict(path='/opt/quant-fabric/'+main_owner['path'],sha256=main_owner['sha256'])}))
    advance_argv=['/opt/quant-fabric/'+q['issuer_python']['path'],'-I','-B','-S',
        '/opt/quant-fabric/'+runtime+'/research_run_bootstrap.py',
        '--root','/opt/quant-fabric','--profile','/opt/quant-fabric/'+q['run_profile_ref']['path'],
        '--profile-sha256',q['run_profile_ref']['sha256'],
        '--owner-scope','/opt/quant-fabric/'+owner_scope['path'],'--owner-scope-sha256',owner_scope['sha256'],
        '--entry','/opt/quant-fabric/'+runtime+'/research_deterministic_grant.py',
        '--entry-sha256',pins['research_deterministic_grant.py'],'--','--root','/opt/quant-fabric','--operation','advance']
    return put('SCOPE_BUILD.json',dict(schema='original_owned_threeleaf_scope_build_v1',scope_ref=scope_ref,scope_sha256=sha(enc(scope)),
        active_root_sha256=q['Root_active_sha256'],Main_record_refs=records,epoch_plan_ref=planref,files=deepcopy(FILES),
        original_RUN_owner_scope_ref=owner_scope,exact_original_RUN_advance_argv=advance_argv,
        advance_gate='Original issue requires now <= epoch.not_before <= now+300s; later registration uses the same signed grant.',
        new_grant=False,registered=False,native_executed=False,cost_consumed=False))

def criteria_phase(q):
    need(set(q)=={'schema','scope_build_ref','original_registered_criteria_ref'}and q['schema']=='Main_original_research_criteria_freeze_v1','CRITERIA_REQUEST')
    stage=obj(q['scope_build_ref']);scope=obj(stage['scope_ref']);old=obj(q['original_registered_criteria_ref'])
    need(old['delivery_scope']=='DETERMINISTIC_RESEARCH_DELEGATION_ONLY'and old['criteria_id']=='deterministic-delegation-20261011-v1','NOT_COMPATIBILITY_CRITERIA')
    value=deepcopy(old);value.update(frozen_at=now().isoformat(),scope_sha256=sha(enc(scope)),active_root_sha256=stage['active_root_sha256'])
    criteria=put('criteria.json',value)
    policy=dict(schema_version='hermes_deterministic_delegation_review_policy_v1',mission=MISSION,owner_source=scope['owner_source'],
        active_root_sha256=stage['active_root_sha256'],criteria=ref2(criteria),scope_sha256=stage['scope_sha256'])
    return put('CRITERIA_BUILD.json',dict(schema='original_owned_threeleaf_criteria_build_v1',scope_build_ref=q['scope_build_ref'],criteria_ref=criteria,
        review_policy_candidate_ref=put('review-policy.candidate.json',policy),policy_registered=False,runtime_GO=False))

def manifest_phase(q):
    need(set(q)=={'schema','criteria_build_ref'}and q['schema']=='Main_original_threeleaf_manifest_construction_v1','MANIFEST_REQUEST')
    c=obj(q['criteria_build_ref']);stage=obj(c['scope_build_ref']);scope=obj(stage['scope_ref']);criteria=obj(c['criteria_ref'])
    need(criteria['scope_sha256']==sha(enc(scope))and at(criteria['frozen_at'])<now(),'ACTUAL_CRITERIA_BEFORE_CONSTRUCTION')
    manifest=dict(schema_version='hermes_deterministic_delegation_acceptance_manifest_v1',review_scope='DETERMINISTIC_RESEARCH_DELEGATION_ONLY',
        frozen_review_criteria_required=True,engineering_value_gate_required=False,constructed_by=AUTHOR,
        construction_executor='Main executing whole-pinned data-only Source',construction_started_at=now().isoformat(),
        deterministic_issuer_delegation=scope,source_review_only=True,native_acceptance=False,execution_eligible=False,
        Main3_records=stage['Main_record_refs'],old_unknown_or_charges_released=False)
    return put('MANIFEST_BUILD.json',dict(schema='original_owned_threeleaf_manifest_build_v1',criteria_build_ref=q['criteria_build_ref'],
        manifest_ref=put('manifest.json',manifest),actual_reviews_required=['P0 author','P1 independent','P2 Main integration'],runtime_GO=False))

def seal_phase(q):
    need(set(q)=={'schema','manifest_build_ref','p0','p1','p2','judge_runtime_attestation','scope_before_sha256','native_publication_ref','native_owners_ref','native_context'}and
        q['schema']=='Main_original_threeleaf_native_request_seal_v1','SEAL_REQUEST')
    b=obj(q['manifest_build_ref']);manifest=obj(b['manifest_ref']);c=obj(b['criteria_build_ref']);stage=obj(c['scope_build_ref'])
    profile=obj(manifest['deterministic_issuer_delegation']['consumer_load_profile']);runtime=profile['source_directory']
    pin=profile['profiles']['control']['hermes_deterministic_intake.py'];raw=read({'path':runtime+'/hermes_deterministic_intake.py','sha256':pin},524288)
    fakeg=SimpleNamespace(require=need,decode=json.loads,ref=lambda root,ref,cap=131072:read(ref,cap),sha=sha,encoded=enc)
    namespace={'g':fakeg,'Path':Path,'REVIEW_STAGE':'engineering_source_review'};source_functions(raw,{'review_activity'},namespace)
    reviewers=[]
    for layer in ('p0','p1','p2'):
        review=obj(q[layer]);need(review.get('status')=='PASS'and review.get('subject_manifest_sha256')==b['manifest_ref']['sha256']and
            type(review.get('reviewer_identity'))is str,'ACTUAL_LAYER_PASS')
        namespace['review_activity'](ROOT,review,layer,b['manifest_ref']['sha256']);reviewers.append(review['reviewer_identity'])
    need(len(set(reviewers))>=2 and manifest['constructed_by']!=reviewers[-1],'REAL_REVIEW_INDEPENDENCE')
    att=obj(q['judge_runtime_attestation']);need(att.get('scope_sha256')==stage['scope_sha256']and att.get('criteria_sha256')==c['criteria_ref']['sha256']and
        att.get('active_root_sha256')==stage['active_root_sha256']and att.get('review_scope')==manifest['review_scope']and
        type(att.get('judge_runtime_mutated_after_criteria_freeze'))is bool,'ACTUAL_ATTESTATION')
    need(q['scope_before_sha256']is None or type(q['scope_before_sha256'])is str and SHA.fullmatch(q['scope_before_sha256']),'SCOPE_POINTER_PREIMAGE')
    request=dict(schema_version='hermes_zero_model_delegation_request_v2',manifest=ref2(b['manifest_ref']),
        **{k:ref2(q[k])for k in ('p0','p1','p2','judge_runtime_attestation')},criteria=ref2(c['criteria_ref']),scope_before_sha256=q['scope_before_sha256'])
    request_ref=put('native-request.json',request);pub=obj(q['native_publication_ref']);owners=obj(q['native_owners_ref'])
    need(pub['schema_version']=='hermes_intake_source_publication_v1'and len(pub['replacement_source_pins'])==10,'ORIGINAL_RESEARCH_NATIVE10')
    entry=pub['source_directory']+'/hermes_deterministic_intake.py';need(owners['entrypoints'].get('/opt/quant-fabric/'+entry)==pub['replacement_source_pins']['hermes_deterministic_intake.py']and owners['import_modules']=={},'NATIVE10_OWNER')
    context=q['native_context'];need(set(context)=={'python','hermes_parent','not_before','expires_at'}and
        now()>=at(context['not_before'])and now()<at(context['expires_at'])and 0<(at(context['expires_at'])-at(context['not_before'])).total_seconds()<=3600,'FRESH_NATIVE_WINDOW')
    activation=dict(schema_version='hermes_zero_model_intake_activation_v2_isolated_sources',mission=MISSION,
        owner_source=manifest['deterministic_issuer_delegation']['owner_source'],active_root_sha256=stage['active_root_sha256'],
        entry={'path':entry,'sha256':pub['replacement_source_pins']['hermes_deterministic_intake.py']},python=context['python'],
        source_pins=pub['replacement_source_pins'],hermes_parent=context['hermes_parent'],request=ref2(request_ref),
        not_before=context['not_before'],expires_at=context['expires_at'],source_directory=pub['source_directory'])
    activation_ref=put('intake-activation.candidate.json',activation)
    argv=['/opt/quant-fabric/'+context['python']['path'],'-I','-B','-S','/opt/quant-fabric/'+pub['source_directory']+'/research_consumer_bootstrap.py',
        '--root','/opt/quant-fabric','--scope','/opt/quant-fabric/'+q['native_publication_ref']['path'],'--scope-sha256',q['native_publication_ref']['sha256'],
        '--owner-scope','/opt/quant-fabric/'+q['native_owners_ref']['path'],'--owner-scope-sha256',q['native_owners_ref']['sha256'],
        '--entry','/opt/quant-fabric/'+entry,'--','--root','/opt/quant-fabric','--request-path',request_ref['path'],'--request-sha256',request_ref['sha256']]
    return put('SEALED_REQUEST_BUILD.json',dict(schema='original_owned_threeleaf_native_request_build_v1',request_ref=request_ref,
        activation_candidate_ref=activation_ref,activation_applied=False,exact_Hermes_native_argv=argv,
        root_review_policy_candidate_ref=c['review_policy_candidate_ref'],source10_uploaded_or_loaded_by_this_builder=False,
        expected_actual_intake_receipt_path='11_packages/research_supply/intake-'+request_ref['sha256']+'/delegation-receipt.json',
        constructed_by=AUTHOR,reviewers=reviewers,new_grant=False,native_executed=False))

def main():
    global ROOT,OUT
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--root',required=True,type=Path)
    a.add_argument('--phase',required=True,choices=['scope','criteria','manifest','seal']);a.add_argument('--request-path',required=True)
    a.add_argument('--request-sha256',required=True);a.add_argument('--output-prefix',required=True);v=a.parse_args()
    ROOT=v.root;need(ROOT.is_absolute()and ROOT.resolve(strict=True)==ROOT,'PHYSICAL_ROOT')
    need(re.fullmatch(r'04_reports/r19-owned-v2-threeleaf-[a-z0-9-]{1,64}',v.output_prefix),'FINITE_REPORT_PREFIX')
    OUT=ROOT/v.output_prefix;need(not OUT.exists()and OUT.parent.resolve(strict=True)==OUT.parent,'CREATE_ONLY_OUTPUT')
    request=obj({'path':v.request_path,'sha256':v.request_sha256});os.umask(0o077);OUT.mkdir(mode=0o700)
    result={'scope':scope_phase,'criteria':criteria_phase,'manifest':manifest_phase,'seal':seal_phase}[v.phase](request)
    print(json.dumps({'phase':v.phase,'artifact':result,'Source_data_only':True,'new_grant':False,'native_executed':False,'runtime_GO':False},sort_keys=True))

if __name__=='__main__':main()
