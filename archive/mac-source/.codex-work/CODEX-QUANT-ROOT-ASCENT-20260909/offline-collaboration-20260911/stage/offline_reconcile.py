"""Bounded derivative of existing Hub records. Never dispatches or accepts work."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from publication_contract import MISSION, ContractError, bounded_read, digest, scan

SCHEMA = 'mission-offline-reconciliation/v1'
LIMIT = 8 * 1024 * 1024
SAFE = re.compile(r'[A-Za-z0-9_.:/-]{1,180}\Z')


def stamp(value):
    if not isinstance(value, str):
        return None
    value = value.replace('Z', '+0000')
    if len(value) > 6 and value[-3] == ':' and value[-6] in '+-':
        value = value[:-3] + value[-2:]
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f%z', '%Y-%m-%dT%H:%M:%S%z'):
        try:
            return datetime.strptime(value, fmt).astimezone(timezone.utc)
        except ValueError:
            pass
    return None


def safe(value):
    return value if (isinstance(value, str) and SAFE.fullmatch(value)
                    and not re.search(r'(?i)(gh[pousr]_|github_pat_|sk-|xox[baprs]-|AIza|ya29\.)', value)) else 'UNKNOWN'


def obj(value):
    return value if isinstance(value, dict) else {}


def pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def choose_window(previous, cutoff):
    old = stamp(previous)
    floor = cutoff - timedelta(days=10)
    if old is None:
        return floor, 'INITIAL_LOOKBACK_NOT_OWNER_ABSENCE'
    if old > cutoff:
        raise ContractError('FUTURE_RECONCILIATION_CHECKPOINT')
    if old < floor:
        return floor, 'PARTIAL_ABSENCE_EXCEEDS_TEN_DAYS'
    return old, 'SINCE_LAST_MAC_RECONCILIATION_NOT_OWNER_READ'


def aggregate(rows, since, cutoff, current):
    issues, seen = {}, set()
    counts = {'unique_observations': 0, 'duplicate_rows': 0, 'routine': 0, 'invalid_rows': 0,
              'legacy_recovery_or_positive_not_economic_evidence': 0}
    for raw in rows:
        try:
            e = json.loads(raw, object_pairs_hook=pairs)
            t = stamp(e.get('timestamp'))
            if t is None:
                raise ValueError('TIMESTAMP_REQUIRED')
            if not since <= t <= cutoff:
                continue
            event_id = digest(json.dumps(e,sort_keys=True,separators=(',',':')).encode('utf-8'))
            if event_id in seen:
                counts['duplicate_rows'] += 1
                continue
            seen.add(event_id)
            counts['unique_observations'] += 1
            category, job = safe(e.get('category')), safe(e.get('job_id'))
            family = safe(e.get('event_class') or e.get('severity'))
            if (family in {'NORMAL_WAIT','NORMAL_INTERNAL'} and e.get('reason')=='recovery_to_normal'):
                for item in issues.values():
                    if (item['category']==category and item['job_id']==job and item['family'] in
                            {'ERROR','ATTENTION','TRANSIENT_DISCONNECT'} and item['last_seen']<=t.isoformat()):
                        item.update(status='RECOVERED_BY_EXPLICIT_GATE_TRANSITION',resolution_evidence=event_id)
            if family in {'NORMAL', 'NORMAL_WAIT', 'NORMAL_INTERNAL', 'EMPTY', 'WAIT', 'NONE'}:
                counts['routine'] += 1
                continue
            if family == 'RECOVERY_OR_POSITIVE':
                counts['legacy_recovery_or_positive_not_economic_evidence'] += 1
                continue
            if family == 'RECOVERED':
                for item in issues.values():
                    if item['category'] == category and item['job_id'] == job and item['last_seen'] <= t.isoformat():
                        item.update(status='RECOVERED_BY_EXPLICIT_EVENT', resolution_evidence=event_id)
                continue
            key = category + ':' + job + ':' + family
            item = issues.setdefault(key, {'category': category, 'job_id': job, 'family': family,
                'first_seen': t.isoformat(), 'last_seen': t.isoformat(), 'count': 0,
                'first_evidence': event_id, 'last_evidence': event_id, 'status': 'UNRESOLVED'})
            # Sort-independent first/last; an error after recovery opens the same issue again.
            item['first_seen'] = min(item['first_seen'], t.isoformat())
            if t.isoformat() >= item['last_seen']:
                item.update(last_seen=t.isoformat(), last_evidence=event_id, status='UNRESOLVED',
                            handling=safe(e.get('handling') or e.get('reason')), receiver=safe(e.get('receiver')))
                item.pop('resolution_evidence', None)
            item['count'] += 1
        except (ValueError, TypeError, AttributeError):
            counts['invalid_rows'] += 1
    worker = current.get('worker', {})
    if worker.get('fresh') and worker.get('dispatch_decision') == 'ALLOW':
        for item in issues.values():
            if (item['job_id'] == 'worker-sleep-sentinel' and item['family'] in {'OFFLINE', 'DISCONNECTED', 'WORKER_UNREACHABLE'}
                    and stamp(worker.get('timestamp')) and stamp(worker['timestamp']) >= stamp(item['last_seen'])):
                item.update(status='RECOVERED_BY_FRESH_WORKER_AND_DISPATCH',
                            resolution_evidence=current['worker_source_sha256'])
    return sorted(issues.values(), key=lambda x: (x['category'], x['job_id'], x['family'])), counts


def remote_snapshot(root, previous=None, cutoff=None):
    root = Path(root)
    cutoff = cutoff or datetime.now(timezone.utc)
    since, window_status = choose_window(previous, cutoff)
    gaps, refs = [], []

    def read(rel, maximum=LIMIT):
        try:
            raw = bounded_read(root / rel, maximum)
            refs.append({'path': rel, 'sha256': digest(raw), 'bytes': len(raw), 'scope': 'READ_FILE_BYTES'})
            return json.loads(raw, object_pairs_hook=pairs), digest(raw)
        except (OSError, ValueError, ContractError):
            gaps.append(rel + ':UNAVAILABLE_OR_INVALID')
            return {}, None

    autonomy, _ = read('14_ledgers/autonomy_sleep_wake_state.json')
    nodes, node_sha = read('14_ledgers/latest_node_state.json')
    node = obj(obj(nodes.get('workers')).get('local-01'))
    wt = stamp(node.get('timestamp'))
    dispatch = obj(obj(autonomy.get('worker_dispatch')).get('local-01'))
    decision_time = stamp(dispatch.get('evaluated_at'))
    source_time = stamp(autonomy.get('generated_at'))
    current = {'generated_at': source_time.isoformat() if source_time else None,
        'mode': safe(autonomy.get('mode')), 'worker_source_sha256': node_sha,
        'worker': {'timestamp': wt.isoformat() if wt else None, 'version': safe(node.get('worker_version')),
            'generation': safe(node.get('worker_generation')), 'task': safe(node.get('current_task')),
            'claim': safe(node.get('current_claim_id')), 'fresh': bool(wt and 0 <= (cutoff-wt).total_seconds() <= 180),
            'dispatch_decision': safe(dispatch.get('decision')) if decision_time and 0 <= (cutoff-decision_time).total_seconds() <= 180 else 'STALE_OR_UNKNOWN'},
        'root': {k: safe(obj(autonomy.get('root')).get(k)) for k in ('version', 'revision', 'sha256')},
        'active_tasks': [], 'new_execution_authorized_by_this_reader': False}
    for task in obj(autonomy.get('task_state')).get('tasks', []):
        if isinstance(task, dict):
            current['active_tasks'].append({k: safe(task.get(k)) for k in ('task_id', 'status', 'target_node')})
    journal = '14_ledgers/owner_attention_delivery.jsonl'
    try:
        raw = bounded_read(root/journal, LIMIT)
        refs.append({'path': journal, 'sha256': digest(raw), 'bytes': len(raw), 'scope': 'READ_FILE_BYTES'})
        lines = raw.decode('utf-8').splitlines()
        if raw and not raw.endswith(b'\n'):
            lines = lines[:-1]
            gaps.append('EVENT_JOURNAL_PARTIAL_LAST_LINE')
        # Stable time order is required for explicit recovery/error transitions.
        parsed = []
        for line in lines:
            try:
                t = stamp(json.loads(line, object_pairs_hook=pairs).get('timestamp'))
                if t is None: raise ValueError()
                parsed.append((t, line))
            except (ValueError, AttributeError):
                gaps.append('EVENT_JOURNAL_INVALID_ROW')
        issues, counts = aggregate([line for _, line in sorted(parsed)], since, cutoff, current)
        if parsed and min(t for t, _ in parsed) > since:
            gaps.append('JOURNAL_START_AFTER_REQUESTED_WINDOW_NO_EARLIER_COVERAGE_CLAIM')
    except (OSError, UnicodeError, ContractError):
        issues, counts = [], {'unique_observations': None, 'duplicate_rows': None, 'routine': None, 'invalid_rows': None}
        gaps.append('EVENT_JOURNAL_UNAVAILABLE')
    # Current unresolved observations survive even outside the bounded history window.
    state, state_sha = read('14_ledgers/owner_attention_delivery_state.json')
    for key, value in obj(state.get('observations')).items():
        value = obj(value)
        if not isinstance(key, str) or ':' not in key:
            continue
        category, job = key.split(':',1)
        family = safe(value.get('severity'))
        observed = stamp(value.get('observed_at'))
        if family in {'NORMAL','NORMAL_WAIT','NORMAL_INTERNAL','EMPTY','WAIT','NONE','RECOVERED','RECOVERY_OR_POSITIVE','UNKNOWN'} or not observed or observed>cutoff:
            continue
        if not any(i['category']==category and i['job_id']==job and i['family']==family for i in issues):
            issues.append({'category':safe(category),'job_id':safe(job),'family':family,
                'first_seen':observed.isoformat(),'last_seen':observed.isoformat(),
                'first_seen_scope':'CURRENT_OBSERVATION_NOT_PROVEN_INCIDENT_START',
                'count':None,'status':'CURRENT_UNRESOLVED_REQUIRES_RECONCILIATION',
                'first_evidence':state_sha,'last_evidence':state_sha})
    if len(issues)>200:
        raise ContractError('TOO_MANY_ISSUES_REQUIRES_BOUNDED_REVIEW')
    base = '04_reports/' + MISSION + '/'
    index, _ = read(base+'knowledge/delivery-checkpoint.json',16384)
    approval, approval_sha = {}, None
    refs_for_approval = [e for e in index.get('entries',[]) if isinstance(e,dict) and e.get('role')=='native_approval']
    if index.get('mission')==MISSION and len(refs_for_approval)==1:
        ref=refs_for_approval[0]; path=Path(ref.get('path',''))
        if (not path.is_absolute() and '..' not in path.parts and path.parts
                and path.parts[0].startswith(('approval-','knowledge-closure-'))):
            approval, approval_sha=read(base+str(path),65536)
            if approval_sha!=ref.get('sha256'):
                approval,approval_sha={},None
                gaps.append('CURRENT_APPROVAL_REFERENCE_HASH_MISMATCH')
    else:
        gaps.append('CURRENT_APPROVAL_REFERENCE_UNAVAILABLE')
    if approval.get('status') == 'STOPPED_ON_NATIVE_BLOCK_NO_RETRY':
        approval_state = 'STOPPED_OWNER_PRESENCE_NOT_CONFIRMED'
    else:
        approval_state = 'UNKNOWN_REQUIRES_FRESH_RECONCILIATION'
    current['approval'] = {'status': approval_state, 'receipt_sha256': approval_sha,
                           'auto_start_permitted': False}
    current['research_policy'] = 'NO_NEW_ECONOMIC_ATTEMPT_IN_THIS_CONTINUATION'
    return {'schema': SCHEMA, 'mission': MISSION, 'cutoff': cutoff.isoformat(),
        'since': since.isoformat(), 'window_status': window_status,
        'coverage': 'PARTIAL' if gaps or counts['invalid_rows'] else 'READ_RECORDS_ONLY',
        'gaps': sorted(set(gaps)), 'counts': counts, 'issues': issues, 'current': current,
        'references': refs, 'authority': 'DERIVATIVE_READ_ONLY_NOT_CANONICAL_OR_OWNER_ACK',
        'model_calls': 0, 'task_dispatches': 0}


def validate(snapshot):
    if (not isinstance(snapshot, dict) or snapshot.get('schema') != SCHEMA or snapshot.get('mission') != MISSION
            or not stamp(snapshot.get('cutoff')) or not stamp(snapshot.get('since'))
            or snapshot.get('model_calls') != 0 or snapshot.get('task_dispatches') != 0
            or not isinstance(snapshot.get('issues'), list) or len(snapshot['issues']) > 200):
        raise ContractError('RECONCILIATION_CONTRACT_REJECTED')
    if len(json.dumps(snapshot).encode()) > 60000:
        raise ContractError('RECONCILIATION_SIZE_REJECTED')
    return snapshot


def render(snapshot):
    validate(snapshot)
    c = snapshot['current']
    out = ['\n## Offline Return Reconciliation', '',
        'One read-only summary; received records are not proof the Owner read them.',
        'Window: ' + snapshot['since'] + ' to ' + snapshot['cutoff'],
        'Coverage: ' + snapshot['coverage'] + '; ' + snapshot['window_status'],
        'Hub state: ' + c['mode'],
        'Worker: ' + c['worker']['version'] + '; dispatch: ' + c['worker']['dispatch_decision'],
        'Mature acceptance: ' + c['approval']['status'] + '. Old standards unchanged.',
        'No new economic attempt; no expired-task replay; no model wake.', '',
        'Merged issues (counts are unique recorded observations):']
    for i in snapshot['issues'][:30]:
        out.append('- ' + i['job_id'] + ' / ' + i['family'] + ': ' + i['status'] +
                   '; count=' + str(i['count']) + '; first=' + i['first_seen'] + '; latest=' + i['last_seen'])
    if len(snapshot['issues']) > 30:
        out.append('Further issues remain in the local JSON receipt; not silently discarded.')
    if not snapshot['issues']:
        out.append('- No issue rows in the covered window; this is not all-system clearance.')
    out.extend(['', 'Revalidated plan:',
        '- Hub existing observer retains authorized collection, queue reconciliation and evidence intake.',
        '- Worker execution remains subject to its fresh canonical dispatch/lease gates.',
        '- Hermes mature acceptance and new offline-delta acceptance stay separate; stopped native approval is not retried.',
        '- Automatic exact-session model receiving has not been enabled; no substitute session is started.',
        '- Google unattended publication needs its own current grant receipt; session upload and Mac mirror are separate.',
        '- No notification is sent by this reader; no task or budget authority is created.',
        '', 'Coverage gaps: ' + (', '.join(snapshot['gaps']) or 'none within the read surfaces'), ''])
    rendered = '\n'.join(out).encode('utf-8')
    scan(rendered)
    return rendered
