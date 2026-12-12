"""Finite original-program v2 validation, not an issuer or a native proof.

The original issuer, locks, canonical snapshots, authentication and semantic
consumer remain authoritative. New immutable bindings are deliberately absent.
No production Root/Worker import or operation occurs when this Source is built.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import sys
import time
from types import SimpleNamespace
from pathlib import Path

import qf_owned_leaf_source_v2 as source

SCHEMA = 'r19_owned_worker_leaf_execution_contract_v2'
READBACK = 'deterministic_preengine_owned_leaf_readback_v2'
BINDING = 'original_signed_catalog_owned_leaf_binding_v2'
RESOURCE = 'owned_worker_job_fixed_leaf_namespace_resources_v2'
RESOURCE_V3 = 'owned_worker_job_fixed_leaf_namespace_resources_v3'
ENVELOPE = 'original_program_owned_leaf_daily_envelope_v2'
LEGACY = 'original_canonical_legacy_obligations_retained_v2'
NATIVE = 'owned_leaf_native_resources_v1'
ACTOR = 'EXPLICIT_SOURCE_BOUND_NATIVE_WRITER_POLICY_V2'
_IMPORTED_SOURCE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
SHA = re.compile('[0-9a-f]{64}')
FLOOR = 2415919104
LEAF_FIELDS = {'schema','pair','original_task_ref','original_params_sha256',
    'trial_task_id','experiment_id','attempt_id','Main_scope_ref','issuer_scope_ref',
    'profile_ref','input_manifest_ref','output_namespace_authorization_ref',
    'resource_policy','actor_policy_ref','source_revision','sealed_source_sha256'}
RESOURCE_FIELDS = {'schema','scope','ram_peak_bytes','job_active_process_limit',
    'output_limit_bytes','temporary_peak_bytes','persistent_limit_bytes',
    'max_created_files','max_created_directories','stdout_limit_bytes',
    'stderr_limit_bytes','cpu','actor_policy'}
CPU_FIELDS = {'policy','rate_permyriad','max_cpu_100ns','max_wall_ms','sampling_interval_ms'}


def need(ok, code):
    if not ok:
        raise ValueError('owned_leaf_root_v2:' + code)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode('ascii')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def instant(value):
    need(type(value) is str and len(value) <= 64, 'AWARE_UTC_TIME')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    need(result.tzinfo is not None, 'AWARE_UTC_TIME')
    return result.astimezone(timezone.utc)


def reference(value):
    need(type(value) is dict and set(value) == {'path','bytes','sha256'}, 'SOURCE_REF_FIELDS')
    name = value['path']
    need(type(name) is str and 0 < len(name) <= 1024 and
         not name.startswith(('/', '\\')) and ':' not in name and
         all(p not in ('','.','..') for p in name.replace('\\','/').split('/')),
         'FIXED_SOURCE_REF')
    need(type(value['bytes']) is int and 0 < value['bytes'] <= 1048576 and
         type(value['sha256']) is str and SHA.fullmatch(value['sha256']), 'SOURCE_REF_IDENTITY')
    return value


def read_ref(root, value, issuer):
    reference(value)
    original = {'path':value['path'], 'sha256':value['sha256']}
    need(len(issuer.ref(root, original, 1048576)) == value['bytes'], 'SOURCE_REF_BYTES')
    return issuer.obj(root, original, 1048576)


def selected(task):
    params = task.get('params') if type(task) is dict else None
    revision = params.get('source_revision') if type(params) is dict else None
    return type(revision) is dict and revision.get('schema') == SCHEMA


def resource_policy(value):
    need(type(value) is dict and set(value) == RESOURCE_FIELDS and
         value['schema'] in (RESOURCE,RESOURCE_V3) and value['scope'] == 'OWNED_WORKER_JOB+FIXED_LEAF_NAMESPACE',
         'FINITE_RESOURCE_SCHEMA')
    for key in RESOURCE_FIELDS - {'schema','scope','cpu','actor_policy'}:
        need(type(value[key]) is int and 0 < value[key] <= 2**63-1, 'FINITE_RESOURCE_TYPES')
    cpu = value['cpu']
    need(type(cpu) is dict and set(cpu) == CPU_FIELDS and
         cpu['policy'] == 'WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME' and
         all(type(cpu[k]) is int and cpu[k] > 0 for k in CPU_FIELDS - {'policy'}) and
         1 <= cpu['rate_permyriad'] <= 10000 and cpu['max_wall_ms'] <= 300000 and
         cpu['sampling_interval_ms'] <= 1000 and
         (value['job_active_process_limit']==1 if value['schema']==RESOURCE else value['job_active_process_limit']in (1,2)) and
         value['actor_policy'] == ACTOR, 'EXPLICIT_JOB_AND_ACTOR_POLICY')
    need(value['ram_peak_bytes']<=2147483648 and cpu['max_cpu_100ns']<=1800000000 and
         value['persistent_limit_bytes']<=268435456 and value['output_limit_bytes']<=134217728 and
         value['temporary_peak_bytes']<=536870912, 'MAIN_SELECTED_SOURCE_PROPOSAL_CEILINGS')
    return value


def bound_leaf(pair, leaves, authority):
    need(type(pair) is str and pair in source.PAIRS and
         type(leaves) is dict and set(leaves) == set(source.PAIRS), 'CLOSED_THREE_PAIRS')
    leaf = leaves[pair]
    need(type(leaf) is dict, 'REAL_LEAF_UNBOUND')
    need(set(leaf) == LEAF_FIELDS and leaf['schema'] == SCHEMA and leaf['pair'] == pair and
         digest({k:v for k,v in leaf.items() if k != 'sealed_source_sha256'}) == leaf['sealed_source_sha256'],
         'WHOLE_LEAF_SOURCE')
    for key in ('original_task_ref','Main_scope_ref','issuer_scope_ref','profile_ref',
                'input_manifest_ref','output_namespace_authorization_ref','actor_policy_ref'):
        reference(leaf[key])
    need(encoded(leaf['Main_scope_ref']) == encoded(reference(authority['Main_scope_ref'])) and
         encoded(leaf['actor_policy_ref']) == encoded(reference(authority['qualified_native_policy_ref'])),
         'ACTUAL_MAIN_NATIVE_POLICY_UNBOUND')
    need(type(leaf['original_params_sha256']) is str and SHA.fullmatch(leaf['original_params_sha256']),
         'ORIGINAL_ECONOMIC_BODY')
    ids = [leaf[k] for k in ('trial_task_id','experiment_id','attempt_id')]
    need(all(type(v) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,200}',v) for v in ids)
         and len(set(ids)) == 3, 'INDEPENDENT_IDENTITIES')
    resource_policy(leaf['resource_policy'])
    return deepcopy(leaf)


def source_closure(root, issuer, dependencies, authority):
    fields={'schema','Main_scope_ref','Main_record_refs','leaf_source_refs',
        'daily_envelope_ref','legacy_obligations_ref','qualified_native_policy_ref',
        'policy_scope_decision_ref'}
    need(type(authority) is dict and set(authority)==fields and
         authority['schema']=='original_signed_catalog_owned_leaf_authority_inputs_v2',
         'ACTUAL_MAIN_THREE_LEAF_AUTHORITY_MISSING')
    records=authority['Main_record_refs'];leafrefs=authority['leaf_source_refs']
    need(type(records) is dict and set(records)=={'qualification','control','declaration'} and
         type(leafrefs) is dict and set(leafrefs)==set(source.PAIRS), 'MAIN_THREE_LEAF_FIELDS')
    refs = [*records.values(),*leafrefs.values(),authority['Main_scope_ref'],
        authority['daily_envelope_ref'],authority['legacy_obligations_ref'],
        authority['qualified_native_policy_ref'],authority['policy_scope_decision_ref']]
    need(type(source.ROOT_API_SOURCE_SHA256) is str and SHA.fullmatch(source.ROOT_API_SOURCE_SHA256),
         'ACTUAL_ROOT_SOURCE_UNBOUND')
    need(type(dependencies) is list and 1 <= len(dependencies) <= 64, 'DEPENDENCY_CLOSURE')
    for ref in refs:
        reference(ref)
        need(sum(item == {'path':ref['path'],'sha256':ref['sha256']} for item in dependencies) == 1,
             'SIGNED_CATALOG_SOURCE_REF_MISSING')
        read_ref(root, ref, issuer)
    need(len({(v['path'],v['sha256']) for v in records.values()}) == 3,
         'THREE_DISTINCT_MAIN_RECORDS')
    policy=authority['policy_scope_decision_ref']
    need(policy['bytes']==source.POLICY_SCOPE_BYTES and policy['sha256']==source.POLICY_SCOPE_SHA256,
         'ACTUAL_MAIN_FINITE_POLICY_SCOPE')
    for role,ref in records.items():
        record=read_ref(root,ref,issuer)
        need(record.get('schema')=='Main_owned_leaf_'+role+'_v2' and
             record.get('role')==role and record.get('Main_scope_ref')==authority['Main_scope_ref'] and
             record.get('policy_scope_decision_ref')==policy, 'ACTUAL_MAIN_ROLE_RECORD')
        if role=='qualification':
            need(record.get('Root_api_source_sha256')==source.ROOT_API_SOURCE_SHA256 and
                 record.get('Root_resource_reader_source_sha256')==_IMPORTED_SOURCE_SHA256 and
                 record.get('qualified_native_policy_ref')==authority['qualified_native_policy_ref'],
                 'QUALIFICATION_ACTUAL_SOURCE_PINS')
        if role=='control':
            need(record.get('daily_envelope_ref')==authority['daily_envelope_ref'],
                 'ACTUAL_FINITE_CONTROL_INPUT')
        if role=='declaration':
            need(record.get('old_failed_tasks_not_retried') is True and
                 record.get('old_unknown_not_refunded') is True,
                 'ACTUAL_NO_DUPLICATE_DECLARATION')
    return {pair:read_ref(root,ref,issuer) for pair,ref in leafrefs.items()}


def resolve(root, policy, issuer):
    """Only the original authenticated whole catalog selects this branch."""
    rows = []
    for item in policy['catalog']:
        program = issuer.obj(root, item['program'])
        need(type(program.get('trials')) is list and len(program['trials']) == 1, 'ONE_LEAF_PROGRAM')
        trial = program['trials'][0]
        task_ref = {'path':trial['task_payload_path'], 'sha256':trial['task_payload_sha256']}
        # Use the original physical/ref semantics; no arbitrary external path.
        from pathlib import Path
        if Path(task_ref['path']).is_absolute():
            task_ref['path'] = str(Path(task_ref['path']).relative_to(root))
        task = issuer.obj(root, task_ref)
        if selected(task):
            rows.append((item, task))
    if not rows:
        return None
    need(len(rows) == len(policy['catalog']) == 1, 'ONE_LEAF_PER_SERIAL_EPOCH')
    item, task = rows[0]
    params = task['params']
    need(type(params.get('pairs')) is list and len(params['pairs']) == 1, 'ONE_PAIR')
    authority=params.get('owned_leaf_authority_inputs')
    leaves=source_closure(root,issuer,item['dependencies'],authority)
    leaf = bound_leaf(params['pairs'][0],leaves,authority)
    need(task.get('task_type') == 'freqtrade_min_backtest' and task.get('target_node') == 'local-01'
         and task.get('task_id') == leaf['trial_task_id'] and params.get('freqtrade_version') == '2026.9'
         and encoded(params.get('source_revision')) == encoded(leaf['source_revision']) and
         all(params.get(k) is True for k in ('research_only','live_forbidden','dry_run_forbidden','require_trade_cashflows')),
         'EXPLICIT_ORIGINAL_LEAF')
    for key in ('original_task_ref','input_manifest_ref','output_namespace_authorization_ref',
                'profile_ref','issuer_scope_ref','actor_policy_ref'):
        read_ref(root, leaf[key], issuer)
    envelope = read_ref(root, authority['daily_envelope_ref'], issuer)
    legacy = read_ref(root, authority['legacy_obligations_ref'], issuer)
    return {'schema':BINDING, 'task_id':task['task_id'], 'leaf':leaf,
        'envelope':envelope, 'legacy':legacy, 'authority':deepcopy(authority),
        'leaves':leaves, '_verified_policy':deepcopy(policy), '_root':str(root),
        'legacy_obligations_ref':deepcopy(authority['legacy_obligations_ref'])}


def request_projection(task, binding):
    need(binding.get('schema') == BINDING and task.get('task_id') == binding['task_id']
         and selected(task), 'EXACT_CANONICAL_REQUEST')
    budget = binding['leaf']['resource_policy']
    growth, temporary = budget['persistent_limit_bytes'], budget['temporary_peak_bytes']
    return {'schema':'owned_leaf_canonical_request_projection_v2',
        'persistent_growth_bound_bytes':growth, 'temp_peak_bound_bytes':temporary,
        'peak_bound_bytes':growth + temporary,
        'bounds_source':'original_signed_catalog_owned_leaf:'+binding['leaf']['sealed_source_sha256'],
        'bounds_basis':'FINITE_SCOPE_BOUND_NOT_NATIVE_ENFORCEMENT'}


def legacy_accounting(value):
    fields = {'schema','known_unsettled_floor_bytes','financial_unknown_task_ids',
        'historical_physical_in_actual_D_free','old_expired_non_dispatchable_not_refunded',
        'canonical_inventory_source_ref'}
    need(type(value) is dict and set(value) == fields and value['schema'] == LEGACY,
         'LEGACY_ACCOUNTING_SOURCE_REQUIRED')
    need(type(value['known_unsettled_floor_bytes']) is int and value['known_unsettled_floor_bytes'] >= FLOOR
         and value['historical_physical_in_actual_D_free'] is True
         and value['old_expired_non_dispatchable_not_refunded'] is True,
         'OLD_FLOOR_AND_PHYSICAL_CLASSIFICATION')
    unknown = value['financial_unknown_task_ids']
    need(type(unknown) is list and len(unknown) <= 256 and len(set(unknown)) == len(unknown)
         and all(type(v) is str and 0 < len(v) <= 200 for v in unknown), 'FINANCIAL_UNKNOWN_RETAINED')
    reference(value['canonical_inventory_source_ref'])
    return value


def observed_sample(value):
    """Bounded heartbeat telemetry only; never returns native authorization."""
    try:
        fields={'schema','observed_at','monotonic_at','physical_total_bytes',
            'physical_available_bytes','active_logical_cores','D_volume','temperature',
            'temperature_probe_status','legacy_obligations','legacy_status'}
        need(type(value) is dict and set(value)==fields and value.get('schema')==NATIVE and
             len(encoded(value))<=8192 and value['legacy_obligations']is None and
             value['legacy_status']=='UNKNOWN_RETAINED', 'BOUNDED_NATIVE_TELEMETRY')
        instant(value['observed_at'])
        need(type(value['monotonic_at'])in(int,float)and math.isfinite(value['monotonic_at'])and
             value['monotonic_at']>=0 and all(type(value[k])is int and value[k]>0 for k in
                 ('physical_total_bytes','physical_available_bytes','active_logical_cores')),
             'NATIVE_SCALAR_FIELDS')
        v=value['D_volume']
        need(type(v)is dict and set(v)=={'volume_id','capacity_bytes','free_bytes','filesystem','drive_type','physical_volume_not_backup'} and
             type(v['volume_id'])is str and re.fullmatch(r'\\\\\?\\Volume\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}\\',v['volume_id']) and
             v['filesystem']in('NTFS','ReFS')and type(v['drive_type'])is int and v['drive_type']==3 and
             v['physical_volume_not_backup']is True and
             all(type(v[k])is int and v[k]>0 for k in ('capacity_bytes','free_bytes')),
             'BOUNDED_D_VOLUME_FIELDS')
        need(value['temperature_probe_status']in('MEASURED','UNSUPPORTED_UNKNOWN')and
             (value['temperature']is None if value['temperature_probe_status']=='UNSUPPORTED_UNKNOWN'else
              type(value['temperature'])in(int,float)and math.isfinite(value['temperature'])and 0<=value['temperature']<=100),
             'TEMPERATURE_TELEMETRY_FIELDS')
        return deepcopy(value)
    except (ValueError,TypeError,OverflowError,RecursionError):
        return None


def qualified_api(api):
    from qf_typed_migration_r2 import loaded
    import qf_current_eligible_p_r8 as original
    loaded.module(sys.modules[__name__]);loaded.module(source)
    proof=original.prove_api(api)
    need(proof['API_loaded_source_sha256']==source.ROOT_API_SOURCE_SHA256,
         'ACTUAL_OWNED_API_SOURCE')
    return proof


def preengine_check(api, body):
    """Existing node-bound endpoint calls here, inside its existing auth.

    This branch only reads the original locks, current snapshots and live signed
    policy. The native sample is resource telemetry. Actual held input/output,
    Host mutex and owned Job custody are still required by the qualified Worker.
    """
    import fcntl
    started=time.monotonic()
    try:
        proof=qualified_api(api)
        import research_deterministic_grant as issuer
        from deterministic_preengine_snapshot import task_snapshot,node_snapshot
        need(body.execution_contract_version==SCHEMA,'EXPLICIT_V2_REQUEST')
        with api.TASK_CLAIM_LOCK.open('rb') as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
            states=task_snapshot(api.PROJECT_ROOT,include_legacy=api.READ_LEGACY_TASKS)
            runtime=node_snapshot(api.PROJECT_ROOT,body.node_id)
            task=states.get(body.current_task)or{}
            generation=body.worker_generation or body.runtime_instance_id
            now=datetime.now(timezone.utc)
            need(selected(task) and task.get('status') in {'claimed','running'} and
                 task.get('claimed_by')==body.node_id=='local-01' and
                 task.get('claim_id')==body.current_claim_id and
                 task.get('worker_generation')==generation and
                 bool(body.lease_token) and
                 hashlib.sha256(str(body.lease_token).encode()).hexdigest()==task.get('lease_token_sha256') and
                 runtime.get('runtime_instance_id')==generation and
                 runtime.get('runtime_source_hash')==body.runtime_source_hash and
                 digest(task.get('params'))==body.params_sha256 and
                 now<instant(task['lease_expires_at']), 'CURRENT_CANONICAL_CLAIM')
            risk=str(task.get('task_risk_class')or api.classify_task_risk(task['task_type'],task['params'])).upper()
            need(api.worker_claim_gate(body.node_id,risk,task['task_type']).get('decision')=='ALLOW' and
                 not api.task_declared_runtime_pin_blockers(task,body.node_id,generation) and
                 api.task_worker_version_state(task,body.node_id,runtime=runtime)[0] and
                 api.task_capability_state(task,body.node_id,runtime=runtime)[0] and
                 api.task_dependencies_met(task,states), 'ORIGINAL_WORKER_GATES')
            with issuer.claim_guard(api.PROJECT_ROOT,task,states,body.node_id,generation,readonly=True) as recheck:
                cap=recheck()
                policy=issuer.obj(api.PROJECT_ROOT,task['params']['deterministic_grant'])
                issuer.validate_policy(policy,datetime.now(timezone.utc))
                binding=resolve(api.PROJECT_ROOT,policy,issuer)
                need(type(binding)is dict and binding['task_id']==task['task_id'] and
                     body.leaf_source_sha256==binding['leaf']['sealed_source_sha256'], 'ACTUAL_V2_LEAF_BINDING')
                budget=binding['leaf']['resource_policy']
                native_resources(body.owned_leaf_native_sample,datetime.now(timezone.utc),budget)
                need(task_snapshot(api.PROJECT_ROOT,include_legacy=api.READ_LEGACY_TASKS)==states and
                     node_snapshot(api.PROJECT_ROOT,body.node_id)==runtime and qualified_api(api)==proof,
                     'TERMINAL_CANONICAL_DOUBLE_READ')
                now=datetime.now(timezone.utc);expiry=instant(task['lease_expires_at'])
                need(now<expiry<=cap and expiry<=instant(policy['expires_at']) and
                     time.monotonic()-started<=10,'FRESH_SAME_CANONICAL_LEASE')
                base={'task_id':task['task_id'],'claim_id':task['claim_id'],
                    'worker_generation':generation,'runtime_source_hash':body.runtime_source_hash,
                    'params_sha256':body.params_sha256,'grant':task['params']['deterministic_grant'],
                    'checked_at':now.isoformat()}
                if budget['schema']==RESOURCE_V3:
                    need(type(runtime.get('runtime_pid'))is int and 0<runtime['runtime_pid']<=4294967295,'CURRENT_CANONICAL_RUNTIME_PID_REQUIRED')
                    actor=signed_runtime_actor(api.PROJECT_ROOT,binding,policy,runtime,generation,issuer,runtime_pid=runtime.get('runtime_pid'))
                    base['canonical_runtime_pid']=actor['canonical_runtime_pid']
                engine=dict(base,schema_version=('deterministic_engine_limits_v4_owned_leaf'if budget['schema']==RESOURCE_V3 else 'deterministic_engine_limits_v3_owned_leaf'),
                    expires_at=task['lease_expires_at'],ram_peak_bytes=budget['ram_peak_bytes'],
                    compute_slot_limit=2,job_compute_slots=budget['job_active_process_limit'],helper_process_limit=0,
                    job_active_process_limit=budget['job_active_process_limit'],memory_accounting='windows_job_committed_bytes',
                    leaf_source_sha256=binding['leaf']['sealed_source_sha256'],resource_policy=deepcopy(budget))
                return dict(base,schema=READBACK,allowed=True,new_lease=False,new_grant=False,
                    canonical_write=False,lease_expires_at=task['lease_expires_at'],
                    canonical_claim_lease_expires_at=task['lease_expires_at'],
                    API_loaded_source_sha256=source.ROOT_API_SOURCE_SHA256,
                    resource_reader_source_sha256=_IMPORTED_SOURCE_SHA256,
                    Main_scope_ref=deepcopy(binding['authority']['Main_scope_ref']),
                    leaf_source_sha256=binding['leaf']['sealed_source_sha256'],resource_policy=deepcopy(budget),
                    input_custody_required=True,namespace_custody_required=True,
                    legacy_obligations_ref=deepcopy(binding['legacy_obligations_ref']),engine_limits=engine)
    except (ValueError,OSError,KeyError,TypeError,AttributeError,ImportError,OverflowError,RecursionError):
        # Never export raw exception text, params, token or caller JSON.
        return {'schema':READBACK,'allowed':False,'reason':'owned_leaf_v2_refused',
            'new_lease':False,'new_grant':False,'canonical_write':False,
            'automatic_retry':False,'first_failure_preserved':True}


def envelope(value, policy, now, binding):
    fields = {'schema','envelope_id','not_before','expires_at','max_total_executions',
        'max_parallel_research_claims','cpu_100ns_limit','output_bytes_limit',
        'persistent_bytes_limit','temporary_peak_bytes','ram_peak_bytes','api_calls_limit',
        'epoch_leaf_map','issuer_scope_source_ref','Main_scope_ref'}
    need(type(value) is dict and set(value) == fields and value['schema'] == ENVELOPE,
         'FINITE_DAILY_ENVELOPE_REQUIRED')
    need(value['max_total_executions'] == 3 and type(value['max_total_executions']) is int and
         value['max_parallel_research_claims'] == 1 and type(value['max_parallel_research_claims']) is int and
         type(value['api_calls_limit']) is int and value['api_calls_limit'] == 0,
         'THREE_SERIAL_FINITE_ZERO_API')
    for key in ('cpu_100ns_limit','output_bytes_limit','persistent_bytes_limit','temporary_peak_bytes','ram_peak_bytes'):
        need(type(value[key]) is int and 0 < value[key] <= 2**63-1, 'ENVELOPE_FINITE_TYPES')
    start,end = instant(value['not_before']),instant(value['expires_at'])
    need(start <= now < end and (end-start).total_seconds() <= 86400, 'FINITE_ENVELOPE_TIME')
    rows = value['epoch_leaf_map']
    need(type(rows) is list and len(rows) == 3 and
         [r.get('pair') for r in rows] == list(source.PAIRS), 'THREE_FIXED_EPOCH_LEAVES')
    seen = set()
    for index,row in enumerate(rows,1):
        need(type(row) is dict and set(row) == {'epoch','pair','task_id','leaf_source_sha256'}
             and type(row['epoch']) is int and row['epoch'] == index, 'SERIAL_EPOCH_FIELDS')
        leaf = bound_leaf(row['pair'],binding['leaves'],binding['authority'])
        need(row['task_id'] == leaf['trial_task_id'] and row['task_id'] not in seen and
             row['leaf_source_sha256'] == leaf['sealed_source_sha256'], 'SIGNED_LEAF_MAP')
        seen.add(row['task_id'])
    need(encoded(value['Main_scope_ref']) == encoded(binding['authority']['Main_scope_ref']) and
         encoded(value['issuer_scope_source_ref']) == encoded(binding['leaf']['issuer_scope_ref']) and
         type(policy['epoch']) is int and 1 <= policy['epoch'] <= 3 and
         instant(policy['expires_at']) <= end, 'CURRENT_DELEGATED_ENVELOPE')
    current=rows[policy['epoch']-1]
    need(binding['leaf']['pair']==current['pair'] and
         binding['task_id']==binding['leaf']['trial_task_id']==current['task_id'] and
         binding['leaf']['sealed_source_sha256']==current['leaf_source_sha256'],
         'CURRENT_EPOCH_LEAF_TASK_SOURCE_JOIN')
    return value


def native_resources(value, now, budget):
    fields = {'schema','observed_at','monotonic_at','physical_total_bytes',
        'physical_available_bytes','active_logical_cores','D_volume','temperature',
        'temperature_probe_status','legacy_obligations','legacy_status'}
    need(type(value) is dict and set(value) == fields and value['schema'] == NATIVE,
         'NATIVE_RESOURCE_SAMPLE_REQUIRED')
    need(observed_sample(value)is not None,'BOUNDED_NATIVE_SAMPLE_FIELDS')
    need(0 <= (now-instant(value['observed_at'])).total_seconds() <= 60, 'FRESH_NATIVE_SAMPLE')
    total,available,cores = (value[k] for k in ('physical_total_bytes','physical_available_bytes','active_logical_cores'))
    need(all(type(v) is int and v > 0 for v in (total,available,cores)) and available <= total and
         cores <= 4096 and budget['cpu']['rate_permyriad'] == 10000//cores,
         'NATIVE_MEMORY_AND_CPU_TYPES')
    need(available-budget['ram_peak_bytes'] >= (total+3)//4, 'RAM25_AFTER_NEW_JOB')
    volume = value['D_volume']
    need(type(volume) is dict and set(volume) == {'volume_id','capacity_bytes','free_bytes',
        'filesystem','drive_type','physical_volume_not_backup'} and
         type(volume['volume_id']) is str and volume['volume_id'].startswith('\\\\?\\Volume{') and
         volume['filesystem'] in ('NTFS','ReFS') and volume['drive_type'] == 3 and
         volume['physical_volume_not_backup'] is True and
         all(type(volume[k]) is int and volume[k] > 0 for k in ('capacity_bytes','free_bytes')) and
         volume['free_bytes'] <= volume['capacity_bytes'], 'ACTUAL_D_VOLUME')
    need(value['temperature_probe_status'] in ('MEASURED','UNSUPPORTED_UNKNOWN') and
         (value['temperature'] is None if value['temperature_probe_status'] == 'UNSUPPORTED_UNKNOWN'
          else type(value['temperature']) in (int,float) and 0 <= value['temperature'] <= 100),
         'EXPLICIT_TEMPERATURE_STATUS')
    return value


def future_commitments(tasks, dispatch_view, binding, now, current_task=None):
    """Physical occupancy is already in Dfree; historical finance is separate.

    Only original current-dispatch eligibility contributes possible future writes.
    Unknown *current* bounds refuse. Historical UNKNOWN is retained, not infinity
    and not a refund. Native actor/Job custody separately rejects unexited actors.
    """
    from qf_current_dispatch_selector_r8_r2 import classification
    need(type(tasks) is dict and type(dispatch_view) is dict and
         dispatch_view.get('schema') == 'original_last_record_dispatch_view_r8_r2' and
         dispatch_view.get('historical_charge_released') is False, 'ORIGINAL_COMPLETE_SELECTOR')
    peak,total_cpu,total_output,total_persistent = 0,0,0,0
    live=[];expired_unknown=[]
    envelope_ids={row['task_id']for row in binding.get('envelope',{}).get('epoch_leaf_map',[])}
    at=now.isoformat()
    for task_id,task in tasks.items():
        observed=dispatch_view.get('states',{}).get(task_id)
        need(type(observed) is dict, 'CANONICAL_SELECTOR_ROW_MISSING')
        target=observed.get('target_node') or observed.get('params_target_node')
        if not (target=='local-01' or not target or observed.get('claimed_by')=='local-01'):
            continue
        if selected(task) and task_id in envelope_ids:
            pairs=(task.get('params')or{}).get('pairs')
            need(type(pairs)is list and len(pairs)==1,'CANONICAL_ONE_PAIR')
            leaf=bound_leaf(pairs[0],binding['leaves'],binding['authority'])
            need(task_id==leaf['trial_task_id'],'CANONICAL_LEAF_ID')
            b=leaf['resource_policy']
            # Every started/terminal reservation remains charged in this finite
            # envelope. Physical future peaks below are a different calculation.
            total_cpu+=b['cpu']['max_cpu_100ns'];total_output+=b['output_limit_bytes']
            total_persistent+=b['persistent_limit_bytes']
        result=classification(observed,at=at,parse_instant=instant)
        if result == 'ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':
            continue
        if result == 'ORIGINAL_LEASE_EXPIRED_CURRENT_EXECUTION_UNPROVEN':
            # Not legal future dispatch. This is not evidence that a process
            # exited or a financial charge was released. Held finite objects,
            # original Host custody and actual free capacity are separate gates.
            expired_unknown.append(task_id)
            continue
        need(result in ('MAY_CLAIM','MAY_RENEW_OR_ALREADY_RUNNING'), 'CURRENT_FUTURE_SCOPE_UNKNOWN')
        params=task.get('params') or {}
        if selected(task):
            pairs=params.get('pairs');need(type(pairs) is list and len(pairs)==1,'CANONICAL_ONE_PAIR')
            leaf=bound_leaf(pairs[0],binding['leaves'],binding['authority']);need(task_id==leaf['trial_task_id'],'CANONICAL_LEAF_ID')
            b=leaf['resource_policy'];peak += b['persistent_limit_bytes']+b['temporary_peak_bytes']
        else:
            request=params.get('D_storage_request')
            need(type(request) is dict and all(type(request.get(k)) is int and request[k]>=0
                 for k in ('persistent_growth_bound_bytes','peak_bound_bytes')) and
                 request['peak_bound_bytes']>=request['persistent_growth_bound_bytes'],
                 'CURRENT_FOREIGN_FUTURE_BOUND_REQUIRED')
            peak += request['peak_bound_bytes']
        if task_id != current_task:
            live.append(task_id)
    return {'future_peak_bytes':peak,'reserved_cpu_100ns':total_cpu,
        'reserved_output_bytes':total_output,'reserved_persistent_bytes':total_persistent,
        'other_current_dispatch_task_ids':live,
        'expired_execution_UNKNOWN_retained_not_refunded':expired_unknown}


def validate(value, limits, node, generation, now, tasks, proof, reader_sha,
             binding, *, current_task=None, retained_reply_token=None, dispatch_view=None,
             dispatch=None, selector=None):
    need(type(binding) is dict and binding.get('schema') == BINDING and node == 'local-01', 'BOUND_V2_POLICY')
    need(type(proof)is dict and proof.get('API_loaded_source_sha256')==source.ROOT_API_SOURCE_SHA256 and
         dispatch is not None and reader_sha==dispatch.READER_SHA and
         type(reader_sha)is str and SHA.fullmatch(reader_sha), 'ORIGINAL_RESOURCE_SOURCE_PROOF')
    legacy_accounting(binding['legacy'])
    b=resource_policy(binding['leaf']['resource_policy'])
    # The policy itself was already verified by the original live issuer.
    policy= binding.get('_verified_policy')
    need(type(policy) is dict, 'ORIGINAL_VERIFIED_POLICY_REQUIRED')
    env=envelope(binding['envelope'],policy,now,binding)
    need(type(value) is dict and value.get('canonical_authoritative') is True and
         value.get('credential_scope') == 'node_bound' and
         value.get('runtime_instance_id') == generation and
         0 <= (now-instant(value['timestamp'])).total_seconds() <= 90,
         'CANONICAL_CURRENT_NODE')
    need(all(type(value.get(k)) is str and SHA.fullmatch(value[k]) for k in
        ('package_hash','source_hash','runtime_source_hash','manifest_identity_hash')),
         'CANONICAL_RUNTIME_IDENTITY_REQUIRED')
    sample=native_resources(value.get('owned_leaf_native_sample'),now,b)
    need(current_task in (None,binding['task_id']), 'SAME_CURRENT_POLICY_TASK')
    effective_current=current_task or binding['task_id']
    future=future_commitments(tasks,dispatch_view,binding,now,effective_current)
    need(not future['other_current_dispatch_task_ids'], 'ONE_CURRENT_RESEARCH_CLAIM')
    extra = 0 if binding['task_id'] in tasks else b['persistent_limit_bytes']+b['temporary_peak_bytes']
    peak=future['future_peak_bytes']+extra
    free=sample['D_volume']['free_bytes']
    need(free-peak >= max(20*1024**3,2*b['temporary_peak_bytes']), 'D_FORWARD_COMMITMENT_HEADROOM')
    if binding['task_id'] not in tasks:
        future['reserved_cpu_100ns']+=b['cpu']['max_cpu_100ns']
        future['reserved_output_bytes']+=b['output_limit_bytes']
        future['reserved_persistent_bytes']+=b['persistent_limit_bytes']
    for k,v in [('ram_peak_bytes',b['ram_peak_bytes']),('temporary_peak_bytes',b['temporary_peak_bytes']),
                ('max_output_bytes_per_execution',b['output_limit_bytes'])]:
        need(type(limits.get(k)) is int and limits[k] >= v, 'SIGNED_LIMIT_COVERS_LEAF')
    need(b['ram_peak_bytes']<=env['ram_peak_bytes'] and b['temporary_peak_bytes']<=env['temporary_peak_bytes'] and
         future['reserved_cpu_100ns']<=env['cpu_100ns_limit'] and
         future['reserved_output_bytes']<=env['output_bytes_limit'] and
         future['reserved_persistent_bytes']<=env['persistent_bytes_limit'], 'FINITE_DAILY_HEADROOM')
    # No financial history, actual D occupancy or expired ticket is cleared.
    return value


# Fixed original engineering task only. This is not a research issuer.
PROBE_CASE = 'owned-D-interpreter-job-v1'
PROBE_READBACK = 'deterministic_preengine_owned_interpreter_probe_readback_v1'
PROBE_ACTIVATION = '09_configs/owned_D_interpreter_probe_grant_activation_v1.json'
PROBE_MAIN = {'path':'MAIN_FIXED_D_INTERPRETER_JOB_CANARY_SOURCE_DECISION_R2.json',
    'bytes':3317,'sha256':'33b3e4bd3f18892c19e965f67c819d581d4f6ed7482d83d62c415e5b926746a4'}
PROBE_OWNER_SHA = '1a78825e89f5f883c326635f3859a27163012b2a305628a56f164014a067e9e4'


def probe_limits(value):
    need(type(value)is dict and set(value)=={'schema','ram_peak_bytes',
        'job_active_process_limit','business_D_writes','research_authority','cpu'} and
        value.get('schema')=='owned_interpreter_probe_resources_v2' and
        type(value.get('ram_peak_bytes'))is int and 0<value['ram_peak_bytes']<=2147483648 and
        type(value.get('job_active_process_limit'))is int and value['job_active_process_limit']==2 and
        value.get('business_D_writes')is False and value.get('research_authority')is False,
        'PROBE_FIXED_RESOURCE_POLICY')
    cpu=value['cpu']
    need(type(cpu)is dict and set(cpu)==CPU_FIELDS and
        cpu['policy']=='WINDOWS_JOB_HARD_RATE_PLUS_MEASURED_USER_KERNEL_TIME' and
        all(type(cpu.get(k))is int for k in CPU_FIELDS-{'policy'}) and
        0<cpu['rate_permyriad']<=10000 and 0<cpu['max_cpu_100ns']<=100000000 and
        0<cpu['max_wall_ms']<=20000 and 1<=cpu['sampling_interval_ms']<=20,
        'PROBE_CPU10_WALL20_NO_AUTOMATIC_INCREASE')
    return value


def probe_protected_object(root, relative, issuer):
    """Fixed activation or its exact signed refs, protected and stable."""
    import os
    import stat
    path=issuer.physical(root,relative)
    for item in (path,*path.parents):
        info=item.lstat()
        need(info.st_uid==0 and not stat.S_ISLNK(info.st_mode) and
            not info.st_mode&0o022,'PROBE_ROOT_PROTECTED_SOURCE')
        if item==root:break
    before=path.lstat()
    identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
        0<before.st_size<=65536,'PROBE_SMALL_SINGLE_SOURCE')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb')as stream:
        need(identity(os.fstat(stream.fileno()))==identity(before),'PROBE_SOURCE_OPEN')
        raw=stream.read(65537)
        need(identity(os.fstat(stream.fileno()))==identity(before) and
            identity(path.lstat())==identity(before),'PROBE_SOURCE_CHANGED')
    need(len(raw)==before.st_size,'PROBE_SOURCE_FULL_READ')
    value=issuer.decode(raw)
    need(type(value)is dict,'PROBE_OBJECT')
    return raw,value


def probe_source_object(root, ref, issuer):
    reference(ref)
    raw,value=probe_protected_object(root,ref['path'],issuer)
    need(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'],
        'PROBE_SOURCE_WHOLE_IDENTITY')
    return value


def probe_frozen_review(root, receipt, scope, now, issuer):
    """The new engineering grant may not select legacy review by omission."""
    import canonical_delivery_registry as registry
    accepted=issuer.obj(root,receipt,65536)
    signature=issuer.obj(root,accepted['signature'],65536)
    path=Path(signature['manifest_path'])
    need(path.is_absolute() and path.is_relative_to(root),'PROBE_REVIEW_MANIFEST_PATH')
    manifest=issuer.obj(root,{'path':str(path.relative_to(root)),
        'sha256':signature['manifest_sha256']},65536)
    need(manifest.get('frozen_review_criteria_required')is True and
        manifest.get('owned_interpreter_probe_grant')==scope and
        instant(manifest['construction_started_at'])<=now,'PROBE_FROZEN_REVIEW_NOT_LEGACY')
    need(not registry.v9_r2_review_control_errors(signature,manifest,
        {'active_root_sha256':signature['active_root_sha256']}),
        'PROBE_ORIGINAL_REGISTERED_CRITERIA_AND_RUNTIME_VISIBILITY')


def probe_authority(root, task, runtime, now, issuer):
    """Original HMAC/Registry, not an unauthenticated directory or Source GO."""
    raw,activation=probe_protected_object(root,PROBE_ACTIVATION,issuer)
    need(set(activation)=={'schema','enabled','receipt'} and
        activation['schema']=='owned_D_interpreter_probe_activation_v1' and
        activation['enabled']is True,'PROBE_EFFECTIVE_ACTIVATION_MISSING')
    receipt=activation['receipt']
    need(type(receipt)is dict and set(receipt)=={'path','sha256'} and
        task.get('params')=={'qualification_case':PROBE_CASE,
            'owned_interpreter_probe_grant_receipt':receipt},'PROBE_CLOSED_TASK_PARAMS')
    # Exact original verification includes signature, current Root, real Registry
    # append event, reviewer and manifest whole identity. It does not issue.
    scope=issuer.authenticated_scope(root,receipt,'owned_interpreter_probe_grant')
    probe_frozen_review(root,receipt,scope,now,issuer)
    fields={'schema','mission','batch','node_id','task_id','task_type','qualification_case',
        'worker_generation','worker_identity','probe_policy_ref','Main_scope_ref',
        'Main_runtime_authorization_ref','R19_owner_ref','legacy_obligations_ref',
        'Root_api_source_sha256','Root_resource_reader_source_sha256','not_before',
        'expires_at','max_executions','paid_API_calls','business_D_writes','research_authority','canonical_runtime_pid'}
    need(type(scope)is dict and set(scope)==fields and
        scope['schema']=='owned_D_interpreter_engineering_grant_v2' and
        scope['mission']=='CODEX-QUANT-ROOT-ASCENT-20260909' and
        scope['batch']=='g1g2-ascent-20260926' and
        scope['node_id']==task.get('target_node')=='local-01' and
        scope['task_id']==task['task_id'] and scope['task_type']==task.get('task_type')==
            'worker_startup_governance_check' and scope['qualification_case']==PROBE_CASE and
        scope['worker_generation']==task['worker_generation']==runtime.get('runtime_instance_id') and
        type(scope['canonical_runtime_pid'])is int and 0<scope['canonical_runtime_pid']<=4294967295 and
        type(runtime.get('runtime_pid'))is int and scope['canonical_runtime_pid']==runtime['runtime_pid']and
        scope['Main_scope_ref']==PROBE_MAIN and
        scope['Root_api_source_sha256']==source.ROOT_API_SOURCE_SHA256 and
        scope['Root_resource_reader_source_sha256']==_IMPORTED_SOURCE_SHA256 and
        type(scope['max_executions'])is int and scope['max_executions']==1 and
        type(scope['paid_API_calls'])is int and scope['paid_API_calls']==0 and
        scope['business_D_writes']is False and scope['research_authority']is False,
        'PROBE_FINITE_SIGNED_SCOPE_AND_SOURCE')
    start,end=instant(scope['not_before']),instant(scope['expires_at'])
    need(start<=now<end and 0<(end-start).total_seconds()<=3600 and
        instant(task['lease_expires_at'])<=end,'PROBE_FRESH_SINGLE_WINDOW')
    keys={'worker_version','package_hash','source_hash','runtime_source_hash','manifest_identity_hash'}
    ident=scope['worker_identity']
    need(type(ident)is dict and set(ident)==keys and
        all(type(ident[k])is str and ident[k]==runtime.get(k) for k in keys) and
        all(SHA.fullmatch(ident[k]) for k in keys-{'worker_version'}) and
        0<len(ident['worker_version'])<=64,'PROBE_CURRENT_CANONICAL_WORKER_IDENTITY')
    need(runtime.get('canonical_authoritative')is True and
        runtime.get('credential_scope')=='node_bound' and
        0<=(now-instant(runtime['timestamp'])).total_seconds()<=90,'PROBE_AUTHENTICATED_FRESH_NODE')
    owner=reference(scope['R19_owner_ref'])
    need(owner['sha256']==PROBE_OWNER_SHA,'PROBE_ORIGINAL_R19_OWNER')
    probe_source_object(root,owner,issuer)
    probe_source_object(root,scope['Main_scope_ref'],issuer)
    authorization=probe_source_object(root,scope['Main_runtime_authorization_ref'],issuer)
    expected={'schema':'Main_owned_D_interpreter_runtime_authorization_v2',
        'runtime_issue_load_claim_GO':True,'node_id':'local-01','task_id':task['task_id'],
        'worker_generation':task['worker_generation'],'qualification_case':PROBE_CASE,
        'canonical_runtime_pid':scope['canonical_runtime_pid'],
        'probe_policy_ref':scope['probe_policy_ref'],'Main_scope_ref':PROBE_MAIN,
        'R19_owner_ref':scope['R19_owner_ref']}
    need(authorization.get('runtime_issue_load_claim_GO')is True and encoded(authorization)==encoded(expected),
        'PROBE_ACTUAL_RUNTIME_AUTHORIZATION_NOT_SOURCE_PERMISSION')
    policy=probe_source_object(root,scope['probe_policy_ref'],issuer)
    need(set(policy)=={'schema','Main_scope_ref','task_id','executable_bytes',
        'executable_sha256','resource_policy'} and
        policy['schema']=='owned_D_interpreter_canary_Source_policy_v1' and
        policy['Main_scope_ref']==PROBE_MAIN and policy['task_id']==task['task_id'] and
        type(policy['executable_bytes'])is int and 0<policy['executable_bytes']<=128*1024**2 and
        type(policy['executable_sha256'])is str and SHA.fullmatch(policy['executable_sha256']),
        'PROBE_FIXED_POLICY_EXECUTABLE_IDENTITY')
    probe_limits(policy['resource_policy'])
    legacy=probe_source_object(root,scope['legacy_obligations_ref'],issuer)
    legacy_accounting(legacy)
    return scope,policy,hashlib.sha256(raw).hexdigest()


def interpreter_probe_preengine_check(api, body):
    """Read-only original endpoint; fixed engineering Job, no result bootstrap."""
    import fcntl
    started=time.monotonic()
    try:
        proof=qualified_api(api)
        import research_deterministic_grant as issuer
        from deterministic_preengine_snapshot import task_snapshot,node_snapshot
        need(body.execution_contract_version==PROBE_CASE,'EXPLICIT_ENGINEERING_VERSION')
        with api.TASK_CLAIM_LOCK.open('rb')as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
            states=task_snapshot(api.PROJECT_ROOT,include_legacy=api.READ_LEGACY_TASKS)
            runtime=node_snapshot(api.PROJECT_ROOT,body.node_id)
            task=states.get(body.current_task)or{}
            generation=body.worker_generation or body.runtime_instance_id
            now=datetime.now(timezone.utc)
            need(task.get('status')in {'claimed','running'} and
                task.get('claimed_by')==body.node_id=='local-01' and
                task.get('claim_id')==body.current_claim_id and
                task.get('worker_generation')==generation==body.runtime_instance_id and
                bool(body.lease_token) and hashlib.sha256(str(body.lease_token).encode()).hexdigest()==
                    task.get('lease_token_sha256') and
                runtime.get('runtime_source_hash')==body.runtime_source_hash and
                digest(task.get('params'))==body.params_sha256 and
                now<instant(task['lease_expires_at']),'PROBE_CURRENT_CANONICAL_CLAIM')
            risk=str(task.get('task_risk_class')or api.classify_task_risk(task['task_type'],task['params'])).upper()
            need(api.worker_claim_gate(body.node_id,risk,task['task_type']).get('decision')=='ALLOW' and
                not api.task_declared_runtime_pin_blockers(task,body.node_id,generation) and
                api.task_worker_version_state(task,body.node_id,runtime=runtime)[0] and
                api.task_capability_state(task,body.node_id,runtime=runtime)[0] and
                api.task_dependencies_met(task,states),'PROBE_ORIGINAL_WORKER_GATES')
            scope,policy,activation_hash=probe_authority(api.PROJECT_ROOT,task,runtime,now,issuer)
            budget=probe_limits(policy['resource_policy'])
            need(body.leaf_source_sha256==scope['probe_policy_ref']['sha256'],'PROBE_POLICY_PIN')
            native_resources(body.owned_leaf_native_sample,now,budget)
            need(not any(t.get('claimed_by')=='local-01' and t.get('status')in {'claimed','running'}
                and k!=task['task_id'] and instant(t['lease_expires_at'])>now
                for k,t in states.items()),'PROBE_SOLE_CURRENT_LEASE')
            scope2,policy2,activation_hash2=probe_authority(api.PROJECT_ROOT,task,runtime,
                datetime.now(timezone.utc),issuer)
            need((scope2,policy2,activation_hash2)==(scope,policy,activation_hash) and
                task_snapshot(api.PROJECT_ROOT,include_legacy=api.READ_LEGACY_TASKS)==states and
                node_snapshot(api.PROJECT_ROOT,body.node_id)==runtime and qualified_api(api)==proof,
                'PROBE_TERMINAL_CANONICAL_DOUBLE_READ')
            now=datetime.now(timezone.utc)
            need(now<instant(task['lease_expires_at']) and time.monotonic()-started<=10,
                'PROBE_FRESH_SAME_LEASE')
            base={'task_id':task['task_id'],'claim_id':task['claim_id'],'worker_generation':generation,
                'runtime_source_hash':body.runtime_source_hash,'params_sha256':body.params_sha256,
                'grant':task['params']['owned_interpreter_probe_grant_receipt'],'checked_at':now.isoformat(),
                'canonical_runtime_pid':scope['canonical_runtime_pid']}
            engine=dict(base,schema_version='deterministic_engine_limits_v4_owned_leaf',
                expires_at=task['lease_expires_at'],ram_peak_bytes=budget['ram_peak_bytes'],
                compute_slot_limit=2,job_compute_slots=2,helper_process_limit=0,
                job_active_process_limit=2,memory_accounting='windows_job_committed_bytes',
                leaf_source_sha256=body.leaf_source_sha256,resource_policy=deepcopy(budget))
            return dict(base,schema=PROBE_READBACK,allowed=True,new_lease=False,new_grant=False,
                canonical_write=False,lease_expires_at=task['lease_expires_at'],
                canonical_claim_lease_expires_at=task['lease_expires_at'],
                API_loaded_source_sha256=source.ROOT_API_SOURCE_SHA256,
                resource_reader_source_sha256=_IMPORTED_SOURCE_SHA256,Main_scope_ref=deepcopy(PROBE_MAIN),
                leaf_source_sha256=body.leaf_source_sha256,resource_policy=deepcopy(budget),
                input_custody_required=True,namespace_custody_required=False,
                legacy_obligations_ref=deepcopy(scope['legacy_obligations_ref']),engine_limits=engine)
    except (ValueError,OSError,KeyError,TypeError,AttributeError,ImportError,OverflowError,RecursionError):
        return {'schema':PROBE_READBACK,'allowed':False,'reason':'owned_interpreter_probe_refused',
            'new_lease':False,'new_grant':False,'canonical_write':False,
            'automatic_retry':False,'first_failure_preserved':True}

# Dynamic current-runtime authority is signed Root data, not a Worker literal.
INITIAL_CAPTURE_REF={'path':'MAIN_OWNED_V2_FIRST_COST_BUDGET_AND_INITIAL_CAPTURE_R1.json',
    'bytes':3574,'sha256':'e01d4a0bf763d6e3070099281f7275a531ccdb2baa9d42abdf857eba2cf2eee1'}


def signed_runtime_actor(root,binding,policy,identity,generation,issuer,*,runtime_pid=None):
    qualification=read_ref(root,binding['authority']['Main_record_refs']['qualification'],issuer)
    value=qualification.get('canonical_runtime_actor')
    keys={'worker_version','package_hash','source_hash','runtime_source_hash','manifest_identity_hash'}
    need(type(value)is dict and set(value)=={'schema','node_id','worker_generation','canonical_runtime_pid',
        'worker_identity','Main_initial_capture_ref'}and
        value['schema']=='owned_leaf_canonical_runtime_actor_v1'and value['node_id']=='local-01'and
        value['worker_generation']==generation and
        type(value['canonical_runtime_pid'])is int and 0<value['canonical_runtime_pid']<=4294967295 and
        type(value['worker_identity'])is dict and set(value['worker_identity'])==keys and
        all(type(value['worker_identity'][k])is str and value['worker_identity'][k]==identity.get(k)for k in keys)and
        all(SHA.fullmatch(value['worker_identity'][k])for k in keys-{'worker_version'})and
        0<len(value['worker_identity']['worker_version'])<=64 and
        encoded(value['Main_initial_capture_ref'])==encoded(INITIAL_CAPTURE_REF),
        'SIGNED_CURRENT_RUNTIME_ACTOR_REQUIRED')
    if runtime_pid is not None:
        need(type(runtime_pid)is int and runtime_pid==value['canonical_runtime_pid'],
            'SIGNED_ACTOR_AND_CURRENT_CANONICAL_PID')
    dependencies=[ref for item in policy['catalog']for ref in item['dependencies']]
    need(sum(ref=={'path':INITIAL_CAPTURE_REF['path'],'sha256':INITIAL_CAPTURE_REF['sha256']}
        for ref in dependencies)==1,'SIGNED_INITIAL_CAPTURE_SOURCE_DEPENDENCY')
    read_ref(root,INITIAL_CAPTURE_REF,issuer)
    return deepcopy(value)
