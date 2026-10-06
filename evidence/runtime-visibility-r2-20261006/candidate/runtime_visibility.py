"""Bounded public-state projection ONLY. No files, SQL, services or writes.

The input is observations from the original deterministic, qualified readers.
Git custody bytes are never executable requests. CLI is stdin validation only.
"""
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SCHEMA = 'quant-fabric/runtime-visibility/1'
REQUEST_SCHEMA = 'quant-fabric/runtime-visibility-request/1'
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
OPERATION = 'project_runtime_state_readonly'
SLOTS = ('services', 'workers', 'canonical', 'programs', 'supply', 'report_summary')
SERVICES = ('cloud-hub-api.service', 'quant-fabric-self-operating-daemon.service',
            'hermes-gateway-cloud-hub.service', 'crond.service')
SOURCE_STATUSES = {'READ', 'UNKNOWN', 'NOT_CONNECTED', 'NOT_APPLICABLE'}
HEADER_KEYS = ('task_id', 'task_type', 'status', 'claim_id', 'node_id', 'target_node',
               'result_id', 'result_status', 'result_claim_id', 'run_id', 'timestamp',
               'claimed_at', 'running_at', 'completed_at', 'engine_started',
               'engine_execution_proven', 'commit_seq', 'ordinal', 'committed_at',
               'payload_sha256', 'kind')
ACTIVE = {'pending', 'claimed', 'running', 'queued'}
TERMINAL = {'completed', 'failed', 'partial', 'rejected'}
RESEARCH_LEVEL = 'EXPOSED_DEVELOPMENT_NOT_INDEPENDENT_OOS_OR_LIVE'


def require(ok, code):
    if not ok:
        raise ValueError(code)


def stamp(value):
    # Existing reporting_snapshot semantics, with explicit finite/boolean rejection.
    if isinstance(value, datetime):
        parsed = value
    elif type(value) in (int, float):
        require(math.isfinite(value), 'INVALID_TIME')
        parsed = datetime.fromtimestamp(value, timezone.utc)
    else:
        require(type(value) is str and len(value) <= 48, 'INVALID_TIME')
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(parsed.tzinfo is not None and parsed.utcoffset() is not None, 'NAIVE_TIME')
    return parsed.astimezone(timezone.utc)


def iso(value):
    return stamp(value).isoformat()


def time_or_none(value):
    try:
        return iso(value)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def identifier(value):
    return value if type(value) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}', value) else None


def code(value):
    return value if type(value) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,95}', value) else 'UNKNOWN'


def pin(value, size=64):
    return value if type(value) is str and re.fullmatch('[0-9a-f]{'+str(size)+'}', value) else None


def boolean(value):
    if type(value) is bool:
        return value
    if type(value) is int and value in (0, 1):
        return bool(value)
    return None


def integer(value, maximum=2**63-1):
    return value if type(value) is int and 0 <= value <= maximum else None


def bounded(value, depth=0, nodes=None):
    # No arbitrary Python objects/custom serializers, recursion or huge fields.
    if nodes is None:
        nodes = [0]
    nodes[0] += 1
    require(nodes[0] <= 12000 and depth <= 12, 'INPUT_STRUCTURE_LIMIT')
    if type(value) is dict:
        require(len(value) <= 512 and all(type(k) is str and len(k) <= 160 for k in value), 'INPUT_OBJECT_LIMIT')
        for item in value.values():
            bounded(item, depth+1, nodes)
    elif type(value) is list:
        require(len(value) <= 512, 'INPUT_LIST_LIMIT')
        for item in value:
            bounded(item, depth+1, nodes)
    elif type(value) is str:
        require(len(value) <= 8192, 'INPUT_STRING_LIMIT')
    else:
        require(value is None or type(value) in (bool, int, float), 'INPUT_NOT_JSON')
        if type(value) is float:
            require(math.isfinite(value), 'INPUT_NONFINITE')


def encoded(value):
    bounded(value)
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)+'\n').encode()
    require(len(raw) <= 1024*1024, 'INPUT_BYTE_LIMIT')
    return raw


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def request(value, generated_at):
    require(type(value) is dict and set(value) <= {'schema', 'operation', 'mission', 'request_id', 'issued_at', 'task_ids'}, 'REQUEST_FIELDS')
    require(value.get('schema') == REQUEST_SCHEMA and value.get('operation') == OPERATION and
            value.get('mission') == MISSION, 'READONLY_REQUEST_CONTRACT')
    require(identifier(value.get('request_id')) is not None, 'REQUEST_ID')
    require(stamp(value.get('issued_at')) <= stamp(generated_at), 'REQUEST_FUTURE')
    ids = value.get('task_ids', [])
    require(type(ids) is list and len(ids) <= 16 and all(identifier(x) for x in ids), 'REQUEST_TASK_IDS')
    require(len(set(ids)) == len(ids), 'REQUEST_TASK_IDS')
    return value


def freshness(event_at, generated_at, ttl=1800):
    try:
        age = (stamp(generated_at)-stamp(event_at)).total_seconds()
        if age < 0:
            return {'status': 'UNKNOWN', 'age_seconds': None, 'reason': 'SOURCE_EVENT_IN_FUTURE'}
        return {'status': 'FRESH' if age <= ttl else 'STALE', 'age_seconds': age,
                'reason': 'SOURCE_EVENT_AGE', 'display_ttl_seconds': ttl}
    except (ValueError, TypeError, OverflowError, OSError):
        return {'status': 'UNKNOWN', 'age_seconds': None, 'reason': 'SOURCE_EVENT_TIME_UNKNOWN'}


def observation(data, *, source_version, source_hash, source_hash_kind,
                observed_at, collected_at, event_at=None, received_at=None,
                coverage_complete=False, status='READ', reason=None):
    """DTO constructor for trusted original readers; neither acceptance nor grant."""
    return {'data': data, 'source': {'status': status, 'version': source_version,
        'sha256': source_hash, 'hash_kind': source_hash_kind, 'projection_sha256': digest(data),
        'event_at': time_or_none(event_at), 'source_observed_at': iso(observed_at),
        'collection_at': iso(collected_at), 'received_at': time_or_none(received_at),
        'coverage_complete': coverage_complete is True, 'reason': reason}}


def checked_source(slot, envelope, generated_at, gaps):
    missing = {'status': 'NOT_CONNECTED', 'version': 'UNKNOWN', 'sha256': None,
               'projection_sha256': None, 'hash_kind': 'UNKNOWN', 'event_at': None,
               'source_observed_at': None, 'collection_at': None, 'received_at': None,
               'coverage_complete': False, 'reason': 'SOURCE_NOT_CONNECTED'}
    if envelope is None:
        gaps.append({'source': slot, 'reason': 'SOURCE_NOT_CONNECTED'})
        return None, missing
    try:
        require(type(envelope) is dict and set(envelope) == {'data', 'source'} and type(envelope['source']) is dict, 'SOURCE_SHAPE')
        data, src = envelope['data'], envelope['source']
        require(src.get('status') in SOURCE_STATUSES, 'SOURCE_STATUS')
        safe = {k: missing[k] for k in missing}
        safe.update(status=src['status'], version=identifier(src.get('version')) or 'UNKNOWN',
                    sha256=pin(src.get('sha256')), projection_sha256=pin(src.get('projection_sha256')),
                    hash_kind=src.get('hash_kind') if src.get('hash_kind') in ('RAW_FILE', 'PROJECTED_HEADERS', 'OBSERVATION') else 'UNKNOWN',
                    event_at=time_or_none(src.get('event_at')), source_observed_at=time_or_none(src.get('source_observed_at')),
                    collection_at=time_or_none(src.get('collection_at')), received_at=time_or_none(src.get('received_at')),
                    coverage_complete=src.get('coverage_complete') is True, reason=code(src.get('reason')))
        require(safe['projection_sha256'] == digest(data), 'PROJECTION_HASH_MISMATCH')
        require(safe['sha256'] is not None and safe['hash_kind'] != 'UNKNOWN', 'SOURCE_HASH_BINDING_MISSING')
        observed, collected = stamp(safe['source_observed_at']), stamp(safe['collection_at'])
        require(observed <= collected <= stamp(generated_at), 'SOURCE_CLOCK_ORDER')
        if safe['event_at'] is not None:
            require(stamp(safe['event_at']) <= observed, 'SOURCE_EVENT_AFTER_OBSERVATION')
        if safe['received_at'] is not None:
            require(collected <= stamp(safe['received_at']) <= stamp(generated_at), 'SOURCE_RECEIPT_CLOCK_ORDER')
        if safe['status'] != 'READ':
            gaps.append({'source': slot, 'reason': safe['status']})
            return None, safe
        return data, safe
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        # Never echo source bodies, SQL error messages, private paths or free text.
        gaps.append({'source': slot, 'reason': 'SOURCE_INVALID_OR_CLOCK_OR_PIN_CONFLICT'})
        return None, {**missing, 'status': 'UNKNOWN', 'reason': 'SOURCE_INVALID_OR_CLOCK_OR_PIN_CONFLICT'}


def worker_view(data, meta, generated_at, gaps):
    unknown = {'status': meta['status'] if meta['status'] != 'READ' else 'UNKNOWN', 'node_id': 'local-01',
               'last_seen': None, 'current_task': None, 'current_claim_id': None,
               'worker_load_mode': 'UNKNOWN', 'runtime_pid': None,
               'canonical_runtime_observed_at': None, 'canonical_runtime_freshness_proven': None,
               'canonical_authoritative': None, 'freshness': freshness(None, generated_at),
               'trading_mode': 'UNKNOWN', 'trading_mode_reason': 'NO_BOUND_EXECUTION_MODE_SOURCE',
               'load_mode_semantics': 'WORKER_LOAD_VALVE_NOT_TRADING_MODE',
               'runtime_pid_semantics': 'HEARTBEAT_DECLARATION_NOT_OS_PROCESS_VERIFICATION'}
    if type(data) is not dict:
        return unknown
    workers = data.get('workers', data)
    node = workers.get('local-01') if type(workers) is dict else None
    if type(node) is not dict:
        gaps.append({'source': 'workers', 'reason': 'LOCAL_01_MISSING'})
        return unknown
    seen = time_or_none(node.get('last_seen'))
    if seen is not None and stamp(seen) > stamp(meta['source_observed_at']):
        gaps.append({'source':'workers','reason':'WORKER_EVENT_AFTER_OBSERVATION'})
        return unknown
    age = freshness(seen, generated_at)
    if age['status'] != 'FRESH':
        gaps.append({'source': 'workers', 'reason': 'WORKER_'+age['status']})
    mode = node.get('current_mode')
    return {**unknown, 'status': 'READ', 'last_seen': seen,
        'current_task': identifier(node.get('current_task')),
        'current_claim_id': identifier(node.get('current_claim_id')),
        'worker_load_mode': mode if mode in ('light', 'medium', 'heavy', 'cooldown') else 'UNKNOWN',
        'runtime_pid': integer(node.get('runtime_pid'), 2**31-1),
        'canonical_runtime_observed_at': time_or_none(node.get('canonical_runtime_observed_at')),
        'canonical_runtime_freshness_proven': boolean(node.get('canonical_runtime_freshness_proven')),
        'canonical_authoritative': boolean(node.get('canonical_authoritative')), 'freshness': age}


def canonical_view(data, meta, worker, selected, generated_at, gaps):
    result = {'status': meta['status'], 'coverage_complete': False, 'scope': 'BOUNDED_CANONICAL_HEADERS_ONLY',
              'watermark': None, 'tasks': [], 'task_header_count': None, 'active_header_count': None,
              'worker_link': 'UNKNOWN', 'is_governance_claim': False, 'engine_acceptance': 'UNKNOWN'}
    if type(data) is not dict or type(data.get('rows')) is not list:
        return result
    rows = data['rows']; require(len(rows) <= 256, 'CANONICAL_HEADER_ROW_LIMIT')
    tasks, results, seen_keys = {}, [], set()
    for raw in rows:
        require(type(raw) is dict, 'HEADER_SHAPE')
        tid = identifier(raw.get('task_id'))
        require(tid is not None, 'HEADER_TASK_ID')
        if selected and tid not in selected:
            continue
        seq, ordinal = integer(raw.get('commit_seq')), integer(raw.get('ordinal'))
        require(seq is not None and seq > 0 and ordinal is not None and pin(raw.get('payload_sha256')), 'HEADER_PROVENANCE')
        require((seq,ordinal) not in seen_keys, 'HEADER_DUPLICATE_KEY')
        seen_keys.add((seq,ordinal))
        committed = time_or_none(raw.get('committed_at'))
        require(committed is not None and stamp(committed) <= stamp(meta['source_observed_at']), 'HEADER_COMMIT_CLOCK')
        for name in ('timestamp', 'claimed_at', 'running_at', 'completed_at'):
            if raw.get(name) is not None:
                require(time_or_none(raw[name]) is not None and stamp(raw[name]) <= stamp(committed), 'HEADER_EVENT_CLOCK')
        row = {k: raw.get(k) for k in HEADER_KEYS}
        row.update(task_id=tid, commit_seq=seq, ordinal=ordinal, committed_at=committed)
        if raw.get('kind') == 'task':
            prior = tasks.get(tid)
            if prior is None or (seq, ordinal) > (prior['commit_seq'], prior['ordinal']):
                tasks[tid] = row
        elif raw.get('kind') == 'result':
            results.append(row)
        else:
            raise ValueError('HEADER_KIND')
    complete = meta['coverage_complete'] and data.get('truncated') is False
    for tid, row in sorted(tasks.items()):
        claim, rid = identifier(row.get('claim_id')), identifier(row.get('result_id'))
        matches = [r for r in results if r['task_id'] == tid and identifier(r.get('result_id')) == rid] if rid else []
        link, run, engine = 'NOT_APPLICABLE' if rid is None else 'UNKNOWN', None, 'UNKNOWN'
        if matches:
            matched = [r for r in matches if r['commit_seq'] == row['commit_seq'] and
                       claim is not None and identifier(r.get('result_claim_id') or r.get('claim_id')) == claim]
            if len(matched) == 1:
                link = 'BOUND_CANONICAL_HEADERS_NOT_ENGINE_ACCEPTANCE'
                run = identifier(matched[0].get('run_id'))
                started = boolean(matched[0].get('engine_started'))
                engine = ('REPORTED_ENGINE_STARTED_WITH_RUN_ID' if started is True and run else
                          'REPORTED_NOT_STARTED' if started is False else 'UNKNOWN')
            else:
                gaps.append({'source': 'canonical', 'task_id': tid, 'reason': 'RESULT_CLAIM_OR_COMMIT_CONFLICT'})
                complete = False
        elif rid:
            gaps.append({'source': 'canonical', 'task_id': tid, 'reason': 'RESULT_HEADER_NOT_CONNECTED'})
            complete = False
        status = code(row.get('status'))
        if status not in ACTIVE | TERMINAL:
            complete = False
            gaps.append({'source':'canonical','task_id':tid,'reason':'LIFECYCLE_STATUS_UNKNOWN'})
        result['tasks'].append({'task_id': tid, 'task_type': identifier(row.get('task_type')),
            'claim_id': claim, 'node_id': identifier(row.get('node_id') or row.get('target_node')),
            'lifecycle_status': status, 'result_id': rid, 'result_link': link,
            'run_id': run, 'engine_status': engine, 'engine_evidence_level': 'HEADER_ASSERTION_NOT_INDEPENDENT_EXECUTION_RECEIPT',
            'event_at': time_or_none(row.get('timestamp')), 'claimed_at': time_or_none(row.get('claimed_at')),
            'running_at': time_or_none(row.get('running_at')), 'completed_at': time_or_none(row.get('completed_at')),
            'committed_at': row['committed_at'], 'commit_seq': row['commit_seq'], 'source_sha256': row['payload_sha256'],
            'historical_lifecycle_not_current_run': status in TERMINAL})
    wm = data.get('watermark')
    if type(wm) is dict and integer(wm.get('commit_seq')) is not None and pin(wm.get('commit_sha256')):
        require(time_or_none(wm.get('created_at')) is not None and stamp(wm['created_at']) <= stamp(meta['source_observed_at'])
                and all(r['commit_seq'] <= wm['commit_seq'] for r in [*tasks.values(), *results]), 'HEADER_WATERMARK')
        result['watermark'] = {'commit_seq': wm['commit_seq'], 'commit_sha256': wm['commit_sha256'],
                               'created_at': time_or_none(wm.get('created_at'))}
    else:
        complete = False
        gaps.append({'source': 'canonical', 'reason': 'CANONICAL_WATERMARK_UNKNOWN'})
    result.update(status='READ', coverage_complete=complete, task_header_count=len(tasks),
                  active_header_count=sum(code(r.get('status')) in ACTIVE for r in tasks.values()) if complete else None)
    current = worker.get('current_task')
    if current:
        task = tasks.get(current)
        if task is None:
            result['worker_link'] = 'NOT_CONNECTED'
        elif worker.get('current_claim_id') is None or identifier(task.get('claim_id')) != worker['current_claim_id']:
            result['worker_link'] = 'CLAIM_CONFLICT'
        elif code(task.get('status')) in TERMINAL:
            result['worker_link'] = 'HEARTBEAT_BUSY_CANONICAL_TERMINAL_CONFLICT'
        else:
            result['worker_link'] = 'BOUND_REPORTED_TASK_CLAIM_NOT_ENGINE_EXECUTION'
    if result['worker_link'] not in ('UNKNOWN', 'BOUND_REPORTED_TASK_CLAIM_NOT_ENGINE_EXECUTION'):
        gaps.append({'source': 'canonical', 'reason': result['worker_link']})
    return result


def report_window(data, meta, generated_at, gaps):
    unknown = {'status': meta['status'] if meta['status'] != 'READ' else 'UNKNOWN', 'window': None, 'counts': {'operations': None, 'other': None, 'economic': None},
               'scope': 'ONE_CLOSED_REPORT_WINDOW_NOT_PROJECT_TOTAL_OR_ACCOUNT_TRADES'}
    if type(data) is not dict:
        return unknown
    try:
        window = data['window']; start, end = stamp(window['start']), stamp(window['end'])
        local = end.astimezone(ZoneInfo('Asia/Shanghai'))
        require(end-start == timedelta(days=1) and (local.hour,local.minute,local.second,local.microsecond) == (6,0,0,0)
                and end <= stamp(generated_at), 'REPORT_WINDOW')
        require(meta['coverage_complete'] and data.get('coverage_complete') is True, 'REPORT_COVERAGE')
        require(type(data.get('counts')) is dict and set(data['counts']) == set(unknown['counts']), 'REPORT_COUNTS_OBJECT')
        counts = {k: integer(data['counts'][k]) for k in unknown['counts']}
        require(all(v is not None for v in counts.values()), 'REPORT_COUNT_UNKNOWN')
        return {**unknown, 'status': 'OBSERVED_COVERED_WINDOW', 'window': {'start': iso(start), 'end': iso(end)}, 'counts': counts}
    except (ValueError, KeyError, TypeError):
        gaps.append({'source': 'report_summary', 'reason': 'WINDOW_OR_COVERAGE_OR_COUNTS_UNKNOWN'})
        return unknown


def project(request_value, sources, *, generated_at, custody_reference=None):
    """Pure deterministic view. No authority/identity is inferred from custody."""
    bounded(sources); require(type(sources) is dict and set(sources) <= set(SLOTS), 'SOURCE_SLOTS')
    req = request(request_value, generated_at); generated = iso(generated_at)
    custody = None
    if custody_reference is not None:
        require(type(custody_reference) is dict and set(custody_reference) == {'delivery_identity', 'source_commit'} and
                pin(custody_reference['delivery_identity']) and pin(custody_reference['source_commit'],40), 'CUSTODY_REFERENCE')
        custody = dict(custody_reference)
    gaps, data, meta = [], {}, {}
    for slot in SLOTS:
        data[slot], meta[slot] = checked_source(slot, sources.get(slot), generated, gaps)
    services = []
    for name in SERVICES:
        state = (data['services'] or {}).get(name) if type(data['services']) is dict else None
        services.append({'unit': name, 'health': state if state in ('active','inactive','failed','activating','deactivating') else 'UNKNOWN',
                         'source_status': meta['services']['status'],
                         'observed_at': meta['services']['source_observed_at'],
                         'freshness': freshness(meta['services']['source_observed_at'], generated),
                         'health_only_not_task_or_trading': True})
    worker = worker_view(data['workers'],meta['workers'],generated,gaps)
    try:
        canonical = canonical_view(data['canonical'],meta['canonical'],worker,req.get('task_ids',[]),generated,gaps)
    except (ValueError,TypeError,KeyError):
        canonical = {'status':'UNKNOWN','tasks':[],'active_header_count':None,'coverage_complete':False,'reason':'CANONICAL_HEADER_CONFLICT'}
        gaps.append({'source':'canonical','reason':'CANONICAL_HEADER_CONFLICT'})
    selected = req.get('task_ids', [])
    found = sorted({row['task_id'] for row in canonical['tasks']})
    missing = sorted(set(selected) - set(found))
    canonical['query_scope'] = {
        'mode': 'REQUESTED_TASK_IDS' if selected else 'ALL_AVAILABLE_BOUNDED_TASK_HEADERS',
        'requested_task_ids': list(selected), 'observed_task_ids': found,
        'missing_requested_task_ids': missing,
        'count_scope': 'REQUESTED_TASK_IDS_ONLY' if selected else 'AVAILABLE_BOUNDED_CANONICAL_HEADERS_ONLY',
        'system_total_coverage': False}
    if missing:
        canonical['coverage_complete'] = False
        canonical['active_header_count'] = None
        for task_id in missing:
            gaps.append({'source':'canonical','task_id':task_id,'reason':'REQUESTED_TASK_HEADER_NOT_OBSERVED'})
    research = {}
    for slot in ('programs','supply'):
        raw = data[slot] if type(data[slot]) is dict else {}
        event = raw.get('generated_at') or meta[slot]['event_at']
        age = freshness(event,generated)
        if time_or_none(event) is not None and (meta[slot]['source_observed_at'] is None or stamp(event)>stamp(meta[slot]['source_observed_at'])):
            age = {'status':'UNKNOWN','age_seconds':None,'reason':'SOURCE_EVENT_AFTER_OBSERVATION'}
        if age['status'] != 'FRESH':gaps.append({'source':slot,'reason':'RESEARCH_SOURCE_'+age['status']})
        research[slot] = {'source_status':meta[slot]['status'],'declared_status':code(raw.get('declared_status') or raw.get('status')),
            'generated_at':time_or_none(event),'freshness':age,'blocker_code':code(raw.get('blocker_code') or raw.get('reason')),
            'next_consumer':identifier(raw.get('next_consumer')),'consumer_execution':'UNKNOWN_NAME_IS_NOT_CLAIM',
            'policy_id':identifier(raw.get('policy_id')),'policy_sha256':pin(raw.get('policy_sha256')),
            'resource_or_financial_authorization':False}
        entries = raw.get('programs', []) if slot == 'programs' else []
        if type(entries) is dict:
            entries = [{'program_id': k, **v} for k,v in entries.items() if type(v) is dict]
        if type(entries) is list and len(entries) <= 32:
            research[slot]['program_headers'] = [{'program_id': identifier(v.get('program_id')),
                'status': code(v.get('status')), 'blocker_code': code(v.get('blocker_code')),
                'next_consumer': identifier(v.get('next_consumer')), 'consumer_execution': 'UNKNOWN_NAME_IS_NOT_CLAIM'}
                for v in entries if type(v) is dict]
        else:
            research[slot]['program_headers'] = []
            gaps.append({'source':slot,'reason':'PROGRAM_HEADER_COVERAGE_UNKNOWN'})
    result = {'schema':SCHEMA,'generated_at':generated,'business_request_id':req['request_id'],
        'business_request_identity':digest(req),'custody_reference':custody,
        'authority':'DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE','services':services,'worker':worker,
        'canonical':canonical,'research_level':RESEARCH_LEVEL,'research':research,
        'closed_window':report_window(data['report_summary'],meta['report_summary'],generated,gaps),
        'account_trades':'UNKNOWN','real_account_orders':None,'realized_net':None,
        'account_order_source':'NO_ACCOUNT_ORDER_SOURCE','account_trade_source':'NO_ACCOUNT_TRADE_SOURCE',
        'simulated_forward_source':'NOT_CONNECTED','source_watermarks':meta,'gaps':gaps,
        'coverage_scope':'BOUNDED_ALLOWLISTED_STATE_AND_HEADERS_NOT_FINANCIAL_OR_ALL_HISTORY',
        'natural_queue_receipt':'NOT_VERIFIED','unattended_snapshot_return':'NOT_CONNECTED',
        'valid_resource_governance_and_research':'NOT_VERIFIED','production_execution':False,
        'formal_acceptance':False,'model_or_network_calls':0,'ledger_writes':0}
    result['snapshot_identity']=digest(result)
    require(len(encoded(result))<=65536,'OUTPUT_LIMIT')
    return result


def main():
    """Fixed stdin validate/project ONLY; no file paths, DB, commands or imports."""
    try:
        raw=sys.stdin.buffer.read(1024*1024+1)
        require(len(raw)<=1024*1024,'INPUT_BYTE_LIMIT')
        def unique(pairs):
            out={}
            for key,value in pairs:
                require(key not in out,'DUPLICATE_KEY');out[key]=value
            return out
        value=json.loads(raw,object_pairs_hook=unique)
        require(type(value) is dict and set(value)<= {'request','sources','generated_at','custody_reference'},'CLI_CONTRACT')
        output=project(value['request'],value['sources'],generated_at=value['generated_at'],custody_reference=value.get('custody_reference'))
        sys.stdout.buffer.write(encoded(output));return 0
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
        sys.stdout.write('{"status":"FAILED_CLOSED","reason":"INVALID_READONLY_PROJECTION_INPUT"}\n');return 2


if __name__=='__main__':
    raise SystemExit(main())
