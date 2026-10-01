"""Pure, evidence-bound close/retry planning for one failed self-update attempt.

No network, filesystem, kernel writes, subprocesses, or automatic execution.
The trusted caller must obtain complete canonical task history in the kernel
precommit transaction and pass a separately approved authorization hash.
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
import re

TYPE = 'worker_self_update'
ACTION = 'supersede_failed_update_attempt_then_retry_once'
TRANSIENT_ERRORS = {'The read operation timed out', 'timed out', '[WinError 10054] An existing connection was forcibly closed by the remote host'}
AUTH_KEYS = {'schema_version','authorization_id','approved_by','status','action','task_id','node_id',
    'claim_id','worker_generation','task_commit_seq','task_payload_sha256','evidence_id',
    'evidence_commit_seq','evidence_payload_sha256','evidence_sha256','original_runtime_identity',
    'replacement_runtime_identity','target_identity','issued_at','expires_at','retry_task_id',
    'task_projection_sha256','evidence_projection_sha256'}
IDENTITY_KEYS = {'worker_version','package_hash','runtime_source_hash','manifest_identity_hash','runtime_instance_id'}
TARGET_KEYS = {'target_worker_version','package_hash','source_hash','manifest_identity_hash'}


class Refused(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise Refused(code)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
        separators=(',',':'),allow_nan=False).encode()).hexdigest()


def parse_time(value):
    require(isinstance(value,str), 'time_type')
    try:
        parsed = datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        raise Refused('time_invalid') from None
    require(parsed.tzinfo is not None, 'time_zone_missing')
    return parsed.astimezone(timezone.utc)


def strict_json(raw):
    require(isinstance(raw,bytes) and len(raw) <= 1024*1024, 'evidence_size')
    def pairs(items):
        result = {}
        for key,value in items:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    def invalid(_):
        raise Refused('nonfinite_json')
    try:
        result = json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)
    except (ValueError,UnicodeError) as exc:
        if isinstance(exc,Refused):
            raise
        raise Refused('evidence_json_invalid') from None
    require(isinstance(result,dict),'evidence_object')
    return result


def identity(row):
    runtime_source, source = row.get('runtime_source_hash'),row.get('source_hash')
    require(not (runtime_source and source) or runtime_source == source,'source_alias_conflict')
    result = {key:row.get(key) for key in IDENTITY_KEYS}
    result['runtime_source_hash'] = runtime_source or source
    return result


def physical_rows(history, task_id):
    require(isinstance(history,list) and 0 < len(history) <= 128,'history_bound')
    rows = []
    for item in history:
        row = item['row']
        require(row.get('task_id') == task_id,'cross_task_history')
        require(item['commit_seq'] == row.get('_v8_commit_seq'),'physical_commit_conflict')
        require(item['payload_sha256'] == row.get('_v8_payload_sha256'),'physical_hash_conflict')
        require(row.get('_v8_projection_ordinal') == item['ordinal'],'physical_ordinal_conflict')
        # This hash binds the actual stored projection, NOT the kernel's
        # different pre-projection payload hash. No historical reconstruction.
        require(hashlib.sha256(item['projection_json'].encode('utf-8')).hexdigest() ==
            item['projection_sha256'] and json.loads(item['projection_json']) == row,'projection_content_conflict')
        require(item['ledger'] in {'tasks.jsonl','results.jsonl','evidence_index.jsonl'},'ledger_role')
        rows.append(item)
    return sorted(rows,key=lambda item:(item['commit_seq'],item.get('ordinal',0)))


def authorization(auth, trusted_sha256, now):
    require(isinstance(auth,dict) and set(auth) == AUTH_KEYS,'authorization_schema')
    require(digest(auth) == trusted_sha256,'authorization_hash')
    require(auth['schema_version'] == 'maintenance_stage_failure_close_authorization_v1'
            and auth['status'] == 'APPROVED' and auth['action'] == ACTION,'authorization_scope')
    require(bool(auth['authorization_id']) and bool(auth['approved_by']),'authorization_identity')
    issued, expires = parse_time(auth['issued_at']),parse_time(auth['expires_at'])
    require(issued <= now < expires and 0 < (expires-issued).total_seconds() <= 900,'authorization_window')
    require(auth['node_id'] == 'local-01','node_scope')
    for key in ('original_runtime_identity','replacement_runtime_identity'):
        require(set(auth[key]) == IDENTITY_KEYS and all(auth[key].values()),'runtime_identity_schema')
    require(set(auth['target_identity']) == TARGET_KEYS,'target_identity_schema')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,159}',auth['retry_task_id']) is not None
        and auth['retry_task_id'] != auth['task_id'],'retry_task_identity')


def prepare_close(history, evidence_raw, auth, trusted_sha256, runtime, now):
    """Return one typed lifecycle command; no result or release is fabricated."""
    authorization(auth,trusted_sha256,now)
    rows = physical_rows(history,auth['task_id'])
    require(not any(r['ledger'] == 'results.jsonl' for r in rows),'result_already_exists')
    tasks = [r for r in rows if r['ledger'] == 'tasks.jsonl']
    require(bool(tasks),'task_missing')
    latest, task = tasks[-1],tasks[-1]['row']
    require(task.get('status') in {'running','claimed'},'task_not_active')
    require(task.get('task_type') == TYPE and task.get('task_risk_class') == 'RECOVERY_SAFE','maintenance_only')
    require(not task.get('protected') and not task.get('protected_lease_until'),'protected_task')
    require(not any(k.startswith('result_') for k in task),'result_lifecycle_already_present')
    require(latest['commit_seq'] == auth['task_commit_seq'] and latest['payload_sha256'] == auth['task_payload_sha256'],'task_cas')
    require(latest['projection_sha256'] == auth['task_projection_sha256'],'task_projection_cas')
    for key in ('claim_id','worker_generation'):
        require(task.get(key) == auth[key] and bool(auth[key]),'claim_binding')
    require(task.get('target_node') == task.get('claimed_by') == auth['node_id'],'task_node')
    require(task.get('lease_fencing_required') is True and parse_time(task['lease_expires_at']) <= now,'lease_not_expired')
    params = task['params']
    require(params.get('bootstrap_self_update_staging') is True and
        params.get('handler_schema') == 'worker_self_update_stage_v1','update_schema')
    require(all(params.get(k) is True for k in ('no_trading','research_only','live_forbidden',
        'forward_forbidden','dry_run_forbidden','deploy_forbidden')),'non_economic_boundary')
    require({k:params.get(k) for k in TARGET_KEYS} == auth['target_identity'],'target_pins')
    indexes = [r for r in rows if r['ledger'] == 'evidence_index.jsonl']
    require(len(indexes) == 1,'evidence_ambiguous')
    item, index = indexes[0],indexes[0]['row']
    require(item['commit_seq'] == auth['evidence_commit_seq'] and
        item['payload_sha256'] == auth['evidence_payload_sha256'] and
        index.get('evidence_id') == auth['evidence_id'],'evidence_cas')
    require(item['projection_sha256'] == auth['evidence_projection_sha256'],'evidence_projection_cas')
    require(index.get('evidence_type') == TYPE and index.get('node_id') == auth['node_id'],'evidence_role')
    require(hashlib.sha256(evidence_raw).hexdigest() == auth['evidence_sha256'] == index.get('content_sha256'),'evidence_hash')
    att = index.get('producer_attestation') or {}
    require(att.get('attestation_status') == 'VERIFIED' and att.get('authenticated_scope') == 'node_bound'
        and att.get('conflicts') == [] and att.get('runtime_identity_match') is True,'evidence_authentication')
    require((att.get('lineage') or {}).get('task_id') == auth['task_id'] and
        (att.get('lineage') or {}).get('claim_id') == auth['claim_id'],'evidence_claim')
    require(identity(att.get('runtime_identity') or {}) == auth['original_runtime_identity']
        and auth['original_runtime_identity']['runtime_instance_id'] == auth['worker_generation'],'original_runtime')
    binding = att.get('artifact_binding') or {}
    require(binding.get('hub_computed') is True and binding.get('bound') is True
        and binding.get('artifact_sha256') == auth['evidence_sha256'],'artifact_attestation')
    doc = strict_json(evidence_raw)
    require(doc.get('schema_version') == 'worker_self_update_evidence_v2' and
        doc.get('task_type') == TYPE and doc.get('task_id') == auth['task_id'] and
        doc.get('node_id') == auth['node_id'],'document_binding')
    require(doc.get('current_runtime_instance_id') == auth['worker_generation'] and
        doc.get('current_runtime_source_hash') == auth['original_runtime_identity']['runtime_source_hash'] and
        doc.get('current_version') == auth['original_runtime_identity']['worker_version'],'document_runtime')
    require(doc.get('status_ok') is False and doc.get('update_state') == 'STAGE_FAILED'
        and doc.get('activation_pending') is False and doc.get('restart_after_result') is False,'stage_not_failed')
    require(doc.get('error') in TRANSIENT_ERRORS,'non_transport_failure')
    require(parse_time(task['claimed_at']) <= parse_time(doc['started_at']) <= parse_time(doc['finished_at'])
        <= parse_time(index['timestamp']) <= now,'evidence_time')
    require(runtime.get('canonical_authoritative') is True and runtime.get('credential_scope') == 'node_bound'
        and runtime.get('identity_conflict') is not True,'runtime_authority')
    require(identity(runtime) == auth['replacement_runtime_identity'] and
        runtime.get('node_id') == auth['node_id'],'replacement_runtime')
    require(runtime.get('startup_owner') == 'task_scheduler_worker_host','runtime_supervisor')
    require(runtime.get('current_task') == auth['task_id'] and runtime.get('current_claim_id') == auth['claim_id'],'runtime_current_claim')
    require(runtime.get('runtime_instance_id') != auth['worker_generation'] and
        parse_time(runtime['process_started_at']) > parse_time(doc['finished_at']),'orphan_generation')
    age = (now-parse_time(runtime['timestamp'])).total_seconds()
    require(0 <= age <= 180,'runtime_freshness')
    successor = copy.deepcopy({k:v for k,v in task.items() if not k.startswith('_v8_')})
    successor.update(status='superseded',timestamp=auth['issued_at'],superseded_at=auth['issued_at'],
        supersede_reason='authenticated_self_update_stage_failure_missing_result',
        maintenance_closure={'schema_version':'maintenance_stage_failure_close_v1',
            'authorization_id':auth['authorization_id'],'authorization_sha256':trusted_sha256,
            'evidence_id':auth['evidence_id'],'evidence_sha256':auth['evidence_sha256'],
            'original_task_commit_seq':auth['task_commit_seq'],
            'original_claim_id':auth['claim_id'],'original_worker_generation':auth['worker_generation'],
            'observed_replacement_generation':runtime['runtime_instance_id'],
            'retry_task_id':auth['retry_task_id'],'retry_budget':1,'no_worker_result_created':True,
            'no_engine_execution':True,'activation_proven':False})
    return {'command_type':'maintenance_stage_failure_close',
        'command_id':'maintenance_stage_failure_close:'+trusted_sha256,
        'metadata':{'authorization_sha256':trusted_sha256,'expected_task_commit_seq':auth['task_commit_seq'],
            'expected_task_payload_sha256':auth['task_payload_sha256'],'no_result_required':True,
            'expected_task_projection_sha256':auth['task_projection_sha256'],
            'expected_evidence_projection_sha256':auth['evidence_projection_sha256'],
            'evidence_sha256':auth['evidence_sha256']},
        'record':successor}


def transaction_history(conn, root, task_id):
    """Read physical authoritative columns inside the already-held write transaction."""
    paths = [str(root/'14_ledgers'/name) for name in ('tasks.jsonl','results.jsonl','evidence_index.jsonl')]
    found = conn.execute('SELECT o.ledger_path,o.payload_json,o.commit_seq,o.ordinal,o.payload_sha256,'
        'k.command_id,k.commit_sha256 FROM outbox o '
        'JOIN commits k ON k.commit_seq=o.commit_seq '
        'WHERE o.ledger_path IN (?,?,?) AND json_extract(o.payload_json,?)=? ORDER BY o.commit_seq,o.ordinal LIMIT 129',
        (*paths,'$.task_id',task_id)).fetchall()
    require(len(found) <= 128,'history_bound')
    output = []
    for r in found:
        require(len(r[1].encode('utf-8')) <= 1024*1024,'projection_size')
        row=json.loads(r[1])
        require(row.get('_v8_command_id') == r[5] and row.get('_v8_commit_sha256') == r[6],'commit_identity')
        output.append({'ledger':r[0].rsplit('/',1)[-1],'row':row,'commit_seq':r[2],
             'ordinal':r[3],'payload_sha256':r[4],'projection_json':r[1],
             'projection_sha256':hashlib.sha256(r[1].encode('utf-8')).hexdigest()})
    return output


def prepare_retry(closed_task, auth, trusted_sha256, runtime, release, now, task_id_exists):
    """An explicit one-shot successor payload, not an upload under an old claim."""
    authorization(auth,trusted_sha256,now)
    closure = closed_task.get('maintenance_closure') or {}
    require(closed_task.get('task_id') == auth['task_id'] and closed_task.get('task_type') == TYPE
        and closed_task.get('status') == 'superseded' and closure.get('authorization_sha256') == trusted_sha256,'closure_binding')
    require(closure.get('retry_task_id') == auth['retry_task_id'] and closure.get('retry_budget') == 1,'retry_budget')
    require(not task_id_exists(auth['retry_task_id']),'retry_already_exists')
    require(identity(runtime) == auth['replacement_runtime_identity'] and runtime.get('canonical_authoritative') is True
        and runtime.get('credential_scope') == 'node_bound' and runtime.get('identity_conflict') is not True,'retry_runtime')
    require(runtime.get('node_id') == auth['node_id'] and runtime.get('startup_owner') == 'task_scheduler_worker_host','retry_runtime_node')
    require(runtime.get('current_task') == '' and runtime.get('current_claim_id') == '','worker_not_released')
    require(release.get('task_id') == auth['task_id'] and release.get('node_id') == auth['node_id']
        and release.get('current_task_terminal_released') is True,'release_receipt')
    require(parse_time(closed_task['timestamp']) <= parse_time(release['timestamp']) <= parse_time(runtime['timestamp']) <= now
        and (now-parse_time(runtime['timestamp'])).total_seconds() <= 180,'release_time')
    require({k:closed_task['params'].get(k) for k in TARGET_KEYS} == auth['target_identity'],'retry_pins')
    return {'task_id':auth['retry_task_id'],'task_type':TYPE,'target_node':auth['node_id'],
        'priority':closed_task.get('priority',90),'task_risk_class':'RECOVERY_SAFE',
        'require_worker_version':auth['replacement_runtime_identity']['worker_version'],
        'required_capabilities':['worker_self_update'],'params':copy.deepcopy(closed_task['params']),
        'supersedes_maintenance_attempt':auth['task_id'],
        'maintenance_retry_authorization_sha256':trusted_sha256,'maintenance_retry_ordinal':1}
