"""Read-only evolution source monitor; persistence belongs to the existing attention gate.

Daily producer migration is not artifact retirement. Historical rows never become
fresh by touching files or running a legacy narrative generator for its side effects.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import closing
import fcntl
import hashlib
import json
import os
import re
import shlex
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA = 'evolution_report_monitor_v2'
PREFIX = 'EVOLUTION_MONITOR '
JOB_ID = 'a0d694f41de7'
JOB_NAME = 'evolution-sentinel-daily'
KEY = 'evolution:' + JOB_NAME
REPEAT_SECONDS = 48 * 3600
MAX_JSON = 4 * 1024 * 1024
LEDGERS = ('daily_five_dimension_delta.jsonl', 'daily_five_dimension_snapshot.jsonl',
           'profit_evolution_trace.jsonl', 'self_growth_decision.jsonl', 'worker_value_trace.jsonl')
DIMENSIONS = ('经济有效性', '有效研究产能', '自主接续', '可靠性', '证据质量', '学习复用', '成本与简洁')
DIMENSION_SCHEMA = 'operating_dimensions_v1'
# This rollout changes the next natural seal, not the immutable 2026-09-13 report.
MIGRATION_EFFECTIVE_AT = '2026-09-14T06:00:00+08:00'
BJT = ZoneInfo('Asia/Shanghai')


def stamp(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else value
    if not isinstance(t, datetime) or t.tzinfo is None:
        raise ValueError('TIMEZONE_REQUIRED')
    return t.astimezone(timezone.utc)


def iso(value):
    return stamp(value).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False).encode()).hexdigest()


def bounded_bytes(path, limit=MAX_JSON):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('SIZE_LIMIT')
    return raw


def json_file(path):
    return json.loads(bounded_bytes(path))


def window_end(now):
    local = stamp(now).astimezone(BJT)
    end = local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local < end:
        end -= timedelta(days=1)
    return end.astimezone(timezone.utc)


def issue(code, subject, severity='ERROR'):
    return {'code': code, 'subject': subject, 'severity': severity}


def legacy_observation(root, name, now):
    """Bounded last-row read, explicitly not a whole-ledger audit or freshness proof."""
    path = Path(root) / '14_ledgers' / name
    row = {'path': str(path), 'role': 'HISTORICAL_DEPENDENCY_UNTIL_MIGRATION_PROVEN'}
    try:
        with path.open('rb') as stream:
            st = os.fstat(stream.fileno())
            offset = max(0, st.st_size - 65536)
            stream.seek(offset)
            raw = stream.read(65536)
        lines = raw.splitlines()
        if offset and len(lines) == 1:
            raise ValueError('LAST_ROW_EXCEEDS_LIMIT')
        last = json.loads(lines[-1]) if lines else {}
        if not isinstance(last, dict):
            raise ValueError('INVALID_ROW_TYPE')
        if not last.get('date') and last.get('event'):
            row.update(size=st.st_size, status='NON_DAILY_EVENT_LAST_ROW', event=last['event'],
                       generated_at=last.get('generated_at') or last.get('timestamp'),
                       tail_sha256=hashlib.sha256(raw).hexdigest(), hash_scope='BOUNDED_TAIL_NOT_FULL_FILE')
            return row
        if not last.get('date'):
            raise ValueError('NO_DAILY_ROW_DATE')
        date = datetime.strptime(last['date'], '%Y-%m-%d').date()
        if last.get('business_timezone') not in (None, 'Asia/Shanghai'):
            raise ValueError('UNSUPPORTED_BUSINESS_TIMEZONE')
        row.update(size=st.st_size, mtime_ns=st.st_mtime_ns,
                   tail_sha256=hashlib.sha256(raw).hexdigest(), hash_scope='BOUNDED_TAIL_NOT_FULL_FILE',
                   date=last['date'], generated_at=last.get('generated_at'),
                   status='HISTORICAL' if date < window_end(now).astimezone(BJT).date() else 'DATED_ROW')
        if date > stamp(now).astimezone(BJT).date():
            row['status'] = 'FUTURE_DATED_ROW'
    except FileNotFoundError:
        row['status'] = 'MISSING_NOT_RETIREMENT_PROOF'
    except PermissionError:
        row['status'] = 'ACCESS_DENIED'
    except (OSError, ValueError, TypeError, IndexError):
        row['status'] = 'INVALID_OR_UNREADABLE'
    return row


def producer_path(root):
    """Prove the known migration edge, not absence of all possible operator paths."""
    root = Path(root)
    files = [root/'10_scripts/daily_report.sh', root/'10_scripts/daily_report_v6.py']
    out = {'scope': 'CURRENT_DAILY_WRAPPER_AND_PYTHON_MAIN', 'files': []}
    try:
        raw = [bounded_bytes(p) for p in files]
        out['files'] = [{'path': str(p), 'sha256': hashlib.sha256(b).hexdigest()}
                        for p, b in zip(files, raw)]
        commands = shlex.split(raw[0].decode(), comments=True)
        tree = ast.parse(raw[1].decode())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        imported = any(isinstance(n, ast.ImportFrom) and n.module == 'operating_report' and
                       any(a.name == 'main' and a.asname == 'operating_main' for a in n.names)
                       for n in main.body)
        returned = any(isinstance(n, ast.Return) and isinstance(n.value, ast.Call) and
                       isinstance(n.value.func, ast.Name) and n.value.func.id == 'operating_main'
                       for n in main.body)
        legacy_called = any('daily_evolution_organ' in t or 'daily_report_v5_drilldown' in t for t in commands)
        selected = any('10_scripts/daily_report_v6.py' in t for t in commands)
        out['status'] = ('CURRENT_DAILY_PATH_MIGRATED' if selected and imported and returned and not legacy_called
                         else 'MIGRATION_PATH_NOT_PROVEN')
    except (OSError, ValueError, SyntaxError, StopIteration):
        out['status'] = 'MIGRATION_PATH_UNKNOWN'
    return out


def coverage_identity(report):
    """Bind known gap identities; incomplete enumeration keeps the old reminder."""
    try:
        canonical = report['source_watermarks']['canonical']
        period = report['seven_dimensions']['retrospective']['1d']
        # The producer exposes only a count for unlinked result commits. Without
        # their identities, scope_complete=False cannot prove an unchanged set.
        if canonical['status'] != 'READ' or canonical.get('scope_complete') is not True:
            return None
        origin = stamp(canonical['first_commit_at'])
        starts = stamp(report['window']['start'])
        complete = origin <= starts
        if period.get('coverage_complete') is not complete:
            return None
        gaps = report['gaps']
        if not isinstance(gaps, list):
            return None
        keys, task_count = set(), 0
        for gap in gaps:
            if not isinstance(gap, dict):
                return None
            if set(gap) == {'source', 'reason'}:
                kind, identity = 'source', gap['source']
            elif ({'task_id', 'reason', 'received_at', 'committed_at'} <= set(gap) and
                  set(gap) <= {'task_id', 'reason', 'received_at', 'committed_at', 'commit_seq'}):
                kind, identity = 'task', gap['task_id']
                task_count += 1
            else:
                return None
            reason = gap['reason']
            if (not isinstance(identity, str) or not identity or identity == 'UNKNOWN' or
                    not isinstance(reason, str) or reason == 'UNKNOWN' or
                    re.fullmatch(r'[A-Z][A-Z0-9_]*', reason) is None):
                return None
            keys.add((kind, identity, reason))
        # Check enumeration, but do not make counters or timestamps identities.
        count = period.get('event_gap_count')
        if type(count) is not int or count != task_count or count < 0:
            return None
        if period.get('economic_coverage_complete') is not (complete and count == 0):
            return None
        if not complete:
            keys.add(('source', 'canonical', 'FIRST_COMMIT_AFTER_WINDOW_START', iso(origin)))
        return digest(sorted(keys)) if keys else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def evaluate(root, now, *, report_reader=None, migration_effective_at=None):
    """No filesystem writes, no legacy producer invocation, no data/QQ/model requests."""
    root, now = Path(root), stamp(now)
    end = window_end(now)
    effective = stamp(migration_effective_at or MIGRATION_EFFECTIVE_AT)
    pending = end < effective
    rid = f'qf-daily-{end.astimezone(BJT):%Y%m%d}-bj0600'
    result = {'schema_version': SCHEMA, 'observed_at': iso(now), 'report_id': rid,
              'expected_window_end': iso(end), 'issues': [], 'knowledge_gaps': [],
              'legacy_ledgers': [legacy_observation(root, n, now) for n in LEDGERS],
              'producer': producer_path(root), 'report': None,
              'migration_effective_window_end': iso(effective),
              'migration_pending': pending,
              'owner': 'cloud-hub-01 / existing operating report and evidence consumers',
              'automatic_action': 'NEXT_EXISTING_DAILY_SEAL_AND_EVOLUTION_RECHECK',
              'native_delivery_claim': 'NOT_CONFIRMED_BY_MONITOR', 'economic_effect': 'NONE'}
    try:
        jobs = json_file(root/'09_configs/hermes/cron/jobs.json')['jobs']
        matched = [j for j in jobs if j.get('id') == JOB_ID]
        if (len(matched) != 1 or not matched[0].get('enabled') or not matched[0].get('no_agent') or
                matched[0].get('script') != 'evolution_sentinel.sh' or
                matched[0].get('schedule', {}).get('expr') != '0 9,21 * * *' or
                Path(matched[0].get('workdir', '')) != root):
            raise ValueError('CONSUMER_NOT_ACTIVE')
        job = matched[0]
        result['consumer'] = {k: job.get(k) for k in ('id', 'name', 'enabled', 'script', 'workdir', 'schedule', 'next_run_at', 'last_run_at')}
    except (OSError, ValueError, KeyError, TypeError):
        result['consumer'] = {'id': JOB_ID, 'status': 'UNKNOWN_OR_INACTIVE'}
        result['issues'].append(issue('EXISTING_RECHECK_CONSUMER_UNAVAILABLE', JOB_ID))
    if result['producer']['status'] != 'CURRENT_DAILY_PATH_MIGRATED':
        result['issues'].append(issue('PRODUCER_MIGRATION_PATH_UNPROVEN', 'daily_report.sh'))
    try:
        if report_reader is None:
            from operating_report import read_ready
            report_reader = read_ready
        folder = root/'04_reports/operating_daily'/rid
        pointer = json_file(folder/'current.json')
        paths = [folder/'current.json', folder/'seal.json']
        for kind in ('json', 'md'):
            relative = pointer[kind]['path']
            if not re.fullmatch(r'revisions/[0-9]+\.'+kind, relative):
                raise ValueError('REPORT_PATH_SCOPE_INVALID')
            paths.append(folder/relative)
        for path in paths:
            if any(p.is_symlink() for p in (path, *path.parents) if p == root or root in p.parents) or path.stat().st_size > MAX_JSON:
                raise ValueError('REPORT_SYMLINK_OR_SIZE_LIMIT')
        ready = report_reader(folder, end)
        if not ready:
            raise ValueError('REPORT_PAIR_NOT_READY')
        report, _, pointer = ready
        expected_start = end - timedelta(days=1)
        if (report.get('report_id') != rid or stamp(report['window']['end']) != end or
                stamp(report['window']['start']) != expected_start or
                not end <= stamp(report['as_of']) <= stamp(report['generated_at']) <= now + timedelta(seconds=60)):
            raise ValueError('REPORT_TIME_OR_IDENTITY_INVALID')
        result['report'] = {'path': str(folder/'current.json'), 'revision': report.get('revision'),
                            'source_identity': report.get('source_identity'), 'window': report['window'],
                            'json_sha256': pointer['json']['sha256'], 'md_sha256': pointer['md']['sha256'],
                            'generated_at': report['generated_at'], 'status': report.get('status')}
        extension = report.get('seven_dimensions')
        dimensions = extension.get('dimensions') if isinstance(extension, dict) else None
        if pending:
            result['knowledge_gaps'].append('NEW_DUTY_CONTRACT_STARTS_AT_NEXT_NATURAL_SEAL; OLD_SEAL_UNCHANGED')
        elif (not isinstance(dimensions, list) or len(dimensions) != len(DIMENSIONS) or
                extension.get('schema') != DIMENSION_SCHEMA or
                any(not isinstance(d, dict) for d in dimensions) or
                {d.get('name') for d in dimensions} != set(DIMENSIONS)):
            result['issues'].append(issue('OPERATING_DUTY_MIGRATION_INCOMPLETE', 'seven_dimensions'))
        else:
            from reporting_dimensions import GROUPS, NAMES, VERSION
            if tuple(NAMES) != DIMENSIONS or VERSION != DIMENSION_SCHEMA:
                raise ValueError('REPORT_DUTY_CONTRACT_INCOMPATIBLE')
            expected_metrics = dict(zip(NAMES, GROUPS))
            for dim in dimensions:
                if (not isinstance(dim.get('metrics'), dict) or not dim['metrics'] or
                        not set(expected_metrics[dim['name']]).issubset(dim['metrics']) or
                        any(not isinstance(m, dict) or 'value' not in m or
                            (m['value'] is None and not m.get('reason')) for m in dim['metrics'].values()) or
                        dim.get('window') != report['window'] or
                        stamp(dim.get('as_of')) != stamp(report['as_of']) or
                        dim.get('source_identity') != report.get('source_identity')):
                    result['issues'].append(issue('OPERATING_DUTY_INVALID', dim['name']))
            # Explicit unknown measurements are not fabricated zeros or producer failure.
            result['knowledge_gaps'] = report.get('gaps', [])
        canonical = report.get('source_watermarks', {}).get('canonical', {})
        if canonical.get('status') != 'READ':
            result['issues'].append(issue('REPORT_CANONICAL_SOURCE_UNAVAILABLE', 'canonical_report'))
        else:
            try:
                source_at = stamp(canonical.get('source_observed_at'))
                if not end <= source_at <= stamp(report['generated_at']) + timedelta(seconds=60):
                    raise ValueError('SOURCE_NOT_OBSERVED_FOR_THIS_SEAL')
                result['report']['source_observation_age_seconds'] = (now-source_at).total_seconds()
            except (ValueError, TypeError):
                result['issues'].append(issue('REPORT_SOURCE_OBSERVATION_STALE_OR_UNKNOWN', 'canonical_report'))
            if not pending and (not isinstance(extension, dict) or
                    extension.get('retrospective', {}).get('1d', {}).get('coverage_complete') is not True):
                result['issues'].append(issue('REPORT_SOURCE_COVERAGE_INCOMPLETE', 'canonical_report', 'ATTENTION'))
            elif not pending and extension.get('retrospective', {}).get('1d', {}).get('economic_coverage_complete') is not True:
                result['issues'].append(issue('REPORT_ECONOMIC_SOURCE_COVERAGE_INCOMPLETE', 'canonical_report', 'ATTENTION'))
            result['coverage_identity'] = coverage_identity(report)
    except (OSError, ValueError, KeyError, TypeError, ImportError):
        code = 'REPORT_PUBLICATION_PENDING' if now < end + timedelta(minutes=10) else 'REPORT_PUBLICATION_MISSING_OR_INVALID'
        result['issues'].append(issue(code, 'operating_daily', 'ATTENTION' if code.endswith('PENDING') else 'ERROR'))
    migrated = not pending and result['report'] is not None and result['producer']['status'] == 'CURRENT_DAILY_PATH_MIGRATED' and not any(
        i['code'] in ('OPERATING_DUTY_MIGRATION_INCOMPLETE', 'OPERATING_DUTY_INVALID') for i in result['issues'])
    for legacy in result['legacy_ledgers']:
        if migrated:
            legacy['role'] = 'HISTORICAL_INPUT_NOT_SENTINEL_DAILY_LIVENESS; OTHER_CONSUMERS_RETAINED'
        if legacy['status'] in ('MISSING_NOT_RETIREMENT_PROOF', 'ACCESS_DENIED', 'INVALID_OR_UNREADABLE', 'FUTURE_DATED_ROW'):
            result['issues'].append(issue('LEGACY_AUDIT_SOURCE_UNAVAILABLE_OR_INVALID', Path(legacy['path']).name))
    result['migration_status'] = ('PENDING_NEXT_NATURAL_SEAL' if pending else
                                  'DUTIES_REPRESENTED_BY_CURRENT_REPORT' if migrated else 'NOT_PROVEN')
    result['issues'].sort(key=lambda i: (i['subject'], i['code'], i['severity']))
    result['status'] = 'ERROR' if any(i['severity'] == 'ERROR' for i in result['issues']) else 'ATTENTION' if result['issues'] else 'NORMAL_INTERNAL'
    result['operating_production'] = operating_production_view(
        report if result['report'] is not None else None, result)
    return result


def operating_production_view(report, monitor):
    """Same validated report, not a second source reader or inferred drought clock."""
    view = {'schema': 'operating_production_consumer_v1', 'status': 'SOURCE_OR_COVERAGE_UNKNOWN',
            'report_id': monitor['report_id'], 'report': monitor['report'],
            'observed_at': monitor['observed_at'], 'window': None, 'metrics': {},
            'authority': 'SCOPED_DEVELOPMENT_OBSERVATION_NOT_ECONOMIC_ACCEPTANCE',
            'fee_positive_drought_days': None,
            'drought_reason': 'LEGACY_PROMOTION_SNAPSHOT_IS_NOT_CONTINUOUS_ECONOMIC_EVIDENCE',
            'consumer': 'evolution_sentinel',
            'next_action': 'EXISTING_REPORT_PRODUCER_AND_GOVERNANCE_RECHECK',
            'next_report_window_end': iso(window_end(stamp(monitor['observed_at'])) + timedelta(days=1))}
    source_issues = [i for i in monitor['issues'] if i['subject'] in ('canonical_report', 'operating_daily')]
    if source_issues:
        view['reason'] = ','.join(i['code'] for i in source_issues)
    elif monitor['migration_pending']:
        view.update(status='PENDING_NEXT_NATURAL_SEAL', reason='OLD_SEAL_NOT_SUBJECT_TO_NEW_DUTY_CONTRACT')
    elif monitor['migration_status'] != 'DUTIES_REPRESENTED_BY_CURRENT_REPORT' or report is None:
        view['reason'] = 'REPORT_DUTY_CONTRACT_NOT_PROVEN'
    else:
        period = report['seven_dimensions']['retrospective'].get('1d', {})
        metrics = period.get('metrics', {})
        names = ('development_evaluable', 'development_positive', 'development_negative',
                 'development_zero_trade', 'development_zero_net')
        values = {k: metrics.get(k, {}).get('value') for k in names}
        view.update(window=report['window'], source_scope=period.get('source_scope'), metrics=values)
        valid = (period.get('coverage_complete') is True and period.get('economic_coverage_complete') is True
                 and period.get('window') == report['window'] and period.get('as_of') == report['as_of']
                 and period.get('source_identity') == report['source_identity']
                 and all(type(n) is int and n >= 0 for n in values.values())
                 and values['development_evaluable'] == sum(values[k] for k in names[1:]))
        if not valid:
            view['reason'] = 'SCOPED_RESULT_METRICS_OR_COVERAGE_NOT_PROVEN'
        elif values['development_evaluable'] == 0:
            view.update(status='NO_EVALUABLE_DEVELOPMENT_RESULT_IN_WINDOW',
                        reason='ZERO_SCOPED_RESULTS_NOT_GLOBAL_DROUGHT_OR_HEALTHY_NO_WORK')
        else:
            view.update(status='DEVELOPMENT_RESULTS_OBSERVED',
                        reason='BOUND_REPORT_WINDOW_ONLY_NOT_CURRENT_PROFIT_OR_SUSTAINED_PRODUCTION')
    # Report revisions and semantic changes are material receipt identities;
    # observation clocks alone do not create new consumption or economic evidence.
    view['observation_id'] = digest({k: v for k, v in view.items() if k not in ('observed_at', 'report')}
                                     | {'report_identity': {k: (monitor['report'] or {}).get(k)
                                         for k in ('json_sha256', 'md_sha256', 'source_identity')}})
    return view


def current_execution(root, now):
    """Native claim binding. Environment alone is never a send/receipt assertion."""
    candidate = os.environ.get('_HERMES_CRON_EXTERNAL_WORKER', '')
    try:
        path = Path(root)/'09_configs/hermes/cron/executions.db'
        ancestors = {}
        pid = os.getpid()
        for _ in range(8):
            # starttime is kernel field 22, comparable with native process_started_at.
            value = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
            ancestors[pid] = int(value[19])
            pid = int(value[1])
            if pid <= 1:
                break
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.2)) as conn:
            conn.execute('PRAGMA query_only=ON')
            rows = conn.execute("SELECT id,pid,process_started_at,started_at FROM executions WHERE job_id=? AND status IN ('claimed','running') LIMIT 21", (JOB_ID,)).fetchall()
        matches = [r[0] for r in rows if ancestors.get(r[1]) == r[2] and r[2] is not None and r[3]
                   and 0 <= (stamp(now)-stamp(r[3])).total_seconds() < 900]
        if len(matches) == 1 and len(rows) < 21 and (not candidate or candidate == matches[0]):
            return matches[0]
    except (OSError, sqlite3.Error, ValueError, TypeError):
        pass
    return None


def delivery_status(root, previous):
    execution = previous.get('native_execution_id')
    if not execution:
        return 'UNKNOWN_NO_NATIVE_EXECUTION_BINDING'
    try:
        path = Path(root)/'09_configs/hermes/cron/deliveries.db'
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.2)) as conn:
            conn.execute('PRAGMA query_only=ON')
            row = conn.execute('SELECT status FROM deliveries WHERE execution_id=?', (execution,)).fetchone()
            if not row:
                row = conn.execute('SELECT terminal_status FROM delivery_tombstones WHERE execution_id=?', (execution,)).fetchone()
        return str(row[0]).upper() if row else 'UNKNOWN_NO_DELIVERY_RECORD'
    except (OSError, sqlite3.Error):
        return 'UNKNOWN_NATIVE_STORE'


def transition(previous, payload, now, native_status):
    """Stable identity excludes date/counter/source-byte churn, not material failures."""
    issues = sorted({(i['subject'],i['code'],i['severity']):i for i in payload['issues']}.values(),
                    key=lambda i: (i['subject'], i['code'], i['severity']))
    was = previous.get('issues', [])
    if payload.get('migration_pending') and not issues:
        # Do not turn a deferred contract into a false recovery; retain the prior
        # episode until the first eligible natural report has actually been checked.
        return {'issues': was, 'fingerprint': previous.get('fingerprint', digest(was)),
                'emit': False, 'reason': 'migration_pending_no_recovery_claim',
                'episode': previous.get('episode', 0),
                'notification_sequence': previous.get('notification_sequence', 0),
                'notification_id': previous.get('notification_id')}
    fingerprint = digest(issues)
    same = previous.get('fingerprint') == fingerprint
    emit, reason = False, 'unchanged_issue' if issues else 'normal_check'
    if not previous or 'issues' not in previous:
        emit, reason = bool(issues), 'first_attention' if issues else 'normal_initial_check'
    elif was and not issues:
        emit, reason = True, 'recovery_to_normal'
    elif issues and not same:
        emit, reason = True, 'recurrence' if not was else 'material_issue_changed'
    elif issues and same:
        elapsed = (stamp(now)-stamp(previous.get('last_emitted_at', now))).total_seconds()
        if elapsed >= REPEAT_SECONDS:
            if native_status == 'DELIVERED':
                # A coarse issue code cannot prove the same actual gap set.
                coverage_only = all(i['subject'] == 'canonical_report' and
                                    i['severity'] == 'ATTENTION' and i['code'] in (
                                        'REPORT_SOURCE_COVERAGE_INCOMPLETE',
                                        'REPORT_ECONOMIC_SOURCE_COVERAGE_INCOMPLETE')
                                    for i in issues)
                identity = payload.get('coverage_identity')
                if (coverage_only and isinstance(identity, str) and
                        re.fullmatch(r'[0-9a-f]{64}', identity) and
                        identity == previous.get('last_emitted_coverage_identity')):
                    reason = 'unchanged_coverage_internal'
                else:
                    emit, reason = True, 'persistent_issue_reminder'
            else:
                reason = 'unconfirmed_delivery_no_blind_repeat'
    episode = int(previous.get('episode', 0)) + int(bool(issues) and (not previous or not was))
    sequence = int(previous.get('notification_sequence', 0)) + int(emit)
    notification_id = digest({'key': KEY, 'episode': episode, 'sequence': sequence, 'issues': issues}) if emit else previous.get('notification_id')
    return {'issues': issues, 'fingerprint': fingerprint, 'emit': emit, 'reason': reason,
            'episode': episode, 'notification_sequence': sequence, 'notification_id': notification_id}


def should_deliver(payload, gate, decision):
    """Use the existing lock, state, ledger and native queue; never send or ACK here."""
    if payload.get('schema_version') != SCHEMA or not isinstance(payload.get('issues'), list):
        raise ValueError('EVOLUTION_CONTRACT_INVALID')
    for row in payload['issues']:
        if set(row) != {'code', 'subject', 'severity'} or row['severity'] not in ('ERROR', 'ATTENTION') or not all(isinstance(v, str) and v for v in row.values()):
            raise ValueError('EVOLUTION_ISSUE_INVALID')
    now = gate.now_iso()
    if not -60 <= (stamp(now)-stamp(payload['observed_at'])).total_seconds() <= 1200:
        raise ValueError('EVOLUTION_OBSERVATION_STALE')
    gate.LOCK.parent.mkdir(parents=True, exist_ok=True)
    with gate.LOCK.open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json_file(gate.STATE) if gate.STATE.exists() else {}
        if not isinstance(state, dict) or not isinstance(state.get('observations', {}), dict):
            raise ValueError('ATTENTION_STATE_INVALID')
        observations = state.setdefault('observations', {})
        previous = observations.get(KEY) or {}
        native = delivery_status(gate.ROOT, previous)
        step = transition(previous, payload, now, native)
        level = 'ERROR' if any(i['severity'] == 'ERROR' for i in step['issues']) else 'ATTENTION' if step['issues'] else 'NORMAL_INTERNAL'
        current_id = current_execution(gate.ROOT, now) if step['emit'] else previous.get('native_execution_id')
        row = {'schema_version': 'v10_ed1_owner_attention_delivery_v1',
               'event': 'owner_attention_delivery_decision', 'timestamp': now,
               'job_id': JOB_NAME, 'category': 'evolution', 'severity': level,
               'content_sha256': digest(payload), 'normalized_fingerprint': step['fingerprint'],
               'action': 'DELIVER' if step['emit'] else 'SUPPRESS', 'reason': step['reason'],
               'event_class': level, 'receiver': 'owner_attention_gate:evolution-sentinel-daily',
               'handling': step['reason'], 'owner_action_required': False,
               'monitoring_preserved': True, 'observation_count': previous.get('observation_count', 0)+1,
               'suppressed_count': previous.get('suppressed_count', 0)+int(not step['emit']),
               'notification_id': step['notification_id'], 'native_execution_id': current_id,
               'prior_native_delivery_status': native, 'confirmed_sent_receipt': False,
               'monitor': payload, 'automatic_action': payload.get('automatic_action'),
               'consumer': payload.get('consumer'), 'issues': step['issues']}
        next_state = {**previous, **{k: step[k] for k in ('issues', 'fingerprint', 'episode', 'notification_sequence', 'notification_id')},
                      'severity': level, 'observed_at': now, 'last_decision': row['action'],
                      'observation_count': row['observation_count'], 'suppressed_count': row['suppressed_count'],
                      'last_emitted_at': now if step['emit'] else previous.get('last_emitted_at'),
                      'last_emitted_coverage_identity': payload.get('coverage_identity') if step['emit'] else previous.get('last_emitted_coverage_identity'),
                      'native_execution_id': current_id, 'last_native_delivery_status': native}
        observations[KEY] = next_state
        state['updated_at'] = now
        # Persist intent before stdout can leave this process. Crash/partial audit
        # remains unknown and visible via native failure; it never re-emits blindly.
        gate._atomic_state(state)
        gate._append(row)
        decision.update(row)
        return step['emit']


def message(payload, decision):
    issues = payload['issues']
    head = '进化检查已恢复：当前日报职责及完整性可验证。' if not issues else '进化检查仍有待处理项：'
    lines = [head]
    if issues:
        lines.extend(f"- {i['subject']}: {i['code']}" for i in issues[:10])
    lines += ['历史五账本未改写；文件日期不再冒充当前生产者状态。',
              '归口：Hub 现有日报/证据消费者；下一次按既有 evolution-sentinel 计划重新核验。',
              '问题不阻塞不依赖它的研究；本通知不代表自动修复或独立验收。',
              f"处理：{decision['reason']}；报告 {payload['report_id']}。",
              f"evolution_notification_id={decision['notification_id']}"]
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default=os.environ.get('QF_ROOT', '/opt/quant-fabric'))
    parser.add_argument('--inspect', action='store_true', help='read only; no gate/state/notification')
    args = parser.parse_args(argv)
    try:
        payload = evaluate(args.root, datetime.now(timezone.utc))
        if args.inspect:
            print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
            return 0
        import owner_attention_gate as gate
        if Path(gate.ROOT).resolve() != Path(args.root).resolve():
            raise ValueError('ROOT_BINDING_MISMATCH')
        decision = {}
        if gate.should_deliver(JOB_NAME, PREFIX+json.dumps(payload, ensure_ascii=False), 'evolution', decision=decision):
            if decision.get('reason') == 'audit_failed':
                raise ValueError('ATTENTION_AUDIT_FAILED')
            print(message(payload, decision))
        return 0
    except Exception as exc:
        # Nonzero status is consumed by the existing Hermes incident lane.
        print('EVOLUTION_MONITOR_FAILED '+type(exc).__name__+'; no ledger repair or delivery success claimed.', file=sys.stderr)
        return 3


if __name__ == '__main__':
    raise SystemExit(main())
