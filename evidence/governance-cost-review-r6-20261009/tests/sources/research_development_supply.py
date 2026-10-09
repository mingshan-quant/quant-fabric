"""Cross-program development supply inside the existing observer control owner.

Only proposes tasks and publishes frozen program inputs. Existing safe ingestion,
Worker transport, canonical results and economic interpretation remain owners.
No model code is evaluated and no economic acceptance is issued here.
"""
import copy
import fcntl
import json
import os
import re
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from research_development_supply_contract import (
    SCHEMA,SAMPLE,QUIESCENT,TERMINAL,FEEDBACK_PROJECTION,encoded,sha,digest,timestamp,
    validate_policy,decision,normalize_proposal,model_request,semantic_dsl,FOLLOWUP_FIELDS,
)

ROOT=Path(os.environ.get('QF_ROOT','/opt/quant-fabric'))
REGISTRY=Path('09_configs/research_programs_v1.json')
STATE=Path('14_ledgers/research_development_supply_state.json')


def _proposal_interface(policy, root=ROOT):
    # Presence, not truthiness: malformed opt-ins must fail in the R9 verifier.
    if 'material_contract' in policy or 'consumer_version' in policy:
        from research_supply_versions import verify_current
        verify_current(root, policy)
        import research_material_contract as interface
    else:
        import research_proposal_interface as interface
    return interface


def load(path):
    return json.loads(path.read_bytes())


def checked(root,ref):
    p=(root/ref['path']).resolve(strict=True)
    p.relative_to(root.resolve())
    if not p.is_file() or sha(p.read_bytes())!=ref['sha256']:
        raise ValueError('supply_reference_identity:'+ref['path'])
    return p


def frozen(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.is_symlink() or path.read_bytes()!=raw:raise ValueError('supply_immutable_conflict:'+str(path))
        return
    # Complete bytes become visible atomically; a killed writer cannot leave a
    # truncated frozen request that would reserve a second model call on restart.
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try:os.link(name,path)
        except FileExistsError:
            if path.read_bytes()!=raw:raise ValueError('supply_immutable_conflict:'+str(path))
        directory=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        os.unlink(name)


def replace_checked(path,before,after):
    if path.is_symlink() or path.read_bytes()!=before:raise ValueError('supply_cas_conflict')
    st=path.stat()
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(after);stream.flush();os.fchmod(stream.fileno(),st.st_mode&0o777)
            if os.geteuid()==0:os.fchown(stream.fileno(),st.st_uid,st.st_gid)
            os.fsync(stream.fileno())
        if path.read_bytes()!=before:raise ValueError('supply_cas_race')
        os.replace(name,path)
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(name):os.unlink(name)


@contextmanager
def lock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def policy_from_registry(root,now):
    registry=load(root/REGISTRY)
    ref=registry.get('development_supply')
    if not ref or ref.get('enabled') is not True:return None,registry
    policy=load(checked(root,ref))
    from research_supply_versions import require_live_policy
    require_live_policy(root, policy)
    validate_policy(policy,now)
    completion_requirement(policy.get('research_profile',{}),policy.get('worker_version'))
    completion_requirement(policy.get('research_profile',{}),(policy.get('worker_identity') or {}).get('version'))
    checked(root,policy['mission_source'])
    checked(root,policy['sop_source'])
    checked(root,policy['template'])
    from research_development_governance import verify_operational_policy
    verify_operational_policy(root, policy, registry)
    return policy,registry


def round_root(root,policy):
    return root/'11_packages/research_supply'/policy['policy_id']/'requests'


def rounds_at(root,policy):
    base=round_root(root,policy)
    if not base.exists():return []
    rounds=[]
    for p in sorted(base.iterdir()):
        if p.name.startswith('.'):continue
        if not p.is_dir() or not p.name.isdigit():raise ValueError('supply_request_directory_identity')
        request=load(p/'request.json')
        if request.get('policy_sha256')!=digest(policy):raise ValueError('supply_request_policy_mismatch')
        row={'sequence':request['sequence'],'request':request,'directory':p}
        if (p/'decision.json').exists():
            row['decision']=load(p/'decision.json')
            if ((p/'publication.json').exists() and row['decision'].get('status')!='PROGRAM_PUBLISHED'):
                raise ValueError('supply_publication_decision_conflict_requires_correction')
        rounds.append(row)
    rounds.sort(key=lambda row:row['sequence'])
    from research_proposal_layout_resume import project_rounds
    return project_rounds(root,policy,rounds)


def canonical_request(root,task_id,floor):
    # A policy watermark is a search hint, never evidence ownership. Exact task
    # identity plus the authenticated request/claim bindings below define scope.
    if not isinstance(task_id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,160}',task_id):
        raise ValueError('supply_request_task_identity')
    deadline=time.monotonic()+10
    c=sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
    c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
    try:
        c.execute('BEGIN')
        out={}
        for name in ('tasks','evidence_index'):
            # Table scan avoids cold random lookups through the commit index,
            # matching canonical_program_rows. Predicate/order/bounds unchanged.
            # CASE preserves exact top-level identity, never substring ownership.
            values=c.execute('SELECT payload_json,commit_seq FROM outbox NOT INDEXED WHERE ledger_path=? AND CASE WHEN instr(payload_json,?)>0 THEN json_extract(payload_json,\'$.task_id\') ELSE NULL END=? ORDER BY commit_seq,ordinal LIMIT 101',
                (str(root/'14_ledgers'/f'{name}.jsonl'),task_id,task_id)).fetchall()
            if len(values)>100:raise ValueError('supply_request_history_limit')
            out[name]=[dict(json.loads(v),_v8_commit_seq=seq) for v,seq in values]
        return out
    finally:c.close()


INGESTION_ANNOTATIONS = frozenset({'compute_profile','estimated_cpu','estimated_mem_mb',
    'estimated_duration_sec','target_pair','authority_binding','admission_binding',
    'runtime_capability_binding'})


def authenticate_archival_request(policy, request, history):
    seq = request.get('sequence')
    task = request.get('task') or {}
    params = task.get('params') or {}
    envelope = {'params','priority','require_worker_version','required_capabilities',
                'source_metric','target_node','task_id','task_type'}
    if (type(seq) is not int or request.get('policy_sha256') != digest(policy)
        or set(task) != envelope
        or task.get('task_id') != policy['policy_id']+'-idea-'+str(seq).zfill(2)
        or params.get('supply_sequence') != seq
        or params.get('supply_policy_sha256') != digest(policy)
        or request.get('context_sha256') != digest(request.get('context'))
        or params.get('challenge_nonce') != digest({'policy':digest(policy),
            'sequence':seq,'context':request.get('context')})[:32]):
        raise ValueError('supply_archival_frozen_identity')
    rows = history.get('tasks') or []
    if not rows:
        raise ValueError('supply_archival_execution_absent')
    for executed in rows:
        for key,value in task.items():
            if key == 'params':
                actual = executed.get('params') or {}
                if (set(actual)-set(value)-INGESTION_ANNOTATIONS
                    or set(value) != set(actual)-INGESTION_ANNOTATIONS
                    or any(k not in actual or actual[k]!=v for k,v in value.items())):
                    raise ValueError('supply_archival_executed_params')
            elif executed.get(key) != value:
                raise ValueError('supply_archival_executed_envelope:'+key)


def received_proposal(root,request,history):
    task=request['task'];rows=history['tasks']
    if not rows:return {'status':'NOT_ADMITTED'}
    latest=rows[-1]
    if latest.get('status') not in TERMINAL:return {'status':'IN_FLIGHT'}
    evidence=[e for e in history['evidence_index'] if e.get('evidence_type')=='deepseek_harness_real_research']
    if not evidence:return {'status':'WAIT_RESULT_CUSTODY'}
    contents={e.get('content_sha256') for e in evidence}
    if len(contents)!=1:raise ValueError('conflicting_proposal_evidence')
    index=evidence[-1];name=index['stored_as']
    if Path(name).name!=name:raise ValueError('proposal_evidence_path')
    raw=(root/'03_evidence/inbox'/name).read_bytes()
    if sha(raw)!=index.get('content_sha256'):raise ValueError('proposal_evidence_hash')
    ev=load(root/'03_evidence/inbox'/name);ev=ev.get('evidence',ev)
    a=index.get('producer_attestation') or {};lineage=a.get('lineage') or {}
    claims=[r for r in rows if r.get('claim_id')==lineage.get('claim_id') and r.get('claim_id')]
    if (a.get('attestation_status')!='VERIFIED' or a.get('runtime_identity_match') is not True or
        a.get('authenticated_scope')!='node_bound' or a.get('conflicts') or not claims or
        latest.get('claim_id')!=lineage.get('claim_id') or
        lineage.get('task_id')!=task['task_id'] or ev.get('task_id')!=task['task_id'] or
        ev.get('node_id')!='local-01' or index['_v8_commit_seq']<=claims[0]['_v8_commit_seq']):
        raise ValueError('proposal_authenticated_claim_binding')
    expected=task['params']
    for key in ('input_artifact','challenge_nonce','research_request'):
        if latest.get('params',{}).get(key)!=expected[key]:raise ValueError('proposal_executed_request_changed:'+key)
    if ev.get('input_artifact')!=expected['input_artifact']:raise ValueError('proposal_executed_source_changed')
    reference={'path':str(root/'03_evidence/inbox'/name),'sha256':sha(raw),
      'task_id':task['task_id'],'claim_id':lineage['claim_id'],'commit_seq':index['_v8_commit_seq'],
      'usage':ev.get('usage',{}),'economic_evidence':False}
    pinned=expected.get('require_research_worker_identity')
    completion=completion_requirement(expected.get('require_research_profile',{}),task.get('require_worker_version'))
    completion_requirement(expected.get('require_research_profile',{}),(pinned or {}).get('version'))
    if completion and not pinned:raise ValueError('proposal_completion_worker_identity_required')
    if ev.get('status_ok') is not True:
        runtime=a.get('runtime_identity') or {}
        identity_matches=(pinned and runtime.get('worker_version','').lstrip('Vv')==pinned['version'] and
            all(runtime.get(k)==pinned[k] for k in ('source_hash','package_hash','manifest_identity_hash')))
        if identity_matches:
            from research_proposal_abstention import verified_null_execution_abstention
            abstention=verified_null_execution_abstention(ev,expected)
            if abstention:
                return {'status':'HONEST_ABSTAIN','reference':dict(reference,abstention_proof=abstention),
                    'reopen_if':abstention['reopen_if'],
                    'reason':'verified_null_contract_abstention; original Worker failure and charge retained; reasons are unverified model priors'}
            from research_proposal_rejection import verified_malformed_proposal
            rejection=verified_malformed_proposal(ev,expected)
            if rejection:
                return {'status':'PROPOSAL_REJECTED','reference':dict(reference,rejection_proof=rejection),
                    'reason':'verified_generated_json_invalid; request remains charged; no economic execution or refund'}
        return {'status':'EXECUTION_FAILURE','reference':reference,'reason':ev.get('failure_reason')}
    if pinned:
        runtime=a.get('runtime_identity') or {}
        if (runtime.get('worker_version','').lstrip('Vv')!=pinned['version'] or
            any(runtime.get(k)!=pinned[k] for k in ('source_hash','package_hash','manifest_identity_hash'))):
            raise ValueError('proposal_worker_runtime_identity')
        verified=verify_profile_proof(ev,expected)
        if verified:reference['completion_verification']=verified
    model=ev.get('model_response')
    if not isinstance(model,dict) or model.get('challenge_nonce')!=expected['challenge_nonce']:
        raise ValueError('proposal_response_nonce')
    if ev.get('model_usage_observable') is not True or not ev.get('usage',{}).get('usage_records'):
        raise ValueError('proposal_unmetered_model_use')
    return {'status':'RECEIVED','model':model,'reference':reference}


def verify_profile_proof(ev,expected):
    profile=expected['require_research_profile']
    completion_requirement(profile,(expected.get('require_research_worker_identity') or {}).get('version'))
    artifact=ev.get('research_artifact') or {}
    run=artifact.get('run') or {};proof=run.get('profile_proof') or {}
    guards=('input_binding_valid','helper_execution_valid','research_profile_guard_valid')
    hashes=(ev.get('input_request_sha256'),artifact.get('prompt_sha256'),run.get('stdout_sha256'))
    if (any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}',v) for v in hashes) or
        any(type(proof.get(k)) is not int for k in ('model_requests','request_attempts','tool_schemas','request_max_tokens')) or
        any(ev.get(k) is not True for k in guards) or proof.get('contract')!=profile['contract'] or
        proof.get('completed') is not True or proof.get('model_requests')!=1 or proof.get('request_attempts')!=1 or
        proof.get('tool_schemas')!=0 or proof.get('policy')!=profile['policy'] or
        proof.get('input_sha256')!=ev.get('input_request_sha256') or
        proof.get('nonce_sha256')!=sha(expected['challenge_nonce'].encode()) or
        proof.get('prompt_sha256')!=artifact.get('prompt_sha256') or
        proof.get('response_sha256')!=run.get('stdout_sha256') or
        proof.get('request_max_tokens')!=profile['policy']['max_tokens'] or
        type(proof.get('output_tokens')) is not int or not 0<=proof['output_tokens']<=profile['policy']['max_tokens'] or
        any(proof.get('identity',{}).get(k)!=profile[k] for k in ('guard_sha256','pins_sha256')) or
        ev.get('model_response',{}).get('input_request_sha256')!=ev.get('input_request_sha256')):
        raise ValueError('proposal_enforced_profile_proof')
    if completion_requirement(profile):
        return verify_completion_proof(ev,profile,proof)


def completion_requirement(profile,worker_version=None):
    """Opt in by frozen policy, never by producer proof or installed version."""
    fields={'completion_policy','completion_policy_sha256','route_selection_basis','approved_route'}
    if not isinstance(profile,dict):raise ValueError('proposal_completion_profile_type')
    version=re.fullmatch(r'[Vv]?(\d+)\.(\d+)\.(\d+)\.(\d+)',str(worker_version or ''))
    requires=version and tuple(map(int,version.groups()))>=(1,1,23,129)
    if not fields.intersection(profile):
        if requires:raise ValueError('proposal_completion_binding_required_for_worker129')
        return None
    versions={
        'qf_structured_completion_v129':{'contract':'qf_structured_completion_v129','reasoning_effort':'low','response_format':'json_object'},
        'qf_structured_completion_v130':{'contract':'qf_structured_completion_v130','reasoning_effort':'none','response_format':'json_object','thinking':'disabled'},
    }
    declared=profile.get('completion_policy')
    if not isinstance(declared,dict) or declared.get('contract') not in versions:
        raise ValueError('proposal_completion_policy')
    completion=versions[declared['contract']]
    if version and tuple(map(int,version.groups()))>=(1,1,23,130) and completion['contract']!='qf_structured_completion_v130':
        raise ValueError('proposal_completion_binding_required_for_worker130')
    if version and tuple(map(int,version.groups()))<(1,1,23,130) and completion['contract']=='qf_structured_completion_v130':
        raise ValueError('proposal_completion_worker_too_old_for_130')
    expected_sha=sha(json.dumps(completion,separators=(',',':')).encode())
    safety={'contract':'qf_research_only_profile_v122','max_requests':1,'max_tokens':8192,
            'max_output_bytes':131072,'timeout_seconds':240,'tools':[],'retries':0}
    if (profile.get('completion_policy')!=completion or
        profile.get('completion_policy_sha256')!=expected_sha or
        encoded(profile.get('policy'))!=encoded(safety) or
        profile.get('route_selection_basis')!='CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN'):
        raise ValueError('proposal_completion_policy')
    if 'approved_route' in profile:
        route=profile['approved_route']
        if (not isinstance(route,dict) or set(route)!={'provider','model'} or
            route.get('provider')!='deepseek-official' or not valid_model_identity(route.get('model'))):
            raise ValueError('proposal_completion_approved_route')
    return completion


def valid_model_identity(value):
    return isinstance(value,str) and 0<len(value)<=256 and value==value.strip() and all(32<ord(c)<127 for c in value)


def completion_usage(record,guard=False):
    """Official guard input excludes cache; session prompt includes it once."""
    if not isinstance(record,dict):raise ValueError('proposal_completion_usage_type')
    required=('inputTokens','outputTokens') if guard else (
        'prompt_tokens','completion_tokens','cache_read_tokens','reasoning_tokens','total_tokens')
    keys=('inputTokens','outputTokens','cacheReadTokens','reasoningTokens','totalTokens') if guard else required
    if (any(k not in record for k in required) or
        any(type(record[k]) is not int or record[k]<0 for k in keys if k in record)):
        raise ValueError('proposal_completion_usage_count')
    if guard:
        cache=record.get('cacheReadTokens',0);prompt=record['inputTokens']+cache
        output=record['outputTokens'];reasoning=record.get('reasoningTokens',0)
        # Missing total is derivable; an explicitly inconsistent zero is not.
        total=record.get('totalTokens',prompt+output)
    else:
        prompt=record['prompt_tokens'];output=record['completion_tokens']
        cache=record['cache_read_tokens'];reasoning=record['reasoning_tokens'];total=record['total_tokens']
    if total!=prompt+output or cache>prompt or reasoning>output or output>8192:
        raise ValueError('proposal_completion_usage_conservation')
    return dict(prompt_tokens=prompt,completion_tokens=output,cache_read_tokens=cache,
                reasoning_tokens=reasoning,total_tokens=total)


def verify_completion_proof(ev,profile,proof):
    completion=completion_requirement(profile)
    artifact=ev.get('research_artifact') or {};run=artifact.get('run') or {}
    route={'provider':proof.get('selected_provider'),'model':proof.get('selected_model')}
    wire={'model':route['model'],'max_tokens':8192,'thinking':completion.get('thinking','enabled'),
          'reasoning_effort':completion['reasoning_effort'],'response_format':'json_object'}
    if (proof.get('completion_policy')!=completion or
        proof.get('completion_policy_sha256')!=profile['completion_policy_sha256'] or
        proof.get('request_reasoning_effort')!=completion['reasoning_effort'] or type(proof.get('wire_requests')) is not int or
        proof['wire_requests']!=1 or encoded(proof.get('wire_policy'))!=encoded(wire) or
        proof.get('finish_kind')!='stop' or proof.get('turn_end_kind')!='completed' or
        proof.get('structured_output_valid') is not True or
        not isinstance(ev.get('model_response'),dict) or
        not re.fullmatch(r'session-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',str(proof.get('session_id','')))):
        raise ValueError('proposal_completion_wire_or_terminal')
    if (route['provider']!='deepseek-official' or not valid_model_identity(route['model']) or
        ('approved_route' in profile and route!=profile['approved_route'])):
        raise ValueError('proposal_completion_route')
    if run.get('usage_guard_session_match') is not True:
        raise ValueError('proposal_completion_usage_match_flag')
    expected_usage=completion_usage(proof.get('usage'),guard=True)
    if completion.get('thinking')=='disabled' and expected_usage['reasoning_tokens']!=0:
        raise ValueError('proposal_non_thinking_reasoning_usage')
    if expected_usage['completion_tokens']!=proof['output_tokens']:
        raise ValueError('proposal_completion_output_count')
    for observed in (artifact.get('usage'),ev.get('usage')):
        if (not isinstance(observed,dict) or type(observed.get('usage_records')) is not int or
            observed['usage_records']!=1 or observed.get('usage_decode_errors')!=[] or
            observed.get('usage_attribution_errors')!=[] or
            observed.get('usage_accounting_contract')!='official_session_attempt_accounting_v129' or
            completion_usage(observed)!=expected_usage):
            raise ValueError('proposal_completion_session_usage')
    return {'contract':completion['contract'],'completion_policy_sha256':profile['completion_policy_sha256'],
            'wire_policy':wire,'selected_route':route,'route_selection_basis':profile['route_selection_basis'],
            'route_approval':'EXACT_FROZEN_ROUTE' if 'approved_route' in profile else 'SUPPORTED_ADAPTER_PER_RUN_SELECTION',
            'provider_served_identity':'UNVERIFIED','proof_scope':'CLIENT_GUARD_AND_OFFICIAL_ADAPTER_REQUEST',
            'usage':expected_usage,'model_requests':1,'wire_requests':1,'economic_evidence':False}


FEEDBACK_SEMANTICS = {
    'version':'development_cost_and_observed_inputs_v3',
    'sample_class':SAMPLE,
    'price_pnl':'price_only',
    'funding_pnl':'signed_funding_added_once',
    'native_profit_abs':'price+funding-fees;native_rounding',
    'net_after_slippage':'native_minus_baseline_slippage',
    'stress_net':'native-alternative_stress;not_double_slippage',
    'scope':'negative_is_valid_not_fabrication;not_family_impossibility;not_OOS_or_live',
    'identity':'observed_inputs_not_labels;improvement_allowed_not_new_mechanism',
}


def feedback_text(value,limit):
    """Explicit advisory excerpt, never a replacement for frozen decision text."""
    if value is None:return None
    if not isinstance(value,str):raise ValueError('feedback_text_type')
    # Bound escaped JSON as well as ordinary English; non-ASCII costs more argv.
    out=[];used=0
    for char in value:
        size=len(json.dumps(char,ensure_ascii=True))-2
        if used+size>limit:break
        out.append(char);used+=size
    excerpt=''.join(out)
    return {'text':excerpt,'abridged':excerpt!=value,'source_sha256':sha(value.encode())}


def observed_input_feedback(contract):
    dsl=contract.get('execution_contract')
    if not isinstance(dsl,dict):
        return {'status':'UNKNOWN_NO_TYPED_EXECUTION_CONTRACT'}
    normalized=semantic_dsl(dsl)
    features=normalized['features']
    sources={digest(f['source']):f['source'] for f in features if f['source'].get('kind')!='feature'}
    transforms={digest(t):t for f in features for t in f.get('transforms',[])}
    out={'sources':[sources[k] for k in sorted(sources)],
         'transforms':[transforms[k] for k in sorted(transforms)],
         'feature_expression_sha256':digest(features),'execution_key':digest(normalized),
         'information_role':contract.get('information_role','UNKNOWN'),
         'independent_mechanism_increment':contract.get('independent_mechanism_increment',False)}
    if len(encoded(out))>4000:raise ValueError('feedback_input_summary_bound')
    return out


def compact_proposal_feedback(row):
    """Bound model-facing advisory prose; original request/decision stay owners."""
    out={k:copy.deepcopy(row[k]) for k in ('task_id','status','execution_key',
            'decision_reference','request_reference') if row.get(k) is not None}
    out['projection']='advisory_excerpts_v1_not_full_decision'
    out['scope']='proposal_or_engineering_not_economic_reject'
    for key,limit in (('reason',160),('hypothesis',160)):
        if row.get(key):out[key]=feedback_text(row[key],limit)
    detail=row.get('rejection_detail')
    if isinstance(detail,dict) and detail:
        # Bounded diagnosis of a FORMAT/validator rejection; never economic results.
        kept={}
        for key in ('followup_keys','experiment_kind','declared_parent_lineage','startup_candle_count','startup_allowed_range'):
            value=detail.get(key)
            if value is None:continue
            if isinstance(value,list):value=[str(x)[:64] for x in value[:12]]
            elif isinstance(value,str):value=value[:160]
            elif isinstance(value,(int,float)):pass
            else:value=str(value)[:160]
            kept[key]=value
        if kept:
            # R60 review fixes: scalar diagnostics survive truncation (priority order,
            # list trimmed first); non-finite numbers stringified so the digest never
            # raises; any unexpected shape degrades to omission, never a build crash.
            for key,value in list(kept.items()):
                if isinstance(value,float) and (value!=value or value in (float('inf'),float('-inf'))):
                    kept[key]=str(value)
            ordered={}
            for key in ('startup_candle_count','startup_allowed_range','experiment_kind','declared_parent_lineage','followup_keys'):
                if key in kept:ordered[key]=kept[key]
            for key,value in kept.items():
                if key not in ordered:ordered[key]=value
            text=json.dumps(ordered,sort_keys=False,separators=(',',':'))
            try:
                source_sha=digest(detail)
            except (ValueError,TypeError):
                source_sha=sha(json.dumps(detail,sort_keys=True,ensure_ascii=True,default=str).encode())
            out['rejection_detail']={'text':text[:600],'abridged':len(text)>600,'source_sha256':source_sha}
    if row.get('reopen_if'):
        values=row['reopen_if']
        if not isinstance(values,list) or any(not isinstance(v,str) for v in values):
            raise ValueError('feedback_reopen_type')
        out['reopen_if']={'count':len(values),'source_sha256':digest(values),
                          'excerpts':[feedback_text(v,96)['text'] for v in values[:3]],
                          'abridged':True}
    return out


def compact_context(program,selection,evidence,rounds,root=ROOT):
    summaries=[]
    for trial,ref in evidence.items():
        interp=ref.get('development_interpretation') or {}
        cash=interp.get('cashflow') or {}
        totals=cash.get('totals') or {}
        definition=next(t for t in program['trials'] if t['trial_id']==trial)
        contract=load(checked(root,{'path':definition['strategy_contract_path'],'sha256':definition['strategy_contract_sha256']}))
        task=load(checked(root,{'path':definition['task_payload_path'],'sha256':definition['task_payload_sha256']}))
        params=task['params'];cost=params.get('cashflow_evidence_contract') or {}
        summaries.append({'trial':trial,'evidence_sha256':ref.get('sha256'),
          'mechanism':contract.get('economic_mechanism'),'intervention':feedback_text(contract.get('fresh_reason'),96),
          'task_id':task['task_id'],'currency':params.get('stake_currency','UNKNOWN'),
          'cost_policy':{k:cost[k] for k in ('fee_rate_per_leg','slippage','preregistered_stress') if k in cost},
          'observed_input':observed_input_feedback(contract),
          'classification':interp.get('classification'), 'cashflow_count':cash.get('count'),
          'cashflow':{k:totals[k] for k in ('price_pnl','funding_pnl','fees','native_profit_abs','slippage_cost','net_after_slippage','stress_net') if k in totals}})
    previous=[compact_proposal_feedback({'status':r['decision']['status'],'reason':r['decision'].get('reason'),
               'hypothesis':r['decision'].get('hypothesis'),'execution_key':r['decision'].get('execution_key'),
               'rejection_detail':r['decision'].get('rejection_detail')}
              ) for r in rounds if r.get('decision')][-4:]
    observed_trials=[t for t in program['trials'] if t['trial_id'] in evidence]
    if not observed_trials:
        # A review-settled program (research_program_review) has no consumed trial
        # by construction; build an explicitly parentless context whose only
        # outcome data is the review record (raw, unconsumed). Never a fabricated
        # lineage, never a consumed-outcome claim.
        from research_program_review import reviewed_context
        reviewed=reviewed_context(root,program,selection)
        if reviewed is None:raise ValueError('supply_no_consumed_development_parent')
        value,ref=reviewed
        return {'predecessor_program':program['program_id'],'predecessor_state':selection['status'],
          'parent_trial':None,'parent_lineage':None,'parent_evidence_refs':[],
          'development_results':[],
          'review_settled':{'parentless':True,'disposition_sha256':ref['sha256'],
            'covered':[c.get('trial_id') for c in value['covered_trials']]},
          'previous_proposals':previous,'economic_feedback_semantics':copy.deepcopy(FEEDBACK_SEMANTICS),
          'no_protected_outcomes':True,'independent_positive_claim':False,
          'feedback_projection_version':FEEDBACK_PROJECTION}
    parent=observed_trials[-1]
    parent_params=load(checked(root,{'path':parent['task_payload_path'],'sha256':parent['task_payload_sha256']}))['params']
    refs=[{'path':r['path'],'sha256':r['sha256']} for r in evidence.values() if r.get('path') and r.get('sha256')]
    return {'predecessor_program':program['program_id'],'predecessor_state':selection['status'],
      'parent_trial':parent['trial_id'],'parent_lineage':parent_params['semantic_lineage_sha256'],
      'parent_evidence_refs':refs,
      'development_results':summaries,'previous_proposals':previous,
      'economic_feedback_semantics':copy.deepcopy(FEEDBACK_SEMANTICS),
      'no_protected_outcomes':True,'independent_positive_claim':False,
      'feedback_projection_version':FEEDBACK_PROJECTION}


HISTORICAL_PARENT = 'development_historical_parent_selection_v1'
HISTORICAL_PUBLICATION_SHA256 = 'f573014b51191dfa38efcee85433a5b8cf604b0a9f0505df287e7757a356f08f'


def _historical_json(root,ref,limit):
    """Read a bounded source reference, retaining optional byte-length identity.

    This is source custody, not a signature/resource or result authenticator.
    The existing governed policy and controller remain those authenticators.
    """
    if (type(ref) is not dict or set(ref)-{'path','sha256','bytes'} or
        not {'path','sha256'} <= set(ref) or type(ref['path']) is not str or
        not re.fullmatch(r'[0-9a-f]{64}',str(ref['sha256']))):
        raise ValueError('historical_parent:reference_shape')
    path=Path(ref['path'])
    if (path.is_absolute() or not path.parts or '\\' in ref['path'] or
        any(p in {'.','..'} for p in ref['path'].split('/')) or str(path)!=ref['path']):
        raise ValueError('historical_parent:reference_path')
    p=root.resolve()
    for part in path.parts:
        p=p/part
        if p.is_symlink():raise ValueError('historical_parent:reference_symlink')
    if not p.is_file() or p.stat().st_size>limit:
        raise ValueError('historical_parent:reference_bound')
    raw=p.read_bytes()
    if len(raw)>limit or sha(raw)!=ref['sha256']:
        raise ValueError('historical_parent:reference_drift')
    if 'bytes' in ref and (type(ref['bytes']) is not int or ref['bytes']!=len(raw)):
        raise ValueError('historical_parent:reference_bytes')
    def pairs(items):
        value={}
        for k,v in items:
            if k in value:raise ValueError('historical_parent:duplicate_json_key')
            value[k]=v
        return value
    value=json.loads(raw,object_pairs_hook=pairs,
        parse_constant=lambda x: (_ for _ in ()).throw(ValueError('historical_parent:nonfinite')))
    if type(value) is not dict:raise ValueError('historical_parent:source_object')
    return value


def _historical_claim_projection(tasks, descriptor):
    """One claim event may project claimed then running within one commit.

    Preserve the claim's complete non-state payload and commit provenance.
    This is not generic deduplication or permission to accept a different claim.
    """
    rows=[r for r in tasks if r.get('task_id')==descriptor['task_id'] and
          r.get('_v8_commit_seq')==descriptor['claim_commit_seq']]
    claimed=[r for r in rows if r.get('status')=='claimed']
    if (not 1<=len(rows)<=2 or len(claimed)!=1 or
        any(r.get('claim_id')!=descriptor['claim_id'] for r in rows)):
        raise ValueError('historical_parent:canonical_claim')
    original=claimed[0]
    if len(rows)==2:
        running=[r for r in rows if r.get('status')=='running']
        if len(running)!=1:raise ValueError('historical_parent:canonical_claim_projection')
        other=running[0]
        # Running-state fields and per-projection metadata may change. All
        # task, params, claim, generation, lease identity and commit-level
        # metadata remain byte-semantically equal.
        state={'status','event','timestamp','running_at','running_by',
               '_v8_projection_ordinal','_v8_payload_sha256'}
        stable=lambda r:{k:v for k,v in r.items() if k not in state}
        if stable(original)!=stable(other):
            raise ValueError('historical_parent:canonical_claim_projection_conflict')
        if ('running_by' in other and 'claimed_by' in original and
            other['running_by']!=original['claimed_by']):
            raise ValueError('historical_parent:canonical_claim_actor_conflict')
        if ('_v8_projection_ordinal' in original or '_v8_projection_ordinal' in other):
            ordinals=[r.get('_v8_projection_ordinal') for r in (original,other)]
            if (any(type(v) is not int or v<0 for v in ordinals) or ordinals[0]>=ordinals[1]):
                raise ValueError('historical_parent:canonical_claim_projection_order')
    return original


def _historical_selection(root,policy,registry,sequence):
    """Select only the policy's explicit reference; reuse canonical authentication.

    No search, ranking, registry rewrite, new grant or synthetic acceptance.
    Receipt construction is not contingent on its future review signature.
    """
    descriptor_ref=policy['historical_parent_selection']
    descriptor=_historical_json(root,descriptor_ref,65536)
    keys={'schema_version','policy_id','target_sequence','latest_predecessor',
          'parent_program','parent_trial','parent_task','parent_evidence','task_id',
          'claim_id','claim_commit_seq','evidence_id','evidence_commit_seq',
          'semantic_lineage_sha256','sample_class','experiment_kind','cashflow_count'}
    if (set(descriptor)!=keys or descriptor['schema_version']!=HISTORICAL_PARENT or
        descriptor['policy_id']!=policy['policy_id'] or
        type(descriptor['target_sequence']) is not int or descriptor['target_sequence']!=sequence or
        descriptor['sample_class']!=SAMPLE or descriptor['experiment_kind']!='MECHANISM_IMPROVEMENT'):
        raise ValueError('historical_parent:descriptor_scope')
    for key in ('task_id','claim_id','evidence_id','parent_trial'):
        if not isinstance(descriptor[key],str) or not 1<=len(descriptor[key])<=256:
            raise ValueError('historical_parent:identifier')
    if not re.fullmatch(r'[0-9a-f]{64}',str(descriptor['semantic_lineage_sha256'])):
        raise ValueError('historical_parent:lineage_shape')
    for key in ('claim_commit_seq','evidence_commit_seq','cashflow_count'):
        if type(descriptor[key]) is not int or descriptor[key]<0:
            raise ValueError('historical_parent:count_or_commit')
    def identity(ref):
        if type(ref) is not dict or not {'path','sha256'} <= set(ref):
            raise ValueError('historical_parent:registry_reference')
        return {k:ref[k] for k in ('path','sha256')}
    rows=registry['programs']
    active=[r for r in rows if r.get('enabled')]
    if len(active)!=1 or identity(active[0])!=identity(descriptor['latest_predecessor']):
        raise ValueError('historical_parent:latest_predecessor_changed')
    history=[r for r in rows if identity(r)==identity(descriptor['parent_program'])]
    if len(history)!=1 or history[0].get('enabled') or identity(history[0])==identity(active[0]):
        raise ValueError('historical_parent:registered_history_required')
    sources=[(descriptor_ref,65536),(descriptor['latest_predecessor'],1048576),
             (descriptor['parent_program'],1048576),(descriptor['parent_task'],2097152),
             (descriptor['parent_evidence'],16777216)]
    latest=_historical_json(root,descriptor['latest_predecessor'],1048576)
    program=_historical_json(root,descriptor['parent_program'],1048576)
    task=_historical_json(root,descriptor['parent_task'],2097152)
    _historical_json(root,descriptor['parent_evidence'],16777216)
    if not descriptor['parent_evidence']['path'].startswith('03_evidence/inbox/'):
        raise ValueError('historical_parent:evidence_path_scope')
    trials=[t for t in program['trials'] if t['trial_id']==descriptor['parent_trial']]
    if len(trials)!=1:raise ValueError('historical_parent:trial_missing_or_ambiguous')
    trial=trials[0]
    if identity(descriptor['parent_task'])!={'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}:
        raise ValueError('historical_parent:trial_task')
    contract_ref={'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']}
    contract=_historical_json(root,contract_ref,2097152);sources.append((contract_ref,2097152))
    if task['task_id']!=descriptor['task_id'] or task['params']['semantic_lineage_sha256']!=descriptor['semantic_lineage_sha256']:
        raise ValueError('historical_parent:task_lineage')
    # An archived result is observed custody, not permission to dispatch its
    # original program today. The installed controller already exposes this
    # readonly contract, retaining source/claim/native-result authentication
    # without select_trial's current expiration/admission checks.
    from research_program_controller import observed_program_evidence,canonical_program_rows
    evidence=observed_program_evidence(program,root)
    tasks,received=canonical_program_rows(program,root)
    relevant={descriptor['task_id']} | {p['task_id'] for p in program.get('engineering_predecessors',[])}
    latest_tasks={}
    for row in tasks:
        if ((row.get('params') or {}).get('research_program_id')==program['program_id']
                or row.get('task_id') in relevant):
            latest_tasks[row['task_id']]=row
    if not latest_tasks or any(str(row.get('status','')).lower() not in TERMINAL
                               for row in latest_tasks.values()):
        raise ValueError('historical_parent:program_in_flight')
    selection={'status':'HISTORICAL_OBSERVATION_ONLY','execution_eligible':False}
    ref=evidence.get(descriptor['parent_trial'])
    if not isinstance(ref,dict):raise ValueError('historical_parent:consumed_result_required')
    evidence_path=Path(ref['path'])
    relative=str(evidence_path.relative_to(root.resolve())) if evidence_path.is_absolute() else str(evidence_path)
    if ({'path':relative,'sha256':ref['sha256']}!=identity(descriptor['parent_evidence']) or
        ref.get('evidence_id')!=descriptor['evidence_id'] or
        ref.get('kernel_commit_seq')!=descriptor['evidence_commit_seq']):
        raise ValueError('historical_parent:canonical_evidence')
    _historical_claim_projection(tasks,descriptor)
    received=[r for r in received if r.get('task_id')==descriptor['task_id'] and
              r.get('evidence_id')==descriptor['evidence_id'] and
              r.get('kernel_commit_seq')==descriptor['evidence_commit_seq']]
    if len(received)!=1 or descriptor['evidence_commit_seq']<=descriptor['claim_commit_seq']:
        raise ValueError('historical_parent:canonical_claim')
    attestation=received[0].get('producer_attestation') or {}
    if (any((attestation.get('lineage') or {}).get(k)!=descriptor[k] for k in ('task_id','claim_id')) or
        attestation.get('attestation_status')!='VERIFIED' or
        attestation.get('runtime_identity_match') is not True or
        attestation.get('authenticated_scope')!='node_bound' or attestation.get('conflicts')):
        raise ValueError('historical_parent:claim_attestation')
    count=(ref.get('development_interpretation') or {}).get('cashflow',{}).get('count')
    if type(count) is not int or count!=descriptor['cashflow_count']:
        raise ValueError('historical_parent:cashflow_count')
    # The controller can read/recompute custody. A late changed source cannot
    # inherit the authentication of the earlier read, even if its pointer stays.
    for source,limit in sources:_historical_json(root,source,limit)
    if load(root/REGISTRY)!=registry:raise ValueError('historical_parent:registry_drift')
    binding={'schema_version':HISTORICAL_PARENT,'selection_reference':copy.deepcopy(descriptor_ref),
             'parent_program_id':program['program_id'],
             'parent_program':copy.deepcopy(descriptor['parent_program']),
             'parent_task':copy.deepcopy(descriptor['parent_task']),
             'claim_id':descriptor['claim_id'],'claim_commit_seq':descriptor['claim_commit_seq'],
             'evidence_id':descriptor['evidence_id'],'evidence_commit_seq':descriptor['evidence_commit_seq'],
             'sample_class':SAMPLE,'experiment_kind':'MECHANISM_IMPROVEMENT',
             'semantic_lineage_sha256':descriptor['semantic_lineage_sha256'],
             'information_role':'EXPLICIT_EXPOSED_HISTORICAL_PARENT_NOT_LATEST_OR_INDEPENDENT'}
    return latest,program,selection,{descriptor['parent_trial']:ref},task,contract,binding


def selected_compact_context(program,selection,evidence,rounds,root,policy,registry,sequence):
    latest_context=compact_context(program,selection,evidence,rounds,root)
    if 'historical_parent_selection' not in policy:return latest_context
    latest,parent,parent_selection,parent_evidence,_,_,binding=_historical_selection(root,policy,registry,sequence)
    if latest!=program:raise ValueError('historical_parent:latest_program_identity')
    value=compact_context(parent,parent_selection,parent_evidence,rounds,root)
    value.update(predecessor_program=program['program_id'],predecessor_state=selection['status'],
                 historical_parent=binding,latest_predecessor_feedback=latest_context)
    return value


def validate_historical_parent_context(root,policy,registry,sequence,context):
    if 'historical_parent_selection' not in policy:
        if 'historical_parent' in context:raise ValueError('historical_parent:unqualified_context')
        return
    latest,program,selection,evidence,task,_,binding=_historical_selection(root,policy,registry,sequence)
    expected=compact_context(program,selection,evidence,[],root)
    from research_program_controller import program_runtime
    latest_selection,latest_evidence=program_runtime(latest,root)
    latest_expected=compact_context(latest,latest_selection,latest_evidence,[],root)
    latest_feedback=context.get('latest_predecessor_feedback') or {}
    latest_facts={k:v for k,v in latest_expected.items() if k!='previous_proposals'}
    if (context.get('historical_parent')!=binding or
        context.get('predecessor_program')!=latest['program_id'] or
        context.get('predecessor_state')!=latest_selection['status'] or
        context.get('parent_trial')!=expected['parent_trial'] or
        context.get('parent_lineage')!=expected['parent_lineage'] or
        context.get('parent_evidence_refs')!=expected['parent_evidence_refs'] or
        context.get('development_results')!=expected['development_results'] or
        context.get('independent_positive_claim') is not False or
        context.get('no_protected_outcomes') is not True or
        {k:v for k,v in latest_feedback.items() if k!='previous_proposals'}!=latest_facts):
        raise ValueError('historical_parent:context_identity')
    projection=context.get('material_projection')
    if projection is None:raise ValueError('historical_parent:parent_material_required')
    p=task['params'];material_parent=projection['parent']
    # Projection.lineage denotes the source task's ancestor; parent_lineage in
    # this new request denotes that task's own semantic lineage. Do not alias.
    fields={'strategy_class':'strategy_class','source_sha256':'strategy_file_sha256',
            'template_candidate_id':'candidate_id','lineage':'parent_lineage','cost_model':'cost_model'}
    if any(material_parent.get(a)!=p.get(b) for a,b in fields.items()):
        raise ValueError('historical_parent:material_parent_mismatch')


def historical_parent_publication_preflight(policy,context):
    if 'historical_parent' not in context or policy['budget']['max_economic_executions']==0:return
    # Predispatch compatibility, not independent scope acceptance. The existing
    # governed transport/loader checks still precede this call. A marker alone
    # cannot make the legacy publisher support an explicit economic parent.
    import research_development_publication as publication
    try:
        path=Path(publication.__file__).resolve(strict=True)
        valid=(sha(path.read_bytes())==HISTORICAL_PUBLICATION_SHA256 and
            publication.PARENT_REFERENCE_CONTRACT=='explicit_historical_parent_publication_v1' and
            all(Path(getattr(publication,name).__code__.co_filename).resolve()==path
                for name in ('economic_parent_reference','validate_historical_publication')))
    except (AttributeError,OSError,TypeError,ValueError):valid=False
    if not valid:raise ValueError('historical_parent:publication_consumer_contract_required')


def validate_historical_parent_proposal(context,proposal):
    if 'historical_parent' not in context or proposal.get('abstain') is True:return
    if (proposal.get('experiment_kind')!=context['historical_parent']['experiment_kind'] or
        proposal.get('parent_lineage')!=context['parent_lineage']):
        raise ValueError('historical_parent:proposal_relation')


def publish_state(root,policy,status,**extra):
    state={'schema_version':SCHEMA,'generated_at':datetime.now(timezone.utc).isoformat(),
      'policy_id':policy['policy_id'],'policy_sha256':digest(policy),'status':status,
      'next_consumer':policy['review_consumer'],'task_owner':'observer_candidate_bridge',
      'economic_acceptance':False,**extra}
    p=root/STATE;p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():replace_checked(p,p.read_bytes(),encoded(state))
    else:frozen(p,encoded(state))
    return state


def is_supply_task(task):
    params=task.get('params') or {}
    return (task.get('source_metric')=='research_development_supply' or
            'supply_policy_sha256' in params or 'supply_sequence' in params)


def bind_prospective_request_grammar(root,policy,context,material_proof):
    """Only the observer's new initial-context branch calls this constructor."""
    if 'request_grammar_projection' in context:
        raise ValueError('supply_new_context_preexisting_grammar')
    from research_development_material_reopen import prospective_request_grammar
    marker=prospective_request_grammar(root,policy,context,material_proof)
    if marker is not None:
        context['request_grammar_projection']=copy.deepcopy(marker)


def bind_prospective_initial_transport(root,policy,sequence,context):
    """Only new initial-material reuse may acquire an authenticated v4 marker."""
    if 'initial_transport' in context:
        raise ValueError('supply_new_context_preexisting_transport')
    from research_supply_migration import initial_transport_marker
    marker=initial_transport_marker(root,policy,sequence,context)
    if marker is not None:
        context['initial_transport']=copy.deepcopy(marker)


def verify_governance_format_negative(root,policy,request,original_decision):
    """Read-only v2 proof after signed-scope and original canonical authentication."""
    from research_supply_migration import resolve, PROMPT_CAPABILITY_SCHEMA
    scope=resolve(root,policy)
    if scope is None or scope['schema_version']!=PROMPT_CAPABILITY_SCHEMA:
        return None
    basis=scope['reopen_basis']
    if 'negative_interpretation_reference' not in basis:
        return None
    directory=round_root(root,policy)/str(request['sequence']).zfill(3)
    request_ref={'path':str((directory/'request.json').relative_to(root)),
                 'sha256':sha((directory/'request.json').read_bytes())}
    decision_ref={'path':str((directory/'decision.json').relative_to(root)),
                  'sha256':sha((directory/'decision.json').read_bytes())}
    if (request_ref!=basis['prior_request'] or decision_ref!=basis['prior_decision']):
        return None
    if (load(checked(root,request_ref))!=request or load(checked(root,decision_ref))!=original_decision or
        original_decision.get('status')!='EXECUTION_FAILURE' or
        request.get('policy_sha256')!=digest(policy) or
        request.get('context_sha256')!=digest(request.get('context'))):
        raise ValueError('supply_negative_original_binding')
    history=canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
    authenticate_archival_request(policy,request,history)
    observed=received_proposal(root,request,history)
    if (observed['status']!='EXECUTION_FAILURE' or
        observed.get('reference')!=original_decision.get('source_reference')):
        raise ValueError('supply_negative_original_custody')
    reference=observed['reference']
    evidence_ref={'path':str(Path(reference['path']).relative_to(root)), 'sha256':reference['sha256']}
    if evidence_ref!=basis['prior_evidence']:
        raise ValueError('supply_negative_evidence_identity')
    # received_proposal retains failures for mismatched Workers. V2 must reject them.
    indexes=[e for e in history['evidence_index'] if e.get('evidence_type')=='deepseek_harness_real_research']
    runtime=(indexes[-1].get('producer_attestation') or {}).get('runtime_identity') or {}
    pinned=request['task']['params']['require_research_worker_identity']
    if (runtime.get('worker_version','').lstrip('Vv')!=pinned['version'] or
        any(runtime.get(k)!=pinned[k] for k in ('source_hash','package_hash','manifest_identity_hash'))):
        raise ValueError('supply_negative_runtime_identity')
    envelope=load(checked(root,evidence_ref));ev=envelope.get('evidence',envelope)
    expected=request['task']['params']
    from research_proposal_abstention import verified_format_rejected_semantic_abstention_v2
    binding={'policy':scope['policy'], 'prior_request':request_ref, 'prior_decision':decision_ref,
             'prior_evidence':evidence_ref, 'task_id':request['task']['task_id'],
             'params_sha256':sha(json.dumps(expected,ensure_ascii=False,allow_nan=False,sort_keys=True).encode())}
    negative=verified_format_rejected_semantic_abstention_v2(ev,expected,scope,binding=binding)
    if not negative:
        raise ValueError('supply_negative_strict_guards')
    proof={'schema_version':'research_original_format_negative_interpretation_v2',
        'status':'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION', 'authority_scope':'GOVERNANCE_ONLY',
        'prior_request':request_ref, 'prior_decision':decision_ref,
        'original_evidence_sha256':evidence_ref['sha256'], 'original_model_sha256':negative['original_model_sha256'],
        'source_reference':copy.deepcopy(reference), 'limitations':copy.deepcopy(negative['reopen_if']),
        'original_status':'EXECUTION_FAILURE', 'original_format_valid':False,
        'transport_marker':{'type':'json_object'}, 'history_unchanged':True, 'charge_retained':True,
        'refund':False, 'refill':False, 'positive_admission':False, 'economic_promotion':False, 'automatic_retry':False}
    if load(checked(root,basis['negative_interpretation_reference']))!=proof:
        raise ValueError('supply_negative_signed_proof_changed')
    return proof


def verify_material_predecessor(root,policy,proof):
    request=proof['prior_request'];decision_row=proof['prior_decision']
    if proof.get('governance_negative') is not None:
        if (proof['descriptor'].get('schema_version')!='research_supply_material_reopen_v5_expression_capability' or
            verify_governance_format_negative(root,policy,request,proof['original_prior_decision'])!=proof['governance_negative']):
            raise ValueError('supply_material_negative_binding')
        return
    if proof['descriptor'].get('schema_version') in {'research_supply_material_reopen_v2_abstention_successor',
                                                  'research_supply_material_reopen_v4_observed_execution_context'}:
        directory=round_root(root,policy)/str(request['sequence']).zfill(3)
        raw=(directory/'decision.json').read_bytes()
        if (sha(raw)!=proof['descriptor']['prior_decision']['sha256'] or
            json.loads(raw)!=decision_row or decision_row.get('status')!='EXECUTION_FAILURE'):
            raise ValueError('supply_material_original_decision_identity')
        row={'directory':directory,'request':request,'decision':decision_row,'sequence':request['sequence']}
        decision_row=planning_rounds(root,policy,[row])[-1]['decision']
        if (decision_row.get('status')!='HONEST_ABSTAIN' or
            decision_row.get('planning_disposition',{}).get('version')!='verified_null_execution_abstention_v1'):
            raise ValueError('supply_material_verified_abstention_required')
    history=canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
    if proof['descriptor'].get('schema_version') in {'research_supply_material_reopen_v2_abstention_successor',
                                                  'research_supply_material_reopen_v4_observed_execution_context',
                                                  'research_supply_material_reopen_v5_expression_capability'}:
        authenticate_archival_request(policy,request,history)
    received=received_proposal(root,request,history)
    genuine=((received.get('status')=='RECEIVED' and received.get('model',{}).get('abstain') is True and
              received['model'].get('data_limitations')==decision_row['reopen_if']) or
             (received.get('status')=='HONEST_ABSTAIN' and received.get('reopen_if')==decision_row['reopen_if'] and
              received.get('reference',{}).get('abstention_proof',{}).get('contract')=='verified_null_execution_abstention_v1'))
    if (not genuine or
        received.get('reference')!=decision_row['source_reference']):
        raise ValueError('supply_material_reopen_authenticated_abstain')


def validate_request(task,root=ROOT,*,for_admission=True,allow_resolved=False):
    if allow_resolved and for_admission:raise ValueError('supply_resolved_custody_only')
    params=task.get('params') or {}
    if for_admission:
        from research_supply_versions import reject_retired_task
        reject_retired_task(task)
    if not is_supply_task(task):
        registry=load(root/REGISTRY)
        ref=registry.get('development_supply') or {}
        if not ref:return
        named_policy=load(checked(root,ref))
        prefix=named_policy['policy_id']+'-idea-'
        if not str(task.get('task_id','')).startswith(prefix):return
    if for_admission:
        policy,registry=policy_from_registry(root,datetime.now(timezone.utc))
    else:
        # Already-executed custody survives a paused/replaced pointer or expiry.
        # It cannot grant another admission; frozen task and nonce still match.
        match=re.fullmatch(r'([A-Za-z0-9][A-Za-z0-9_.-]{1,80})-idea-([0-9]{2})',str(task.get('task_id','')))
        if not match:raise ValueError('supply_archival_task_identity')
        policy=load(root/'11_packages/research_supply'/match[1]/'policy.json')
        if policy.get('policy_id')!=match[1]:raise ValueError('supply_archival_policy_identity')
        registry=load(root/REGISTRY)
    if not policy or params.get('supply_policy_sha256')!=digest(policy):raise ValueError('supply_admission_policy')
    if not for_admission:
        from research_development_governance import verify_operational_policy
        verify_operational_policy(root, policy, registry, for_admission=False)
    seq=params.get('supply_sequence')
    if type(seq) is not int or not 1<=seq<=policy['budget']['max_proposals']:raise ValueError('supply_admission_sequence')
    path=round_root(root,policy)/str(seq).zfill(3)/'request.json'
    request=load(path)
    if not for_admission:
        validate_policy(policy,timestamp(request['created_at']))
    if request.get('context_sha256')!=digest(request.get('context')):
        raise ValueError('supply_request_context_identity')
    context=request['context']
    if for_admission:
        validate_historical_parent_context(root,policy,registry,seq,context)
        historical_parent_publication_preflight(policy,context)
    if 'delegated_allocation' in policy:
        from research_development_governance import validate_context
        validate_context(root,policy,request,registry,for_admission)
    if 'material_initial' in context:
        from research_development_material_reopen import verify_initial_context
        verify_initial_context(root,policy,context,for_admission=for_admission)
        if for_admission:
            from research_supply_migration import verify_initial_transport
            verify_initial_transport(root,policy,seq,context)
        if for_admission and (registry.get('development_supply') or {}).get('initial_material') != context['material_initial']['descriptor_reference']:
            raise ValueError('supply_initial_material_revoked')
    elif 'material_reopen' in context or ('material_projection' in context and 'delegated_allocation' not in policy):
        from research_development_material_reopen import reconstruct,admission_authority
        proof=reconstruct(root,policy,request)
        if for_admission:admission_authority(registry,proof['context'])
        verify_material_predecessor(root,policy,proof)
    if for_admission:
        from research_supply_migration import transport_admission
        transport_admission(root,policy,seq)
        template=load(checked(root,policy['template']))
        build_request = _proposal_interface(policy, root).build_request
        if request.get('task')!=build_request(root,policy,seq,request['context'],template['model_observations']):
            raise ValueError('supply_request_reconstruction')
    else:
        # Archived custody is authenticated by the executed canonical task and
        # Worker response, not rebuilt using today's prompt/compiler version.
        history=canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
        authenticate_archival_request(policy, request, history)
        received=received_proposal(root,request,history)
        if (received.get('status') not in {'RECEIVED','HONEST_ABSTAIN','PROPOSAL_REJECTED','EXECUTION_FAILURE'}
            or not received.get('reference')):
            raise ValueError('supply_archival_authenticated_execution_required')
    expected=request['task']
    # Ingestion annotations may describe observed runtime, never alter the
    # frozen model budget, input or protocol with an extra producer parameter.
    allowed_annotations=INGESTION_ANNOTATIONS
    if set(params)-set(expected['params'])-allowed_annotations:
        raise ValueError('supply_admission_extra_params')
    for k,v in expected.items():
        if k=='params':
            if any(params.get(pk)!=pv for pk,pv in v.items()):raise ValueError('supply_admission_params')
        elif task.get(k)!=v:raise ValueError('supply_admission_envelope:'+k)
    if (path.parent/'decision.json').exists() and not allow_resolved:raise ValueError('supply_request_already_resolved')


def observed_execution_keys(root,registry,identity=semantic_dsl):
    """Reuse frozen observed DSLs, not names or unexecuted planned cards."""
    from research_program_controller import observed_program_evidence
    refs=registry.get('programs',[])
    if len(refs)>64:raise ValueError('supply_historical_program_bound')
    result=set()
    for ref in refs:
        program=load(checked(root,ref))
        if program.get('sample_class',SAMPLE)!=SAMPLE:continue
        contracts={}
        for trial in program['trials']:
            if not trial.get('strategy_contract_path'):continue
            contract=load(checked(root,{'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']}))
            if contract.get('execution_contract'):contracts[trial['trial_id']]=contract['execution_contract']
        if not contracts:continue
        evidence=observed_program_evidence(program,root)
        for trial,contract in contracts.items():
            if trial in evidence:result.add(digest(identity(contract)))
    return result


def planning_rounds(root,policy,rounds):
    """Project authenticated negative dispositions for planning only.

    Finite allocation only admits the verified null-contract abstention. Its
    original failure and reservation remain frozen.
    """
    delegated=('finite_allocation' not in policy and
               bool(policy.get('delegated_allocation',{}).get('parent_resource_allocation')))
    finite=(policy.get('finite_allocation',{}).get('schema_version')=='research_finite_allocation_v1'
            and set(policy['finite_allocation'])=={'schema_version','decision_id','resource_id'}
            and not ({'delegated_allocation','operational_allocation','same_contract_repair'} & set(policy)))
    if not (delegated or finite):
        return rounds
    if not rounds or rounds[-1].get('decision',{}).get('status')!='EXECUTION_FAILURE':
        return rounds
    row=rounds[-1];request=row['request']
    raw=(row['directory']/'decision.json').read_bytes()
    if json.loads(raw)!=row['decision']:
        raise ValueError('supply_original_decision_changed')
    if finite:
        negative=verify_governance_format_negative(root,policy,request,row['decision'])
        if negative is not None:
            result=copy.deepcopy(rounds)
            result[-1]['decision']={**row['decision'], 'status':negative['status'],
                'reason':'governance_only_original_format_rejected; original execution failure and charge retained',
                'reopen_if':copy.deepcopy(negative['limitations']),
                'planning_disposition':{'version':'verified_format_rejected_semantic_abstention_v2',
                    'scope':'ORIGINAL_FORMAT_REJECTED', 'authority_scope':'GOVERNANCE_ONLY',
                    'original_decision_sha256':sha(raw), 'original_status':'EXECUTION_FAILURE',
                    'source_reference':negative['source_reference'], 'history_unchanged':True,
                    'reservation_refunded':False}}
            return result
    history=canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
    if finite:
        authenticate_archival_request(policy,request,history)
    observed=received_proposal(root,request,history)
    if finite:
        if observed['status']!='HONEST_ABSTAIN':
            return rounds
        authenticated_reference={k:v for k,v in observed['reference'].items() if k!='abstention_proof'}
        if (authenticated_reference!=row['decision'].get('source_reference') or
            observed['reference'].get('abstention_proof',{}).get('contract')!='verified_null_execution_abstention_v1' or
            row['decision'].get('source_reference',{}).get('economic_evidence') is not False):
            raise ValueError('supply_finite_abstention_original_evidence_identity')
    if observed['status'] not in {'PROPOSAL_REJECTED','HONEST_ABSTAIN'}:return rounds
    result=copy.deepcopy(rounds)
    result[-1]['decision']={**row['decision'],'status':observed['status'],'reason':observed['reason'],
        'planning_disposition':{'version':('verified_null_execution_abstention_v1' if observed['status']=='HONEST_ABSTAIN'
                                         else 'verified_model_format_rejection_v1'),
          'original_decision_sha256':sha(raw),
          'source_reference':observed['reference'],'history_unchanged':True,'reservation_refunded':False}}
    if observed['status']=='HONEST_ABSTAIN':
        result[-1]['decision']['reopen_if']=copy.deepcopy(observed['reopen_if'])
        result[-1]['decision']['source_reference']=copy.deepcopy(observed['reference'])
    return result


def visible_publication_for_recovery(root,directory,request):
    """An intent is not a published program; only proven visible state is exempt."""
    from research_development_publication import checked_publication_plan,checked_current_publication
    plan=load(directory/'publication-intent.json')
    active=plan['program']
    plan,original,after=checked_publication_plan(directory,request,active)
    receipt=directory/'publication.json'
    if receipt.exists():
        prior=load(receipt)
        if prior.get('status')!='PUBLISHED' or any(prior.get(k)!=v for k,v in plan.items()):
            raise ValueError('supply_recovery_receipt_binding')
    elif (root/REGISTRY).read_bytes()!=after:
        if (root/REGISTRY).read_bytes()!=original:raise ValueError('supply_foreign_registry_preserved')
        return False
    proof=load(directory/'prepublication-validation.json')
    program=load(checked(root,active))
    if (proof.get('program')!=active or proof.get('validated_before_cas') is not True or
        proof.get('registry_after_sha256')!=sha(after) or
        proof.get('package_manifest_sha256')!=program.get('package_manifest_sha256') or
        not program.get('package_manifest_sha256') or
        proof.get('admission_preview',{}).get('semantic_admission')!='PASS'):
        raise ValueError('supply_recovery_prevalidation_binding')
    checked_current_publication(root,active)
    return True


def observer_candidate(root=ROOT):
    """Called only by the existing serialized observer before program selection."""
    from research_supply_versions import terminal_if_current
    with lock(root/'14_ledgers/.research_development_supply.lock'):
        terminal=terminal_if_current(root)
        if terminal is not None:
            policy,state=terminal
            publish_state(root,policy,state.pop('status'),**state)
            return None
    now=datetime.now(timezone.utc)
    policy,registry=policy_from_registry(root,now)
    if policy is None:return None
    with lock(root/'14_ledgers/.research_development_supply.lock'):
        from research_development_governance import maybe_advance
        maybe_advance(root,now)
        policy,registry=policy_from_registry(root,now)
        rounds=rounds_at(root,policy)
        from research_proposal_layout_resume import project_rounds,model_for_round
        rounds=project_rounds(root,policy,rounds,prepare=True)
        for i,row in enumerate(rounds):
            if row['sequence']!=i+1 or i>=policy['budget']['max_proposals']:
                raise ValueError('supply_round_gap_or_duplicate')
            directory=row['directory']
            if row.get('decision') or not any((directory/name).exists() for name in
                                            ('publication.json','publication-intent.json')):continue
            if policy['budget']['max_economic_executions'] == 0:
                raise ValueError('finite_zero_economic_publication_conflict')
            # A visible publication owns its reservation even while its Worker
            # runs. Recover its proof before applying fresh-proposal dedup.
            request=row['request']
            if request.get('context_sha256')!=digest(request.get('context')):
                raise ValueError('supply_request_context_identity')
            # Recovery still verifies an authenticated completed result below;
            # a new-admission revocation does not erase already-executed work.
            validate_request(request['task'],root,for_admission=False)
            history=canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
            received=received_proposal(root,request,history)
            received=model_for_round(root,policy,request,received,directory)
            if received['status']!='RECEIVED':raise ValueError('supply_publication_source_not_verified')
            from deterministic_hypothesis_dsl import validate_execution_contract
            # Keep the new check for pre-CAS intents. Existing visible programs
            # still receive the publisher's full package/metadata revalidation.
            from research_proposal_feasibility import ImpossibleEntries,normalization_failure_record
            visible=visible_publication_for_recovery(root,directory,request)
            try:
                projection=request['context'].get('material_projection') or {}
                scope=(projection['feature_scope'] if projection.get('contract') ==
                       'development_material_projection_v2' else None)
                validate_received = _proposal_interface(policy, root).validate_received
                validate_received(root,policy,request,received['model'])
                proposal=normalize_proposal(received['model'],prior_keys=set(),
                    validate_dsl=validate_execution_contract,entry_feasibility=not visible,feature_scope=scope)
                validate_historical_parent_proposal(request['context'],proposal)
            except ImpossibleEntries as exc:
                frozen(directory/'decision.json',encoded({**normalization_failure_record(exc),
                    'source_reference':received['reference'],'resolved_at':now.isoformat(),
                    'recovery':'UNPUBLISHED_INTENT_REJECTED_HISTORY_PRESERVED'}))
                continue
            if proposal['abstain'] or (proposal.get('parent_lineage') and
                                     proposal['parent_lineage']!=request['context']['parent_lineage']):
                raise ValueError('supply_publication_proposal_binding')
            from research_development_publication import publish_program
            historical_parent_publication_preflight(policy,request['context'])
            published=publish_program(root,policy,request,proposal,received['reference'],directory)
            frozen(directory/'decision.json',encoded({'status':'PROGRAM_PUBLISHED','program':published,
                'execution_key':proposal['execution_key'],'hypothesis':proposal['hypothesis'],
                'source_reference':received['reference'],'resolved_at':now.isoformat(),
                'recovery':'VERIFIED_DURABLE_PUBLICATION_NO_NEW_RESERVATION'}))
        # Recovery may have finished a previously interrupted registry CAS.
        registry=load(root/REGISTRY)
        active=[x for x in registry['programs'] if x.get('enabled')]
        if len(active)!=1:raise ValueError('supply_program_owner_ambiguous')
        program=load(checked(root,active[0]))
        from research_program_controller import program_runtime
        selection,evidence=program_runtime(program,root)
        rounds=rounds_at(root,policy)
        planning=planning_rounds(root,policy,rounds)
        format_negative=(bool(planning) and planning[-1]['decision'].get('status')==
                         'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION')
        # Original allocator gates (expiry, quiescence, caps) run on raw history.
        choose=decision(policy,rounds if format_negative else planning,selection['status'],now)
        if format_negative and choose['status']=='WAIT_SAME_CONTRACT_REPAIR':
            choose={'status':'WAIT_MATERIAL_INPUT_OR_GOVERNANCE',
                    'next_consumer':policy['review_consumer'],
                    'reopen_if':planning[-1]['decision']['reopen_if'],
                    'original_status':'EXECUTION_FAILURE', 'authority_scope':'GOVERNANCE_ONLY'}
        projected_abstention=(planning[-1]['decision'] if planning and
            planning[-1].get('decision',{}).get('status')=='HONEST_ABSTAIN' and
            planning[-1]['decision'].get('planning_disposition') else None)
        if projected_abstention:
            disposition={k:copy.deepcopy(projected_abstention[k]) for k in
                ('status','reason','reopen_if','planning_disposition')}
            path=rounds[-1]['directory']/'planning-abstention-disposition.json'
            frozen(path,encoded(disposition))
            choose.update(reason=disposition['reason'],reopen_if=disposition['reopen_if'],
                planning_disposition_reference={'path':str(path.relative_to(root)),'sha256':sha(path.read_bytes())},
                reason_authority='UNVERIFIED_MODEL_PRIOR_NOT_SOURCE_AVAILABILITY_FACT')
        material=None
        if choose['status']=='WAIT_MATERIAL_INPUT_OR_GOVERNANCE':
            from research_development_material_reopen import eligible
            material=eligible(root,policy,registry,rounds if format_negative else planning,choose,now)
            if material is not None:
                verify_material_predecessor(root,policy,material)
                choose={'status':'PREPARE_REQUEST','sequence':material['descriptor']['target_sequence']}
        if choose['status'].startswith('WAIT_'):
            publish_state(root,policy,choose.pop('status'),**choose)
            return None
        if choose['status']=='PREPARE_REQUEST':
            from research_supply_migration import transport_admission
            try:
                transport_admission(root,policy,choose['sequence'])
            except ValueError as error:
                if str(error) != 'consumer_migration:transport_admission_held':
                    raise
                publish_state(root,policy,'WAIT_TRANSPORT_RUNTIME_QUALIFICATION',
                    new_request_created=False,existing_history_preserved=True)
                return None
            context=selected_compact_context(program,selection,evidence,planning,root,policy,registry,choose['sequence'])
            if 'delegated_allocation' in policy:
                from research_development_governance import bind_context
                context=bind_context(root,policy,context)
            initial=(registry.get('development_supply') or {}).get('initial_material')
            # R58: a proven model-format rejection keeps the SAME frozen exposed
            # material available for the next bounded proposal. The material itself
            # was not the withdrawal cause (that path stays with HONEST_ABSTAIN ->
            # material_reopen); reuse claims no new information and preserves
            # history, budget and sample class.
            previous_rejection=(bool(rounds) and (rounds[-1].get('decision') or {}).get('status')
                                in {'PROPOSAL_REJECTED','PROPOSAL_VALIDATED_NO_EXECUTION'})
            if initial is not None and (not rounds or previous_rejection):
                from research_development_material_reopen import initial_material
                proof=initial_material(root,policy,initial)
                context['material_initial']=proof['context']
                context['material_projection']=proof['projection']
                bind_prospective_request_grammar(root,policy,context,proof)
                if previous_rejection:
                    context['material_reuse_basis']={'previous_sequence':rounds[-1]['sequence'],
                        'previous_status':rounds[-1]['decision']['status'],
                        'material_role':'REUSED_FROZEN_INPUT_NOT_NEW_INFORMATION'}
                # A current v5 first-request scope may opt in without a fake
                # past rejection. v4 sequence1 still returns no marker.
                bind_prospective_initial_transport(root,policy,choose['sequence'],context)
            if material is not None:
                context['material_reopen']=material['context']
                context['material_projection']=material['projection']
                if material.get('request_grammar_projection') is not None:
                    context['request_grammar_projection']=copy.deepcopy(material['request_grammar_projection'])
                if material.get('observed_execution_context') is not None:
                    context['observed_execution_context']=material['observed_execution_context']
                if material.get('expression_capability') is not None:
                    context['expression_capability']=material['expression_capability']
                    context['expression_previous_abstention']=material['expression_previous_abstention']
                if material.get('feedback_correction') is not None:
                    context['feedback_correction']=material['feedback_correction']
                if 'governed_material' in context:
                    context['governed_material'].update(
                        projection_reference=copy.deepcopy(material['context']['projection_reference']),
                        authority_reference=copy.deepcopy(material['context']['authority_reference']),
                        material_fingerprint=material['context']['material_fingerprint'])
            if policy.get('worker_version')=='1.1.23.132' and 'material_projection' not in context:
                publish_state(root,policy,'WAIT_MODEL_READABLE_MATERIAL',
                    reason='Complete frozen source material must pass preflight before a paid request',
                    reopen_if=['Register hash-bound initial_material or a valid material_reopen in the existing supply pointer'])
                return None
            template=load(checked(root,policy['template']))
            observations=template['model_observations']
            build_request = _proposal_interface(policy, root).build_request
            validate_historical_parent_context(root,policy,registry,choose['sequence'],context)
            historical_parent_publication_preflight(policy,context)
            task=build_request(root,policy,choose['sequence'],context,observations)
            request={'schema_version':SCHEMA,'policy_sha256':digest(policy),'sequence':choose['sequence'],
              'created_at':now.isoformat(),'task':task,'predecessor_program':active[0],
              'context':context,'context_sha256':digest(context),'budget_reservation':'counts_even_if_never_executed'}
            if 'delegated_allocation' in policy:
                from research_development_governance import validate_context
                validate_context(root,policy,request,registry)
            directory=round_root(root,policy)/str(choose['sequence']).zfill(3)
            frozen(directory/'request.json',encoded(request))
        else:
            row=rounds[choose['sequence']-1];request=row['request'];directory=row['directory'];task=request['task']
        history=canonical_request(root,task['task_id'],policy['canonical_floor'])
        received=received_proposal(root,request,history)
        received=model_for_round(root,policy,request,received,directory)
        if received['status']=='NOT_ADMITTED':
            validate_request(task,root)
            publish_state(root,policy,'IDEA_REQUEST_READY',task_id=task['task_id'],sequence=request['sequence'])
            return {'candidate':'research_development_supply','planned_task':task,'target_pair':policy['asset']}
        if received['status'] in {'IN_FLIGHT','WAIT_RESULT_CUSTODY'}:
            publish_state(root,policy,received['status'],task_id=task['task_id']);return None
        result={'status':received['status'],'source_reference':received['reference'],'resolved_at':now.isoformat()}
        if received.get('reason'):result['reason']=received['reason']
        if received['status']=='HONEST_ABSTAIN':result['reopen_if']=copy.deepcopy(received['reopen_if'])
        if received['status']=='RECEIVED':
            from deterministic_hypothesis_dsl import validate_execution_contract
            keys={r['decision']['execution_key'] for r in rounds if r.get('decision',{}).get('execution_key')}
            keys.update(observed_execution_keys(root,registry))
            from fresh_behavior_identity import behavior_dsl
            # A historical coverage failure is an engineering fault, not a
            # rejection of the current producer's hypothesis.
            observed=observed_execution_keys(root,registry,identity=behavior_dsl)
            try:
                projection=request['context'].get('material_projection') or {}
                scope=(projection['feature_scope'] if projection.get('contract') ==
                       'development_material_projection_v2' else None)
                validate_received = _proposal_interface(policy, root).validate_received
                validate_received(root,policy,request,received['model'])
                proposal=normalize_proposal(received['model'],prior_keys=keys,
                    validate_dsl=validate_execution_contract,feature_scope=scope)
                validate_historical_parent_proposal(request['context'],proposal)
                _anno=sorted(set((received['model'].get('freqtrade_followup') or {}))-FOLLOWUP_FIELDS)
                if _anno:
                    result['tolerated_followup_annotations']=_anno[:8]
                if not proposal['abstain']:
                    if digest(behavior_dsl(proposal['execution_contract'])) in observed:
                        raise ValueError('duplicate_observed_behavior_requires_separate_governed_replication')
                if proposal.get('parent_lineage') and proposal['parent_lineage']!=request['context']['parent_lineage']:
                    raise ValueError('proposal_parent_mismatch:'+str(proposal.get('parent_lineage'))[:160])
            except (ValueError,KeyError,TypeError) as exc:
                # Validation failures consume their model reservation, not an
                # economic attempt. A new proposal sees the actual diagnosis.
                from research_proposal_feasibility import normalization_failure_record
                _model=received.get('model')
                _follow=(_model.get('freqtrade_followup') or {}) if isinstance(_model,dict) else {}
                _detail=None
                if isinstance(_follow,dict) and _follow:
                    _ec=_follow.get('execution_contract')
                    _detail={'followup_keys':sorted(str(k) for k in _follow)[:12],
                             'experiment_kind':_follow.get('experiment_kind'),
                             'declared_parent_lineage':(str(_follow.get('parent_lineage'))[:160] if _follow.get('parent_lineage') else None),
                             'startup_candle_count':(dict(_ec).get('startup_candle_count') if isinstance(_ec,dict) else None),
                             'startup_allowed_range':'24..240'}
                result.update(normalization_failure_record(exc,detail=_detail))
            else:
                if proposal['abstain']:
                    result.update(status='HONEST_ABSTAIN',reopen_if=proposal['reopen_if'])
                elif policy['budget']['max_economic_executions'] == 0:
                    result.update(status='PROPOSAL_VALIDATED_NO_EXECUTION',
                        execution_key=proposal['execution_key'],hypothesis=proposal['hypothesis'],
                        economic_evidence=False,reason='SIGNED_FINITE_ECONOMIC_CAP_ZERO')
                else:
                    # Publication errors must retain the request for transaction
                    # recovery, never be counted as an ordinary rejected idea.
                    from research_development_publication import publish_program,ProposalInputError
                    try:
                        published=publish_program(root,policy,request,proposal,received['reference'],directory)
                    except ProposalInputError as exc:
                        result.update(status='PROPOSAL_REJECTED',reason=str(exc)[:500])
                    else:
                        result.update(status='PROGRAM_PUBLISHED',program=published,execution_key=proposal['execution_key'],hypothesis=proposal['hypothesis'])
        frozen(directory/'decision.json',encoded(result))
        publish_state(root,policy,result['status'],task_id=task['task_id'],decision_reference=str(directory/'decision.json'))
        return None
