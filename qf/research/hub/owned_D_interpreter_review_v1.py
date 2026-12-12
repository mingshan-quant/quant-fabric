"""One versioned original-Signer engineering review; no key or new issuer."""
from datetime import datetime,timezone
import hashlib,json,re
from pathlib import Path
import stat

SCOPE='FIXED_D_INTERPRETER_ENGINEERING_ONLY'
MANIFEST='owned_D_interpreter_engineering_acceptance_manifest_v1'
REQUEST='hermes_zero_model_fixed_D_probe_request_v1'
POLICY='09_configs/owned_D_interpreter_review_policy_v1.json'
POINTER='09_configs/owned_D_interpreter_probe_grant_activation_v1.json'
CASE='owned-D-interpreter-job-v1'
TASK='worker-startup-owned-D-interpreter-job-v1-20261020-r1'
MAIN={'path':'MAIN_FIXED_D_INTERPRETER_JOB_CANARY_SOURCE_DECISION_R2.json','bytes':3317,
    'sha256':'33b3e4bd3f18892c19e965f67c819d581d4f6ed7482d83d62c415e5b926746a4'}
SOURCE_POLICY={'path':'11_packages/research_programs/ft9-first-real-research-20261018-r1/owned-v2/owned_D_interpreter_canary_Source_policy_r2.json',
    'bytes':887,'sha256':'653ccf59a185d04a04d6dbe4a1f7461d7c842d4554fa29eddbdf377ab63eee92'}
R19='1a78825e89f5f883c326635f3859a27163012b2a305628a56f164014a067e9e4'
CRITERIA_SHA='070d545885e73612b4e0d1c213b016b25ae5a872ed1d57f3016e364bd42d6ced'
CRITERIA_PATH='04_reports/r19-fixed-D-interpreter-canary-20261020-r1/frozen-criteria-r2.json'
FIELDS={'schema','mission','batch','node_id','task_id','task_type','qualification_case',
    'worker_generation','worker_identity','probe_policy_ref','Main_scope_ref',
    'Main_runtime_authorization_ref','R19_owner_ref','legacy_obligations_ref',
    'Root_api_source_sha256','Root_resource_reader_source_sha256','not_before',
    'expires_at','max_executions','paid_API_calls','business_D_writes','research_authority','canonical_runtime_pid'}
REQUIRED=['owner_R19_and_actual_Main_runtime_authority','fixed_D_interpreter_Source_and_single_task',
    'same_canonical_node_GEN_and_finite_Job_budget','qualified_Hermes_native_intake_and_three_scoped_reviews',
    'original_signer_registry_and_CAS_activation','no_research_or_paid_or_trading_authority']
FORBIDDEN=['nonfixed_task_emission_or_arbitrary_command','D_business_write_or_paid_API_or_trading',
    'automatic_retry_or_process_limit_increase','expired_research_delegation_reuse_or_old_charge_refund',
    'active_root_or_history_mutation','self_declared_canonical_acceptance',
    'old_compatibility_criteria_reuse','faked_native_parent_or_credentials']


def need(ok,code):
    if not ok:raise ValueError('owned_D_probe_review:'+code)


def enc(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def exact(a,b):return enc(a)==enc(b)
def sha(raw):return hashlib.sha256(raw).hexdigest()


def selected(manifest):
    return ('owned_interpreter_probe_grant'in manifest or manifest.get('schema_version')==MANIFEST or
        manifest.get('review_scope')==SCOPE)


def protected(root,path):
    root=Path(root);path=Path(path)
    need(path.is_absolute()and path.is_relative_to(root)and path.resolve()==path,'PROTECTED_PATH')
    for p in (path,*path.parents):
        s=p.lstat();need(not stat.S_ISLNK(s.st_mode)and s.st_uid==0 and not s.st_mode&0o022,
            'PROTECTED_PUBLICATION')
        if p==root:break


def read(root,path):
    import research_deterministic_grant as g
    protected(root,path);raw=g.raw_file(path,131072)
    return raw,g.decode(raw)


def ref(root,value,whole=False):
    import research_deterministic_grant as g
    need(type(value)is dict and set(value)==({'path','bytes','sha256'}if whole else {'path','sha256'}),
        'REFERENCE_SHAPE')
    raw=g.ref(root,{'path':value['path'],'sha256':value['sha256']},131072)
    if whole:need(type(value['bytes'])is int and value['bytes']==len(raw),'REFERENCE_BYTES')
    return g.decode(raw)


def scope(root,value,*,at=None):
    """Unsigned prospective review; no accepted receipt/result required first."""
    import research_deterministic_grant as g
    need(type(value)is dict and set(value)==FIELDS and
        value['schema']=='owned_D_interpreter_engineering_grant_v2' and value['mission']==g.MISSION and
        value['batch']=='g1g2-ascent-20260926'and value['node_id']=='local-01'and value['task_id']==TASK and
        value['task_type']=='worker_startup_governance_check'and value['qualification_case']==CASE and
        exact(value['probe_policy_ref'],SOURCE_POLICY)and exact(value['Main_scope_ref'],MAIN)and
        type(value['canonical_runtime_pid'])is int and 0<value['canonical_runtime_pid']<=4294967295 and
        type(value['max_executions'])is int and value['max_executions']==1 and
        type(value['paid_API_calls'])is int and value['paid_API_calls']==0 and
        value['business_D_writes']is False and value['research_authority']is False,'FIXED_SCOPE_AND_ZERO_RESEARCH')
    now=datetime.now(timezone.utc)if at is None else g.timestamp(at)
    start,end=g.timestamp(value['not_before']),g.timestamp(value['expires_at'])
    need(start<=now<end and 0<(end-start).total_seconds()<=3600,'FINITE_ENGINEERING_WINDOW')
    sha_re=re.compile('[0-9a-f]{64}')
    need(type(value['worker_generation'])is str and 0<len(value['worker_generation'])<=200 and
        all(type(value[k])is str and sha_re.fullmatch(value[k])for k in
            ('Root_api_source_sha256','Root_resource_reader_source_sha256')),'GEN_AND_ROOT_SOURCE_IDENTITIES')
    ident=value['worker_identity'];keys={'worker_version','package_hash','source_hash','runtime_source_hash','manifest_identity_hash'}
    need(type(ident)is dict and set(ident)==keys and type(ident['worker_version'])is str and
        0<len(ident['worker_version'])<=64 and all(type(ident[k])is str and sha_re.fullmatch(ident[k])
        for k in keys-{'worker_version'}),'CLOSED_WORKER_IDENTITY')
    r19=value['R19_owner_ref'];need(type(r19)is dict and r19.get('sha256')==R19,'R19_OWNER')
    ref(root,r19,True);ref(root,MAIN,True)
    auth=ref(root,value['Main_runtime_authorization_ref'],True)
    expected={'schema':'Main_owned_D_interpreter_runtime_authorization_v2','runtime_issue_load_claim_GO':True,
        'node_id':'local-01','task_id':TASK,'worker_generation':value['worker_generation'],
        'qualification_case':CASE,'canonical_runtime_pid':value['canonical_runtime_pid'],'probe_policy_ref':SOURCE_POLICY,'Main_scope_ref':MAIN,'R19_owner_ref':r19}
    need(exact(auth,expected)and auth.get('runtime_issue_load_claim_GO')is True,'ACTUAL_TYPED_MAIN_RUNTIME_AUTHORITY')
    policy=ref(root,SOURCE_POLICY,True)
    need(set(policy)=={'schema','Main_scope_ref','task_id','executable_bytes','executable_sha256','resource_policy'} and
        policy['schema']=='owned_D_interpreter_canary_Source_policy_v1'and exact(policy['Main_scope_ref'],MAIN)and
        policy['task_id']==TASK and type(policy['executable_bytes'])is int and policy['executable_bytes']==262144 and
        policy['executable_sha256']=='da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6',
        'ACTUAL_FIXED_POLICY_SOURCE')
    budget=policy['resource_policy'];cpu=budget.get('cpu')if type(budget)is dict else None
    need(type(budget)is dict and set(budget)=={'schema','ram_peak_bytes','job_active_process_limit',
        'business_D_writes','research_authority','cpu'}and
        budget['schema']=='owned_interpreter_probe_resources_v2'and
        type(budget['ram_peak_bytes'])is int and 0<budget['ram_peak_bytes']<=2147483648 and
        type(budget['job_active_process_limit'])is int and budget['job_active_process_limit']==2 and
        budget['business_D_writes']is False and budget['research_authority']is False and type(cpu)is dict and
        set(cpu)=={'policy','rate_permyriad','max_cpu_100ns','max_wall_ms','sampling_interval_ms'}and
        cpu['policy']=='WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME'and
        all(type(cpu[k])is int for k in cpu if k!='policy')and 0<cpu['rate_permyriad']<=10000 and
        0<cpu['max_cpu_100ns']<=100000000 and 0<cpu['max_wall_ms']<=20000 and
        1<=cpu['sampling_interval_ms']<=20,'FINITE_TYPED_JOB_BUDGET')
    legacy=ref(root,value['legacy_obligations_ref'],True)
    need(type(legacy)is dict and set(legacy)=={'schema','known_unsettled_floor_bytes','financial_unknown_task_ids',
        'historical_physical_in_actual_D_free','old_expired_non_dispatchable_not_refunded','canonical_inventory_source_ref'} and
        legacy['schema']=='original_canonical_legacy_obligations_retained_v2'and
        type(legacy['known_unsettled_floor_bytes'])is int and legacy['known_unsettled_floor_bytes']>=2415919104 and
        legacy['historical_physical_in_actual_D_free']is True and
        legacy['old_expired_non_dispatchable_not_refunded']is True and
        type(legacy['financial_unknown_task_ids'])is list and len(legacy['financial_unknown_task_ids'])<=256 and
        all(type(v)is str and 0<len(v)<=200 for v in legacy['financial_unknown_task_ids'])and
        len(set(legacy['financial_unknown_task_ids']))==len(legacy['financial_unknown_task_ids']),
        'OLD_FINANCIAL_UNKNOWN_RETAINED')
    return value


def controls(root,manifest,criteria_path,attestation_path,root_sha,*,review_time=None):
    import research_deterministic_grant as g
    root=Path(root)
    need(manifest.get('schema_version')==MANIFEST and manifest.get('review_scope')==SCOPE and
        manifest.get('frozen_review_criteria_required')is True and
        manifest.get('engineering_value_gate_required')is not True,'EXPLICIT_NEW_ENGINEERING_MANIFEST')
    value=scope(root,manifest.get('owned_interpreter_probe_grant'),at=review_time)
    raw,policy=read(root,g.physical(root,POLICY))
    need(type(policy)is dict and set(policy)=={'schema_version','mission','owner_source','R19_owner_ref',
        'active_root_sha256','criteria'}and policy['schema_version']=='owned_D_interpreter_review_policy_v1'and
        policy['mission']==g.MISSION and policy['owner_source']['sha256']==g.OWNER_SHA and
        len(g.ref(root,policy['owner_source']))==14122 and
        exact(policy['R19_owner_ref'],value['R19_owner_ref'])and
        policy['active_root_sha256']==root_sha==g.root_identity(root),'ACTUAL_ORIGINAL_OWNER_ROOT_REVIEW_POLICY')
    path=g.physical(root,policy['criteria']['path'])
    need(Path(criteria_path)==path and policy['criteria']=={'path':CRITERIA_PATH,'sha256':CRITERIA_SHA},
        'REGISTERED_NEW_CRITERIA_PATH')
    cr,criteria=read(root,path)
    need(sha(cr)==CRITERIA_SHA and
        criteria['schema_version']=='owned_D_interpreter_frozen_criteria_v1'and
        criteria['criteria_id']=='r19-fixed-D-interpreter-Job-canary-v2'and criteria['criteria_scope']==SCOPE and
        criteria['active_root_sha256']==root_sha and criteria['original_Owner_upper_sha256']==g.OWNER_SHA and
        all(exact(criteria[key],{k:v for k,v in expected.items()if k!='bytes'})for key,expected in
            [('R19_owner_ref',value['R19_owner_ref']),('Main_scope_ref',MAIN),('probe_policy_ref',SOURCE_POLICY)])and
        len(criteria['required_proofs'])==7 and len(criteria['forbidden_outcomes'])==7 and
        criteria['criteria_is_runtime_authorization']is False and criteria['Root_publication_or_grant_issued']is False,
        'ACTUAL_APPLICABLE_FROZEN_CRITERIA')
    checked=datetime.now(timezone.utc)if review_time is None else g.timestamp(review_time)
    need(g.timestamp(criteria['frozen_at'])<g.timestamp(manifest.get('construction_started_at'))<=checked,
        'REAL_CRITERIA_BEFORE_NEW_MANIFEST_CONSTRUCTION')
    path=Path(attestation_path)
    need(path.is_absolute()and path.is_relative_to(root/'04_reports'),'ATTESTATION_PATH')
    ar,attestation=read(root,path)
    need(attestation.get('active_root_sha256')==root_sha and
        type(attestation.get('judge_runtime_mutated_after_criteria_freeze'))is bool and
        attestation.get('review_scope')==SCOPE and attestation.get('criteria_sha256')==sha(cr)and
        attestation.get('scope_sha256')==sha(enc(value)),'ACTUAL_JUDGE_VISIBILITY')
    return dict(required=True,criteria_path=str(g.physical(root,policy['criteria']['path'])),
        criteria_sha256=sha(cr),judge_runtime_attestation_path=str(path),
        judge_runtime_attestation_sha256=sha(ar),judge_runtime_mutated_after_criteria_freeze=
        attestation['judge_runtime_mutated_after_criteria_freeze'],
        review_independence_state='V9_FIXED_D_ENGINEERING_FROZEN_CRITERIA_NO_HETEROGENEOUS_TRUST')


def inputs(root,request):
    import research_deterministic_grant as g
    import hermes_deterministic_intake as intake
    need(type(request)is dict and set(request)=={'schema_version','manifest','p0','p1','p2',
        'criteria','judge_runtime_attestation','scope_before_sha256'}and request['schema_version']==REQUEST,
        'FIXED_ENGINEERING_REQUEST')
    manifest=g.obj(root,request['manifest'])
    need(Path(request['manifest']['path']).parts[0]=='04_reports'and selected(manifest),
        'FIXED_ENGINEERING_MANIFEST')
    value=scope(root,manifest['owned_interpreter_probe_grant'])
    # Also recheck the current signed tuple against the original canonical node.
    from deterministic_preengine_snapshot import node_snapshot
    node=node_snapshot(root,'local-01');now=datetime.now(timezone.utc)
    need(node.get('canonical_authoritative')is True and node.get('credential_scope')=='node_bound'and
        node.get('runtime_instance_id')==value['worker_generation']and
        type(node.get('runtime_pid'))is int and node['runtime_pid']==value['canonical_runtime_pid']and
        0<=(now-g.timestamp(node['timestamp'])).total_seconds()<=90 and
        all(type(node.get(k))is str and node[k]==v for k,v in value['worker_identity'].items()),
        'ACTUAL_CURRENT_CANONICAL_NODE_NOT_FUTURE_RESULT')
    identities=[]
    for layer in ('p0','p1','p2'):
        result=g.obj(root,request[layer])
        need(result.get('status')=='PASS'and result.get('subject_manifest_sha256')==request['manifest']['sha256']and
            type(result.get('reviewer_identity'))is str and 0<len(result['reviewer_identity'])<=256,
            'ACTUAL_SCOPED_REVIEW:'+layer)
        intake.review_activity(root,result,layer,request['manifest']['sha256'])
        identities.append(result['reviewer_identity'])
    need(type(manifest.get('constructed_by'))is str and bool(manifest['constructed_by'])and
        len(set(identities))>=2 and manifest['constructed_by']!=identities[-1],'REVIEW_INDEPENDENCE')
    for name in ('criteria','judge_runtime_attestation'):g.obj(root,request[name])
    return request,value


def pointer_value(receipt):
    return {'schema':'owned_D_interpreter_probe_activation_v1','enabled':True,'receipt':receipt}


def acceptance_errors(root,payload,manifest,identity):
    try:
        expected=controls(root,manifest,payload.get('criteria_path'),payload.get('judge_runtime_attestation_path'),
            identity.get('active_root_sha256'),review_time=payload.get('reviewed_at'))
        need(all(exact(payload.get(k),v)for k,v in expected.items()if k!='required'),'SIGNED_NEW_CONTROLS_DRIFT')
        return []
    except (ValueError,OSError,KeyError,TypeError):return ['owned_D_interpreter_review_controls_invalid']
