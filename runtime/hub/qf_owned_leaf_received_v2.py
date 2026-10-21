"""Explicit owned-leaf receipt join; original capsule/cashflow math is reused."""
from pathlib import PureWindowsPath
import hashlib
import json
import math
import re
import qf_owned_leaf_resource_v2 as owned

FIELDS={'schema','task_id','claim_id','worker_generation','runtime_source_hash',
    'params_sha256','request_sha256','stdout_bytes','stdout_sha256','stderr_bytes',
    'stderr_sha256','raw_stderr_exported','input_fully_sent','pipe_threads_closed',
    'returncode','automatic_retry','refund','terminal_marker_committed','host_occupation',
    'job_exit','resource_policy','actual_cpu_100ns','wall_ms','cpu_rate','input_custody',
    'output_custody','parent_projection_is_separate_verifier_job'}
FIELDS.add('range_qualification')


def finite(value):return type(value) in (int,float) and math.isfinite(value)


def path(value,relative=False):
    owned.need(type(value)is str and len(value)<=1024,'RECEIPT_PATH')
    p=PureWindowsPath(value)
    owned.need(str(p)==value and '..'not in p.parts and ':'not in value[2:], 'NO_RECEIPT_ALIAS')
    owned.need((not p.is_absolute() and not p.drive) if relative else
        (p.is_absolute() and p.drive.upper()=='D:'),'FIXED_D_OR_RELATIVE_PATH')
    return p


def commit_ready(result_index,claim):
    """Only the existing Controller's single canonical snapshot supplies this context."""
    context=result_index.get('_owned_final_result_context')
    owned.need(type(context)is dict and set(context)=={'schema','results','latest_task','accepted_task_projections'} and
        context['schema']=='original_canonical_owned_final_result_snapshot_v2' and
        type(context['results'])is list and len(context['results'])<=1000 and
        type(context['latest_task'])is dict and type(context['accepted_task_projections'])is list and
        len(context['accepted_task_projections'])<=1000,'CANONICAL_FINAL_RESULT_SNAPSHOT_REQUIRED')
    latest=context['latest_task']
    owned.need(latest.get('task_id')==claim['task_id'] and
        type(latest.get('_v8_commit_seq'))is int,'CANONICAL_FINAL_TASK')
    rows=[r for r in context['results']if type(r)is dict and
        (r.get('producer_attestation')or{}).get('lineage',{}).get('claim_id')==claim['claim_id']]
    if not rows:
        owned.need(latest.get('status')not in {'completed','success','failed','partial','rejected',
            'cancelled','expired','superseded','archived'},'TERMINAL_TASK_WITHOUT_CANONICAL_RESULT')
        return False
    owned.need(len(rows)==1,'CONFLICTING_CANONICAL_FINAL_RESULT')
    return True


def final_manifest(value,parent,claim,params,result_index,leaf,spec):
    fields={'schema','task_id','claim_id','worker_generation','runtime_source_hash','params_sha256',
        'leaf_source_sha256','namespace_path','observed_at','files','directories','logical_bytes',
        'allocated_bytes','input_custody_sha256','cut','object_columns','objects'}
    owned.need(type(value)is dict and set(value)==fields and
        len(owned.encoded(value))<=4096 and value['schema']=='owned_leaf_final_namespace_manifest_v2' and
        value['cut']=='AFTER_BOTH_STORED_ACK_BEFORE_ORIGINAL_TASK_RESULT' and
        value['object_columns']==['relative','directory','volume_serial','file_id','logical_bytes','allocated_bytes','sha256'],
        'WHOLE_FINAL_MANIFEST_NO_TRUNCATION')
    receipt=parent['owned_leaf_process'];before=receipt['output_custody'];budget=leaf['resource_policy']
    owned.need(all(value[k]==claim[k]for k in ('task_id','claim_id','worker_generation')) and
        value['runtime_source_hash']==receipt['runtime_source_hash'] and
        value['params_sha256']==owned.digest(params) and value['leaf_source_sha256']==leaf['sealed_source_sha256'] and
        value['input_custody_sha256']==owned.digest(receipt['input_custody']) and
        path(value['namespace_path'])==path(before['path']) and
        owned.instant(value['observed_at'])>=owned.instant(before['observed_at']), 'FINAL_MANIFEST_LINEAGE')
    rows=value['objects'];owned.need(type(rows)is list and
        0<len(rows)<=budget['max_created_files']+budget['max_created_directories'],'FINAL_MANIFEST_OBJECT_BOUND')
    names={};identities=set();files=directories=logical=allocated=0
    for row in rows:
        owned.need(type(row)is list and len(row)==7,'FINAL_OBJECT_COMPLETE_COLUMNS')
        name,directory,volume,file_id,size,space,sha=row
        owned.need(type(name)is str and name not in names and type(directory)is bool and
            all(type(v)is int and v>=0 for v in (volume,size,space)) and
            type(file_id)is str and re.fullmatch('[0-9a-f]{32}',file_id) and
            (volume,file_id)not in identities,'FINAL_OBJECT_IDENTITY')
        if name:path(name,relative=True)
        if directory:
            owned.need(sha is None and (name==''or any(v.startswith(name+'\\')for v in spec['allowed_relative_files'])),
                'FINAL_CLOSED_DIRECTORY');directories+=1
        else:
            owned.need(name in spec['allowed_relative_files'] and type(sha)is str and owned.SHA.fullmatch(sha),
                'FINAL_UNKNOWN_FILE_REFUSED');files+=1
        names[name]=row;identities.add((volume,file_id));logical+=size;allocated+=space
    owned.need(''in names and all(type(value[k])is int for k in ('files','directories','logical_bytes','allocated_bytes')) and
        value['files']==files<=budget['max_created_files'] and
        value['directories']==directories<=budget['max_created_directories'] and
        value['logical_bytes']==logical<=budget['output_limit_bytes'] and
        value['allocated_bytes']==allocated<=budget['persistent_limit_bytes'],'FINAL_MANIFEST_AGGREGATES')
    for row in before['records']:
        final=names.get(row['relative'])
        owned.need(final is not None and final[1:4]==[row['directory'],row['volume_serial'],row['file_id']] and
            (row['directory']or final[4:]==[row['logical_bytes'],row['allocated_bytes'],row['sha256']]),
            'RETAINED_OBJECT_CHANGED_BEFORE_COMMIT')
    for name,pointer in (('capsule.evidence',parent['received_capsule']),
            ('result.evidence',{'sha256':result_index['content_sha256'],'bytes':result_index['size_bytes']})):
        row=names.get(name)
        owned.need(row is not None and row[1]is False and row[4]==pointer['bytes'] and row[6]==pointer['sha256'],
            'FINAL_MANIFEST_WHOLE_EVIDENCE_JOIN')
    return value


def final_commit(parent,claim,params,result_index,leaf,spec):
    owned.need(commit_ready(result_index,claim),'FINAL_TASK_RESULT_NOT_YET_ACCEPTED')
    context=result_index['_owned_final_result_context'];latest=context['latest_task']
    row=next(r for r in context['results']if
        (r.get('producer_attestation')or{}).get('lineage',{}).get('claim_id')==claim['claim_id'])
    details=row.get('details');att=row.get('producer_attestation')or{};line=att.get('lineage')or{}
    owned.need(type(details)is dict and len(owned.encoded(details))<=8192 and
        details.get('schema')=='typed_FT9_evidence_reference_return_r1' and
        details.get('parent_execution_contract')=='owned-worker-job-fixed-leaf-v2' and
        details.get('task_id')==claim['task_id'] and details.get('status_ok')is True and
        details.get('result_status')=='success' and details.get('engine_started')is True and
        details.get('research_only')is True and details.get('automatic_retry')is False and
        details.get('refund')is False and details.get('old_charge_released')is False,
        'EXPLICIT_FINAL_CONTROL_RECEIPT')
    # Keep the API's exact UTF-8, default-spaces details_hash algorithm.
    encoded=json.dumps(details,ensure_ascii=False,sort_keys=True,allow_nan=False).encode('utf-8')
    details_hash=hashlib.sha256(encoded).hexdigest()
    result_id='result:'+hashlib.sha256(('local-01|'+claim['task_id']+'|success|'+details_hash).encode()).hexdigest()
    owned.need(row.get('event')=='task_result' and row.get('node_id')=='local-01' and
        row.get('task_id')==claim['task_id'] and row.get('status')=='success' and
        row.get('details_hash')==details_hash and row.get('result_id')==result_id and
        latest.get('result_id')==result_id and latest.get('result_details_hash')==details_hash and
        latest.get('status')=='completed' and latest.get('result_status')=='success' and
        all(latest.get(k)==claim[k]for k in ('claim_id','worker_generation')),
        'ORIGINAL_CANONICAL_DETAILS_HASH_AND_TERMINAL_JOIN')
    canonical=(result_index.get('producer_attestation')or{}).get('runtime_identity')or{}
    runtime=att.get('runtime_identity')or{};artifact=att.get('artifact_binding')or{}
    owned.need(att.get('attestation_status')=='VERIFIED' and att.get('runtime_identity_match')is True and
        att.get('authenticated_scope')=='node_bound' and not att.get('conflicts') and
        att.get('node_id')=='local-01' and line.get('task_id')==claim['task_id'] and
        line.get('claim_id')==claim['claim_id'] and line.get('result_id')==result_id and runtime==canonical,
        'FINAL_RESULT_AUTHENTICATED_IDENTITY')
    envelope={k:row.get(k)for k in ('node_id','task_id','status','summary','details')}
    envelope.update(claim_id=claim['claim_id'],worker_generation=claim['worker_generation'])
    envelope_hash=hashlib.sha256(json.dumps(envelope,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()
    owned.need(artifact.get('bound')is True and artifact.get('hub_computed')is True and
        artifact.get('artifact_id')=='result-envelope:'+result_id and
        artifact.get('artifact_sha256')==envelope_hash and
        all(type(v)is int for v in (row.get('kernel_commit_seq'),latest.get('_v8_commit_seq'),result_index.get('kernel_commit_seq'))) and
        result_index['kernel_commit_seq']<row['kernel_commit_seq']<=latest['_v8_commit_seq'] and
        type(row.get('kernel_committed_at'))is str,'FINAL_RESULT_CANONICAL_COMMIT_ORDER')
    accepted=[t for t in context['accepted_task_projections']if t.get('_v8_commit_seq')==row['kernel_commit_seq'] and
        t.get('event')=='task_lifecycle' and t.get('task_id')==claim['task_id'] and
        t.get('result_id')==result_id and t.get('result_details_hash')==details_hash and
        t.get('status')=='completed' and t.get('result_status')=='success' and
        all(t.get(k)==claim[k]for k in ('claim_id','worker_generation'))]
    owned.need(len(accepted)==1,'ATOMIC_RESULT_AND_TASK_PROJECTION_REQUIRED')
    owned.need(details.get('capsule')==parent['received_capsule'] and
        details.get('result_evidence')=={'sha256':result_index['content_sha256'],'bytes':result_index['size_bytes']},
        'FINAL_CONTROL_EVIDENCE_POINTERS')
    final=final_manifest(details.get('final_owned_manifest'),parent,claim,params,result_index,leaf,spec)
    owned.need(owned.instant(final['observed_at'])<=owned.instant(row['timestamp'])<=owned.instant(row['kernel_committed_at']),
        'FINAL_MANIFEST_OBSERVATION_BEFORE_COMMIT')
    return {'result_id':result_id,'details_hash':details_hash,'kernel_commit_seq':row['kernel_commit_seq'],
        'final_owned_manifest_sha256':owned.digest(final),'generic_result_accepted':True,
        'semantic_cost_consumed':False,'effective_research_bytes':None}


def accepted_result(parent,claim,params,result_index,root):
    import research_deterministic_grant as issuer
    policy=issuer.obj(root,params['deterministic_grant']);binding=owned.resolve(root,policy,issuer)
    owned.need(type(binding)is dict and binding['task_id']==claim['task_id'],'ORIGINAL_FINAL_RESULT_BINDING')
    leaf=binding['leaf'];spec=owned.read_ref(root,leaf['output_namespace_authorization_ref'],issuer)
    return final_commit(parent,claim,params,result_index,leaf,spec)


def input_custody(value,manifest,leaf):
    owned.need(type(value)is dict and set(value)=={'files','coverage','input_manifest_ref','status','records'} and
        value['status']=='HELD_NOT_RUNTIME_ACCEPTED' and
        value['input_manifest_ref']==leaf['input_manifest_ref'] and
        value['coverage']==manifest['coverage'],'HELD_INPUT_CONTRACT')
    expected=manifest.get('files');rows=value['records']
    owned.need(type(expected)is list and 0<len(expected)<=64 and type(rows)is list and
        type(value['files'])is int and len(rows)==len(expected)==value['files'],'COMPLETE_INPUT_RECORDS')
    owned.need({'ohlcv','mark','funding'}<={r.get('role')for r in expected},'ALL_THREE_INPUT_COMPONENTS')
    mapping={row['path']:row for row in expected}
    owned.need(len(mapping)==len(expected),'INPUT_PATH_DEDUP')
    seen=set();ids=set()
    for row in rows:
        owned.need(type(row)is dict and set(row)=={'path','bytes','sha256','identity','allocated_bytes'},'INPUT_RECORD_FIELDS')
        path(row['path']);item=mapping.get(row['path'])
        owned.need(type(item)is dict and row['path']not in seen and
            type(row['bytes'])is int and row['bytes']>0 and row['bytes']==item['bytes'] and
            row['sha256']==item['sha256'] and type(row['sha256'])is str and owned.SHA.fullmatch(row['sha256']) and
            type(row['allocated_bytes'])is int and row['allocated_bytes']>=0,'WHOLE_HELD_INPUT')
        identity=row['identity'];owned.need(type(identity)is dict and set(identity)=={'volume_serial','file_id'} and
            type(identity['volume_serial'])is int and identity['volume_serial']>=0 and
            type(identity['file_id'])is str and re.fullmatch('[0-9a-f]{32}',identity['file_id']), 'NATIVE_INPUT_IDENTITY')
        key=(identity['volume_serial'],identity['file_id']);owned.need(key not in ids,'NO_INPUT_ALIAS')
        if item.get('identity')is not None:owned.need(item['identity']==identity,'PRIOR_INPUT_IDENTITY')
        ids.add(key);seen.add(row['path'])
    return value


def output_custody(value,spec,leaf,receipt):
    fields={'path','files','directories','logical_bytes','allocated_bytes','records','status',
        'custody_started_at','observed_at','Main_owned_object_scope_ref','temporary_peak_bytes','generated_research_bytes'}
    owned.need(type(value)is dict and set(value)==fields and
        value['status']=='HELD_OWN_OBJECTS_POINT_ACCOUNTED_NOT_GLOBAL_ABSENCE_OR_PEAK' and
        value['temporary_peak_bytes']is None and value['generated_research_bytes']is None,
        'FINITE_OBJECT_CUSTODY_NOT_GLOBAL_OR_PRODUCTION_CREDIT')
    expected='r19-'+owned.digest({'Main':spec['Main_scope_ref'],**{k:receipt[k] for k in
        ('task_id','claim_id','worker_generation','runtime_source_hash')}})
    owned.need(path(value['path'])==path(str(PureWindowsPath(spec['namespace_base'])/expected)) and
        value['Main_owned_object_scope_ref']['sha256']==owned.source.POLICY_SCOPE_SHA256 and
        owned.instant(value['custody_started_at'])<=owned.instant(value['observed_at']), 'EXACT_CLAIM_NAMESPACE')
    budget=leaf['resource_policy'];allowed=spec['allowed_relative_files'];rows=value['records']
    owned.need(type(allowed)is list and len(allowed)==len(set(allowed)) and
        type(rows)is list and 0<len(rows)<=budget['max_created_files']+budget['max_created_directories'],
        'CLOSED_OUTPUT_RECORDS')
    fields={'relative','volume_serial','file_id','directory','links','reparse','delete_pending',
        'allocated_bytes','logical_bytes','write_time','change_time','volume_id','sha256'}
    names=set();ids=set();logical=allocated=files=dirs=0
    for row in rows:
        owned.need(type(row)is dict and set(row)==fields,'OUTPUT_RECORD_FIELDS')
        name=row['relative'];owned.need(type(name)is str and name not in names,'OUTPUT_NAME_DEDUP')
        if name:path(name,relative=True)
        owned.need(type(row['directory'])is bool and row['reparse']is False and row['delete_pending']is False and
            type(row['links'])is int and (row['directory']or row['links']==1) and
            all(type(row[k])is int and row[k]>=0 for k in
                ('volume_serial','allocated_bytes','logical_bytes','write_time','change_time')) and
            type(row['file_id'])is str and re.fullmatch('[0-9a-f]{32}',row['file_id']) and
            type(row['volume_id'])is str and row['volume_id'].startswith('\\\\?\\Volume{'), 'NATIVE_OUTPUT_IDENTITY')
        key=(row['volume_serial'],row['file_id']);owned.need(key not in ids,'NO_OUTPUT_ALIAS')
        if row['directory']:
            owned.need(row['sha256']is None and (name==''or any(v.startswith(name+'\\')for v in allowed)),
                'CLOSED_OUTPUT_DIRECTORY');dirs+=1
        else:
            owned.need(name in allowed and type(row['sha256'])is str and owned.SHA.fullmatch(row['sha256']),
                'CLOSED_OUTPUT_FILE');files+=1
        logical+=row['logical_bytes'];allocated+=row['allocated_bytes'];names.add(name);ids.add(key)
    owned.need(''in names and all(type(value[k])is int for k in ('files','directories','logical_bytes','allocated_bytes')) and
        value['files']==files<=budget['max_created_files'] and value['directories']==dirs<=budget['max_created_directories'] and
        value['logical_bytes']==logical<=budget['output_limit_bytes'] and
        value['allocated_bytes']==allocated<=budget['persistent_limit_bytes'],'OUTPUT_AGGREGATE_JOIN')
    return value


def range_qualification(value,inputs,leaf):
    fields={'schema','pair','timeframe','timerange','warmup_candles','records',
        'missing_values_filled','historical_report_is_current_native_proof'}
    owned.need(type(value)is dict and set(value)==fields and
        value['schema']=='owned_leaf_held_input_range_qualification_v2' and
        value['pair']==leaf.get('pair') and value['timeframe']=='1h' and
        value['timerange']=='20250601-20260712' and type(value['warmup_candles'])is int and
        value['warmup_candles']==240 and value['missing_values_filled']is False and
        value['historical_report_is_current_native_proof']is False,'ACTUAL_HELD_RANGE_CONTRACT')
    rows=value['records'];owned.need(type(rows)is list and len(rows)==3,'THREE_RANGE_RECORDS')
    expected={r['path']:r for r in inputs['records']};roles=set()
    begin,end=[int(owned.instant(v+'T00:00:00+00:00').timestamp()*1000)for v in ('2025-06-01','2026-07-12')]
    warm=begin-240*3600000
    fields={'role','path','bytes','sha256','actual_rows','required_start_ms','exclusive_end_ms','first_ms','last_ms','native_identity'}
    for row in rows:
        owned.need(type(row)is dict and set(row)==fields and row['role']in('ohlcv','mark','funding') and
            row['role']not in roles and row['path']in expected,'RANGE_RECORD_FIELDS')
        e=expected[row['path']]
        owned.need(row['bytes']==e['bytes'] and row['sha256']==e['sha256'] and row['native_identity']==e['identity'] and
            all(type(row[k])is int for k in ('bytes','actual_rows','required_start_ms','exclusive_end_ms','first_ms','last_ms')) and
            row['actual_rows']>0 and row['required_start_ms']==warm and row['exclusive_end_ms']==end and
            row['first_ms']<=warm and row['last_ms']>=end-(8 if row['role']=='funding'else 1)*3600000,
            'HELD_HASH_IDENTITY_AND_REQUIRED_RANGE')
        roles.add(row['role'])
    return value


def process(parent,claim,params,result_index,root):
    """The original authenticated result/claim supplies the objects, never caller authority."""
    import research_deterministic_grant as issuer
    owned.need(owned.selected({'params':params}) and parent.get('parent_execution_contract')=='owned-worker-job-fixed-leaf-v2'
        and 'process'not in parent and 'verifier_process'not in parent, 'EXPLICIT_SINGLE_JOB_PARENT')
    policy=issuer.obj(root,params['deterministic_grant']);binding=owned.resolve(root,policy,issuer)
    owned.need(type(binding)is dict and binding['task_id']==claim['task_id'],'ORIGINAL_RECEIVED_BINDING')
    leaf=binding['leaf'];budget=leaf['resource_policy'];value=parent.get('owned_leaf_process')
    owned.need(type(value)is dict and set(value)==FIELDS and value['schema']=='owned_leaf_job_process_v2', 'OWNED_PROCESS_FIELDS')
    canonical=(result_index.get('producer_attestation')or{}).get('runtime_identity')or{}
    owned.need(all(value[k]==claim[k] for k in ('task_id','claim_id','worker_generation')) and
        value['params_sha256']==owned.digest(params) and
        value['runtime_source_hash']==canonical.get('runtime_source_hash') and
        type(value['runtime_source_hash'])is str and owned.SHA.fullmatch(value['runtime_source_hash']) and
        (value['resource_policy']==budget if budget['schema']==owned.RESOURCE else owned.encoded(value['resource_policy'])==owned.encoded(budget)) and value['parent_projection_is_separate_verifier_job']is False,
        'CANONICAL_PROCESS_LINEAGE')
    owned.need(type(value['returncode'])is int and value['returncode']==0 and
        all(value[k]is True for k in ('input_fully_sent','pipe_threads_closed','terminal_marker_committed')) and
        all(value[k]is False for k in ('raw_stderr_exported','automatic_retry','refund')) and
        all(type(value[k])is str and owned.SHA.fullmatch(value[k])for k in
            ('request_sha256','stdout_sha256','stderr_sha256')) and
        all(type(value[k])is int and 0<=value[k]<=budget[limit]for k,limit in
            (('stdout_bytes','stdout_limit_bytes'),('stderr_bytes','stderr_limit_bytes'))), 'OWNED_TERMINAL_AND_PIPE_BOUND')
    job=value['job_exit'];usage=job.get('resource_usage')if type(job)is dict else None
    owned.need(type(job)is dict and job.get('schema')=='qf_process_scope_exit_v1' and
        job.get('platform')=='windows_job' and job.get('status')=='CONFIRMED' and
        all(job.get(k)is True for k in ('tree_exit_confirmed','containment_established','root_exit_confirmed','close_succeeded')) and
        type(job.get('active_processes'))is int and job['active_processes']==0 and
        type(job.get('root_returncode'))is int and job['root_returncode']==value['returncode'] and
        job.get('close_error')is None and job.get('query_error')is None and
        type(usage)is dict and usage.get('schema')=='owned_windows_job_usage_v2' and usage.get('status')=='MEASURED' and
        usage.get('scope')=='OWNED_JOB_ONLY' and usage.get('memory_accounting')=='windows_job_committed_bytes' and
        usage.get('query_error')is None and usage.get('wall_time_substituted')is False, 'REAL_JOB_EXIT_AND_USAGE')
    for k in ('peak_process_commit_bytes','peak_job_commit_bytes','total_user_cpu_100ns',
              'total_kernel_cpu_100ns','total_cpu_100ns','total_processes','active_processes'):
        owned.need(type(usage.get(k))is int and usage[k]>=0,'MEASURED_JOB_TYPES')
    owned.need(usage['total_cpu_100ns']==usage['total_user_cpu_100ns']+usage['total_kernel_cpu_100ns']==value['actual_cpu_100ns'] and
        type(value['actual_cpu_100ns'])is int and value['actual_cpu_100ns']<=budget['cpu']['max_cpu_100ns'] and
        usage['peak_process_commit_bytes']<=usage['peak_job_commit_bytes']<=budget['ram_peak_bytes'] and
        (usage['total_processes']==1 if budget['schema']==owned.RESOURCE else 1<=usage['total_processes']<=budget['job_active_process_limit']) and usage['active_processes']==0 and finite(value['wall_ms'])and
        0<=value['wall_ms']<=budget['cpu']['max_wall_ms'], 'MEASURED_BUDGETS_NOT_WALL_AS_CPU')
    rate=value['cpu_rate']
    owned.need(type(rate)is dict and set(rate)=={'flags','rate_permyriad','logical_cores','query_method'} and
        type(rate['flags'])is int and rate['flags']==5 and type(rate['logical_cores'])is int and
        1<=rate['logical_cores']<=4096 and type(rate['rate_permyriad'])is int and
        rate['rate_permyriad']==budget['cpu']['rate_permyriad']<=10000//rate['logical_cores'] and
        rate['query_method']=='QueryInformationJobObject:JobObjectCpuRateControlInformation','NATIVE_JOB_CPU_RATE')
    if budget['schema']==owned.RESOURCE_V3:
        initial_native_occupation(value['host_occupation'],value,claim,params,result_index,root,binding,policy,canonical,issuer)
    else:
        host=value['host_occupation']
        hf={'schema','node_id','task_id','claim_id','worker_generation','runtime_source_hash','user_sid',
            'host_pid','host_started_at','host_image','worker_pid','worker_started_at','worker_image','occupation_id','observed_at'}
        owned.need(type(host)is dict and set(host)==hf and host['schema']=='owned_leaf_host_claim_occupation_v1' and
            host['node_id']=='local-01' and host['user_sid']=='S-1-5-18' and
            all(host[k]==value[k]for k in ('task_id','claim_id','worker_generation','runtime_source_hash')) and
            all(type(host[k])is int and host[k]>0 for k in ('host_pid','host_started_at','worker_pid','worker_started_at')) and
            host['host_pid']!=host['worker_pid'] and type(host['occupation_id'])is str and owned.SHA.fullmatch(host['occupation_id']),
            'ORIGINAL_SYSTEM_HOST_OCCUPATION')
    manifest=owned.read_ref(root,leaf['input_manifest_ref'],issuer)
    output=owned.read_ref(root,leaf['output_namespace_authorization_ref'],issuer)
    input_custody(value['input_custody'],manifest,leaf)
    output_custody(value['output_custody'],output,leaf,value)
    range_qualification(value['range_qualification'],value['input_custody'],leaf)
    owned.need(len({r['identity']['volume_serial']for r in value['input_custody']['records']})==1 and
        {r['identity']['volume_serial']for r in value['input_custody']['records']}==
        {r['volume_serial']for r in value['output_custody']['records']}, 'SAME_ACTUAL_D_NATIVE_VOLUME')
    return {'schema':'owned_leaf_received_resource_join_v2','task_id':claim['task_id'],
        'claim_id':claim['claim_id'],'worker_generation':claim['worker_generation'],
        'actual_cpu_100ns':value['actual_cpu_100ns'],'wall_ms':value['wall_ms'],
        'peak_job_commit_bytes':usage['peak_job_commit_bytes'],
        'historical_finance_refunded':False,'effective_research_byte_credit':None,
        'scope':'FINITE_OWNED_OBJECTS_NOT_GLOBAL_ACTOR_ABSENCE','process_ref_sha256':owned.digest(value)}

def initial_process_image(value,expected_path):
    fields={'schema','reported_image_path','final_native_path','volume_serial','file_id','logical_bytes',
        'sha256','links','sharing','hash_stream','mapped_section_binary_attestation'}
    owned.need(type(value)is dict and set(value)==fields and
        value['schema']=='native_reported_process_image_held_file_v1'and
        value['reported_image_path']==expected_path and type(expected_path)is str and 0<len(expected_path)<=1024,
        'INITIAL_PROCESS_IMAGE_FIELDS')
    parsed=PureWindowsPath(expected_path)
    owned.need(parsed.is_absolute()and parsed.drive.upper()in('C:','D:')and str(parsed)==expected_path and
        '..'not in parsed.parts and ':'not in expected_path[2:]and
        type(value['final_native_path'])is str and len(value['final_native_path'])<=2048 and
        re.fullmatch(r'\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\}\\[^:]+',value['final_native_path'])and
        all(type(value[k])is int for k in ('volume_serial','logical_bytes','links'))and
        value['volume_serial']>=0 and 0<value['logical_bytes']<=128*1024**2 and 0<value['links']<=4294967295 and
        type(value['file_id'])is str and re.fullmatch('[0-9a-f]{32}',value['file_id'])and
        type(value['sha256'])is str and owned.SHA.fullmatch(value['sha256'])and
        value['sharing']=='FILE_SHARE_READ_NO_WRITE_DELETE'and value['hash_stream']=='UNNAMED_PRIMARY_DATA'and
        value['mapped_section_binary_attestation']is False,'HELD_OS_IMAGE_NOT_MAPPED_SECTION_PROOF')
    return value


def initial_native_occupation(host,value,claim,params,result_index,root,binding,policy,canonical,issuer):
    fields={'schema','node_id','task_id','claim_id','worker_generation','runtime_source_hash','user_sid',
        'canonical_runtime_pid','worker_pid','worker_parent_pid','worker_started_at','worker_image','actual_parent',
        'process_image_files','initial_capture_scope_ref','occupation_id','captured_at','observed_at'}
    actor=owned.signed_runtime_actor(root,binding,policy,canonical,claim['worker_generation'],issuer)
    owned.need(type(host)is dict and set(host)==fields and host['schema']=='owned_leaf_current_worker_claim_occupation_v2'and
        host['node_id']=='local-01'and host['user_sid']=='S-1-5-18'and
        all(host[k]==value[k]for k in ('task_id','claim_id','worker_generation','runtime_source_hash'))and
        all(type(host[k])is int and host[k]>0 for k in
            ('canonical_runtime_pid','worker_pid','worker_parent_pid','worker_started_at'))and
        host['canonical_runtime_pid']==host['worker_pid']==actor['canonical_runtime_pid']and
        type(host['occupation_id'])is str and owned.SHA.fullmatch(host['occupation_id'])and
        owned.encoded(host['initial_capture_scope_ref'])==owned.encoded(owned.INITIAL_CAPTURE_REF)and
        owned.instant(host['captured_at'])<=owned.instant(host['observed_at'])<=owned.datetime.now(owned.timezone.utc),
        'SIGNED_CURRENT_WORKER_INITIAL_NATIVE_OCCUPATION')
    cut=owned.instant(host['captured_at'])
    epoch=cut.replace(year=1601,month=1,day=1,hour=0,minute=0,second=0,microsecond=0)
    delta=cut-epoch
    cut_100ns=((delta.days*86400+delta.seconds)*1000000+delta.microseconds)*10
    owned.need(host['worker_started_at']<=cut_100ns,'WORKER_BIRTH_NOT_AFTER_IMMUTABLE_CUT')
    parent=host['actual_parent']
    owned.need(type(parent)is dict and set(parent)=={'pid','birth_100ns','image_path','identity_method','parent_pid'}and
        all(type(parent[k])is int for k in ('pid','birth_100ns','parent_pid'))and
        parent['pid']==host['worker_parent_pid']!=host['worker_pid']and 0<parent['birth_100ns']<=host['worker_started_at']and
        parent['parent_pid']>=0 and parent['identity_method']=='GetProcessId+GetProcessTimes+QueryFullProcessImageNameW',
        'ACTUAL_NATIVE_PARENT_NOT_ASSERTED_HOST')
    images=host['process_image_files']
    owned.need(type(images)is dict and set(images)=={'worker','actual_parent'},'TWO_HELD_PROCESS_IMAGE_FILES')
    initial_process_image(images['worker'],host['worker_image'])
    initial_process_image(images['actual_parent'],parent['image_path'])
    return host
