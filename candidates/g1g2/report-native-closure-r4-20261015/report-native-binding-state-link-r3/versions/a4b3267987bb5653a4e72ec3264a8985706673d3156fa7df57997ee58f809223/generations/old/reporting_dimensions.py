"""Seven-dimensional read-only report extension; no new ledger or scheduler.

Counts are scoped observations, not independent mechanism or economic promotions.
Historical clocks are never synthesized from file mtime or report generation time.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

from reporting_snapshot import stamp, iso, digest, UNKNOWN, window_for

VERSION = 'operating_dimensions_v1'
DAY = timedelta(days=1)
NAMES = ('经济有效性', '有效研究产能', '自主接续', '可靠性', '证据质量', '学习复用', '成本与简洁')


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except InvalidOperation:
        return None


def when(value):
    try:
        return stamp(value)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def lifecycle_records(rows):
    """Retain arrival clocks and the existing authorization selection, not payloads."""
    return [{k: r.get(k) for k in ('task_id', 'task_type', 'status', 'timestamp',
        'claimed_at', 'running_at', 'completed_at', 'committed_at', 'commit_seq',
        'claim_id', 'result_id', 'payload_sha256', 'research_program_id')}
        for r in rows if r['ledger'] == 'tasks.jsonl']


def read_frozen_capacity(root, observed):
    """Optional hash-bound source-record extension, never a control or acceptance gate."""
    from mission_live_facts import MISSION, strict_pairs
    root = Path(root).resolve()
    base = root/'04_reports'/MISSION
    source = {'status': UNKNOWN, 'scope': 'BATCH_NET', 'source_observed_at': iso(observed)}
    cache = {}

    def read(path, limit=262144):
        if path.resolve() != path or not path.is_file():
            raise ValueError('CAPACITY_REFERENCE_PATH')
        with path.open('rb') as stream:
            raw = stream.read(limit+1)
        if len(raw)>limit:
            raise ValueError('CAPACITY_REFERENCE_LIMIT')
        return raw

    def parse(raw):
        return json.loads(raw, object_pairs_hook=strict_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError('NONFINITE_JSON')))

    def referenced(ref):
        if not isinstance(ref, dict) or set(ref) != {'path','sha256'}:
            raise ValueError('CAPACITY_REFERENCE_SHAPE')
        rel=Path(ref['path'])
        if (rel.is_absolute() or '..' in rel.parts or not rel.parts or rel.parts[0]!='04_reports'
                or not re.fullmatch('[0-9a-f]{64}', str(ref['sha256']))):
            raise ValueError('CAPACITY_REFERENCE_SCOPE')
        key=(str(rel),ref['sha256'])
        if key not in cache:
            if len(cache)>=8: raise ValueError('CAPACITY_REFERENCE_COUNT')
            raw=read(root/rel)
            if hashlib.sha256(raw).hexdigest()!=ref['sha256']:raise ValueError('CAPACITY_BAD_HASH')
            cache[key]=parse(raw)
        return cache[key]

    try:
        index_raw=read(base/'knowledge/delivery-checkpoint.json',16384)
        index=parse(index_raw)
        if index.get('schema')!='mission-knowledge-index/v1' or index.get('mission')!=MISSION:
            raise ValueError('CAPACITY_INDEX_IDENTITY')
        entries=index['entries']
        if not isinstance(entries,list) or len(entries)>8:raise ValueError('CAPACITY_INDEX_LIMIT')
        records=[r for r in entries if r.get('role')=='source_record']
        if len(records)!=1:raise ValueError('CAPACITY_SOURCE_RECORD_AMBIGUOUS')
        row=records[0];rel=Path(row['path'])
        if rel.is_absolute() or '..' in rel.parts or not rel.parts[0].startswith('knowledge-closure-'):
            raise ValueError('CAPACITY_SOURCE_RECORD_PATH')
        source_ref={'path':str((base/rel).relative_to(root)),'sha256':row['sha256']}
        record=referenced(source_ref)
        source.update(index_sha256=hashlib.sha256(index_raw).hexdigest(),source_record=source_ref)
        spec=record.get('frozen_capacity')
        if spec is None:return None,dict(source,status='ABSENT',reason='NO_TYPED_FROZEN_CAPACITY_REFERENCE')
        if (spec.get('schema')!='frozen_capacity_reference_v1' or spec.get('scope')!='BATCH_NET'
                or not re.fullmatch('[A-Za-z0-9_.-]{1,160}',str(spec.get('batch_id')))):
            raise ValueError('CAPACITY_TYPED_CONTRACT')
        selectors=spec['fields']
        required={'u0','u1','target_bytes','before_at','after_at','device','mount'}
        if set(selectors)!=required:raise ValueError('CAPACITY_FIELDS')
        values={}
        for key,selector in selectors.items():
            if set(selector)!={'source','keys'}:raise ValueError('CAPACITY_SELECTOR_SHAPE')
            keys=selector['keys']
            if not isinstance(keys,list) or not 1<=len(keys)<=8 or any(not isinstance(k,str) or len(k)>80 for k in keys):
                raise ValueError('CAPACITY_SELECTOR_KEYS')
            value=referenced(selector['source'])
            for component in keys:value=value[component]
            values[key]=value
        before,after=when(values['before_at']),when(values['after_at'])
        if before is None or after is None or not before<=after<=stamp(observed):
            raise ValueError('CAPACITY_MEASUREMENT_TIME')
        declared_at=when(record.get('at'))
        if declared_at is None or not after<=declared_at<=stamp(observed):
            raise ValueError('CAPACITY_SOURCE_TIME')
        if any(type(values[k]) is not int for k in ('u0','u1','target_bytes')):
            raise ValueError('CAPACITY_INTEGER_BYTES')
        if not values['u0']>0 or not 0<=values['u1'] or not 0<values['target_bytes']<=values['u0']:
            raise ValueError('CAPACITY_BYTE_RANGE')
        for key in ('device','mount'):
            if not isinstance(values[key],str) or not re.fullmatch(r'/[A-Za-z0-9_./:-]{0,159}',values[key]):
                raise ValueError('CAPACITY_SUBJECT')
        net=values['u0']-values['u1'];shortfall=max(0,values['target_bytes']-net)
        result=dict(values,scope='BATCH_NET',batch_id=spec['batch_id'],net_reduction_bytes=net,
            net_reduction_ratio=str(Decimal(net)/Decimal(values['u0'])),shortfall_bytes=shortfall,
            target_reduction_ratio=str(Decimal(values['target_bytes'])/Decimal(values['u0'])),
            target_status='NOT_MET' if shortfall else 'ARITHMETIC_TARGET_MET_NOT_ACCEPTANCE',
            subject_semantics='SOURCE_DECLARED_SAME_FILESYSTEM_NOT_REPROBED',
            evidence_scope='HASH_BOUND_REPORTED_MEASUREMENTS_NOT_ASSET_PRESERVATION_OR_ACCEPTANCE',
            source_record=source_ref,source_references=[{'path':p,'sha256':s} for p,s in cache],
            is_closed_window_total=False,formal_acceptance=UNKNOWN)
        return result,dict(source,status='READ',source_generated_at=record['at'])
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError) as exc:
        return None,dict(source,reason=str(exc)[:160],error_class=type(exc).__name__)


def collect_auxiliary(root, observed, *, max_bytes=8 * 1024 * 1024, row_limit=12000, clock=None):
    """Bounded projections only. Acceptance artifact bodies and model outputs are not read."""
    root = Path(root)
    clock = clock or (lambda:datetime.now(timezone.utc))
    values, sources = {}, {}
    specs = {
        'capacity': ('14_ledgers/capacity_history_v1.json',
            ('at', 'device', 'total_bytes', 'used_bytes', 'available_bytes', 'free_inodes', 'recovery_floor_bytes')),
        'acceptance_registry': ('14_ledgers/canonical_delivery_registry.jsonl',
            ('event_id', 'event_type', 'recorded_at', 'delivery_id', 'delivery_identity',
             'canonical_accepted', 'canonical_revalidation_required', 'acceptance_evidence_sha256',
             'acceptance_contract_errors', 'source', 'manifest_path', 'reviewed_at', 'acceptance_evidence_path')),
        'model_cost_projection': ('04_reports/model_actual_usage_reconcile_latest.json',
            ('generated_at', 'window_days', 'estimated_cost_usd', 'estimated_cost_cny_derived',
             'cache_read_tokens', 'noncache_input_tokens', 'output_tokens', 'pricing_snapshot_sha256',
             'counter_coverage', 'reconciliation_semantics', 'value_attributed_sessions', 'value_attribution_pending')),
    }
    for name, (rel, fields) in specs.items():
        path = root / rel
        source = {'path': str(path), 'status': UNKNOWN, 'source_observed_at': iso(observed)}
        sources[name] = source
        values[name] = []
        try:
            if path.is_symlink():
                raise ValueError('SYMLINK_NOT_SUPPORTED')
            with path.open('rb') as stream:
                raw = stream.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ValueError('BYTE_LIMIT')
            source.update(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
            parsed = (json.loads(raw).get('samples', []) if name == 'capacity' else [json.loads(raw)]
                      if name == 'model_cost_projection' else [json.loads(line) for line in raw.splitlines() if line.strip()])
            if not isinstance(parsed, list) or len(parsed) > row_limit or any(not isinstance(r, dict) for r in parsed):
                raise ValueError('ROW_LIMIT_OR_SCHEMA')
            values[name] = [{k: r.get(k) for k in fields} for r in parsed]
            times = [when(r.get('at') if name == 'capacity' else r.get('generated_at')
                          if name == 'model_cost_projection' else r.get('recorded_at')) for r in parsed]
            valid = [t for t in times if t is not None]
            source.update(status='READ', row_count=len(parsed), invalid_time_count=len(times)-len(valid),
                successful_read_completed_at=iso(clock()),read_clock='ACTUAL_READER_CLOCK_NOT_EVENT_OR_ARRIVAL',
                first_recorded_at=iso(min(valid)) if valid else UNKNOWN,
                last_recorded_at=iso(max(valid)) if valid else UNKNOWN,
                scope='CURRENT_MOUNT_SAMPLES' if name == 'capacity' else 'CURRENT_ESTIMATE_NOT_BILLED_NOT_CLOSED_WINDOW'
                if name == 'model_cost_projection' else 'REGISTRY_RECORDED_EVENTS_NOT_REVERIFIED_SIGNATURES')
        except (OSError, ValueError, TypeError) as exc:
            values[name] = []
            source.update(reason='MISSING_INVALID_OR_BOUNDED_SOURCE', error_class=type(exc).__name__)
    frozen, sources['frozen_capacity'] = read_frozen_capacity(root, observed)
    sources['frozen_capacity']['successful_read_completed_at']=iso(clock()) if sources['frozen_capacity'].get('status')=='READ' else None
    sources['frozen_capacity']['read_clock']='ACTUAL_READER_CLOCK_NOT_EVENT_OR_ARRIVAL'
    values['frozen_capacity'] = frozen
    return values, sources


def latest_events(events, cutoff):
    latest = {}
    for event in sorted(events, key=lambda e: (e['received_at'], e['commit_seq'])):
        if max(stamp(event['received_at']), stamp(event['committed_at'])) <= cutoff:
            latest[event['event_id']] = event
    return list(latest.values())


def metric(value, *, observed=None, denominator=None, numerator=None, reason=None, unit='count', scope=None):
    return {'value': value, 'observed': observed if observed is not None else value,
        'numerator': numerator, 'denominator': denominator, 'unit': unit,
        'reason': reason, 'scope': scope}


def ratio(numerator, denominator, complete, reason=None):
    return metric(round(numerator / denominator, 6) if complete and denominator else None,
        observed=None, numerator=numerator if complete else None, denominator=denominator if complete else None,
        unit='ratio', reason=reason if not complete else 'NO_ELIGIBLE_DENOMINATOR' if not denominator else None)


def compare(now, previous, preference=None):
    a, b = number(now.get('value')), number(previous.get('value'))
    delta = a-b if a is not None and b is not None else None
    if delta is None or now.get('scope') != previous.get('scope'):
        direction, delta = '不可比', None
    elif delta == 0:
        direction = '无可测变化'
    elif preference is None:
        direction = '不可比'
    else:
        direction = '改善' if (delta > 0) == (preference == 'higher') else '恶化'
    return dict(now, baseline=previous.get('value'), absolute_change=str(delta) if delta is not None else None,
        direction=direction, direction_basis=preference or 'NO_MONOTONIC_VALUE_JUDGMENT')


def period(snapshot, events, start, end, known_at):
    inp = snapshot.get('operating_input', {})
    canonical = snapshot.get('source_watermarks', {}).get('canonical', {})
    readable = canonical.get('status') == 'READ' and canonical.get('scope_complete', True)
    origin = when(canonical.get('first_commit_at'))
    gaps = [g for g in inp.get('all_event_gaps', [])
            if when(g.get('received_at')) is None or
            (start <= stamp(g['received_at']) < end and
             max(stamp(g['received_at']), when(g.get('committed_at')) or stamp(g['received_at'])) <= known_at)]
    complete = readable and origin is not None and origin <= start
    economic_complete = complete and not gaps
    economic_reason = None if economic_complete else 'ECONOMIC_IDENTITIES_OR_PERIOD_COVERAGE_INCOMPLETE'
    reason = None if complete else 'CANONICAL_COVERAGE_NOT_COMPLETE_FOR_THIS_PERIOD'
    scope = snapshot.get('coverage_scope', 'SELECTED_MISSION_SCOPE')
    selected = [e for e in events if start <= stamp(e['event_time']) < end]
    runs = [e for e in selected if e['kind'] == 'research_run']
    valid = [e for e in runs if e.get('economic_level') == 'DEVELOPMENT_ONLY'
             and (e.get('economic') or {}).get('status') == 'VALID'
             and number(e['economic'].get('net_usdt')) is not None
             and type(e['economic'].get('trades')) is int and e['economic']['trades'] >= 0]
    classified = Counter()
    for event in valid:
        cash = event['economic']
        label = ('zero_trade' if cash['trades'] == 0 else
                 'positive' if number(cash['net_usdt']) > 0 else
                 'negative' if number(cash['net_usdt']) < 0 else 'zero_net')
        classified[label] += 1
    metrics = {}
    def count(name, n, *, ok=complete, why=reason):
        metrics[name] = metric(n if ok else None, observed=n, reason=why, scope=scope)
    for label in ('positive', 'negative', 'zero_trade', 'zero_net'):
        count('development_' + label, classified[label], ok=economic_complete, why=economic_reason)
    count('development_evaluable', len(valid), ok=economic_complete, why=economic_reason)
    count('development_indeterminate', len(runs)-len(valid)+len(gaps))
    # Independent trials are not a deployable portfolio. Preserve nets per run instead of adding them.
    nets = [{'event_id': e['event_id'], 'net_usdt': e['economic']['net_usdt'],
             'stress_net_usdt': e['economic'].get('stress_net_usdt'), 'sample_period': e.get('sample_period'),
             'trades': e['economic']['trades'], 'level': 'DEVELOPMENT_ONLY'} for e in valid]
    for name in ('independent_oos_results', 'forward_simulation_results', 'live_profit_usdt'):
        metrics[name] = metric(None, reason='SCOPE_NOT_READ_OR_AUTHORIZED', scope=name)
    paired = inp.get('paired_receipts')
    if paired is not None:
        paired_read = paired.get('schema') == 'paired_report_receipts_v1' and paired.get('source', {}).get('status') == 'READ'
        receipts = [e for e in selected if e['kind'] == 'paired_development_receipt']
        recomputed = [e for e in receipts if e.get('status') == 'COMPLETED'
                      and e.get('economic_level') == 'DEVELOPMENT_ONLY'
                      and e.get('paired_cashflow', {}).get('recomputed') is True]
        paired_scope = 'CURRENT_REGISTERED_PAIRED_PROGRAMS_AUTHENTICATED_RECEIPT_TIME_NOT_ALL_RESEARCH'
        for key, n in [('paired_development_receipts', len(recomputed)),
                       ('paired_failed_receipts', sum(e.get('status') != 'COMPLETED' for e in receipts))]:
            metrics[key] = metric(n if paired_read else None, observed=n,
                reason=None if paired_read else 'PAIRED_RECEIPT_COVERAGE_UNKNOWN', scope=paired_scope)
        metrics['paired_recomputed_receipt_ratio'] = ratio(len(recomputed), len(receipts), paired_read,
                                                         'PAIRED_RECEIPT_COVERAGE_UNKNOWN')
        metrics['paired_recomputed_receipt_ratio']['scope'] = paired_scope
        # Paired arms/stress cases are one development comparison, never portfolio
        # PnL, native broker trades, independent mechanisms, or new OOS evidence.
        nets += [{'event_id': e['event_id'], 'kind': e['kind'], 'identity': e['identity'],
                  'level': 'DEVELOPMENT_ONLY', 'independent_mechanism_increment': False,
                  'paired_cashflow': e['paired_cashflow']} for e in recomputed]
    lifecycle = []
    for row in inp.get('lifecycle', []):
        received, committed = when(row.get('timestamp')), when(row.get('committed_at'))
        if received and committed and max(received, committed) <= known_at:
            lifecycle.append(row)
    first, latest = {}, {}
    for row in sorted(lifecycle, key=lambda r: (r['commit_seq'], r['task_id'])):
        first.setdefault(row['task_id'], row)
        latest[row['task_id']] = row
    admitted = {tid: r for tid, r in first.items() if r.get('status') == 'pending'
                and start <= stamp(r['committed_at']) < end}
    research_ids = {tid for tid, r in latest.items() if r.get('task_type') == 'freqtrade_min_backtest'}
    research_admitted = {tid: row for tid, row in admitted.items() if tid in research_ids}
    count('admission', len(research_admitted))
    count('discovery_admission', sum(r.get('task_type') == 'deepseek_harness_blind_hypothesis' for r in admitted.values()))
    metrics['independent_hypothesis_supply'] = metric(None, reason='HYPOTHESIS_IDENTITY_ADMISSION_DECISION_NOT_IN_THIS_SOURCE')
    claims = {(r['task_id'], r['claim_id']) for r in lifecycle if r.get('task_id') in research_ids and r.get('claim_id')
              and when(r.get('claimed_at')) and start <= stamp(r['claimed_at']) < end}
    count('claimed_attempts', len(claims))
    count('actual_economic_terminations', len(runs), ok=economic_complete, why=economic_reason)
    count('discovery_terminations', sum(e['kind'] == 'discovery_task' for e in selected))
    cohort_done = {e['identity']['task_id'] for e in valid if e['identity']['task_id'] in research_admitted}
    metrics['admission_to_evaluable'] = ratio(len(cohort_done), len(research_admitted), economic_complete, economic_reason)
    metrics['admission_to_evaluable']['scope'] = 'ADMITTED_THIS_WINDOW_AND_FINISHED_THIS_WINDOW_NOT_CROSS_COHORT_FLOW_RATIO'
    wait = []
    for tid, admission in research_admitted.items():
        claim_at = when(latest[tid].get('claimed_at'))
        if claim_at and stamp(admission['committed_at']) <= claim_at < end:
            wait.append((claim_at-stamp(admission['committed_at'])).total_seconds())
    metrics['admission_to_claim_mean_seconds'] = metric(round(sum(wait)/len(wait), 3) if wait else None,
        numerator=sum(wait) if wait else None, denominator=len(wait), unit='seconds',
        reason=None if wait else 'NO_BOUND_CLAIM_COHORT', scope=scope)
    for name, why in {
        'autonomous_continuation_rate': 'ELIGIBLE_TERMINAL_AND_SUCCESSOR_RECEIPT_JOIN_NOT_AVAILABLE',
        'owner_action_count': 'OWNER_ACTION_PURPOSE_LEDGER_NOT_BOUND',
        'successor_wait_seconds': 'SUCCESSOR_EXECUTION_RECEIPT_NOT_BOUND',
        'lessons_adopted_and_regression_verified': 'LESSON_ADOPTION_TO_REGRESSION_RECEIPT_JOIN_NOT_AVAILABLE',
        'recurrence_count': 'STABLE_INCIDENT_FAMILY_TO_REPAIR_RECEIPT_NOT_BOUND',
        'retracted_claim_count': 'FORMAL_CLAIM_RETRACTION_TIMELINE_NOT_BOUND',
        'actual_api_cost_cny': 'ROUTE_ESTIMATES_ARE_NOT_ACTUAL_BILLED_USAGE',
        'compute_cost_cny': 'NO_BOUND_COMPUTE_BILLING',
        'cost_per_evaluable_result_cny': 'COST_SCOPE_AND_RESULT_COHORT_NOT_BOUND',
        'worker_useful_busy_fraction': 'HEARTBEAT_OR_CLAIM_IS_NOT_USEFUL_EXECUTION_DURATION',
        'branch_reclaimed_bytes': 'BRANCH_CUSTODY_RECEIPT_NOT_A_FILESYSTEM_NET_MEASUREMENT',
        'new_defects': 'TASK_FAILURE_IS_NOT_DEDUPED_NEW_DEFECT',
        'recovery_verified': 'SUCCESS_TASK_IS_NOT_RESTORED_BEHAVIOR_PROOF',
        'engineering_net_change': 'DELIVERY_REPAIR_REGRESSION_ACCEPTANCE_RECEIPT_JOIN_NOT_BOUND',
        'publication_lag_seconds': 'DESTINATION_READBACK_RECEIPTS_NOT_BOUND',
    }.items():
        metrics[name] = metric(None, reason=why)
    failure_count = sum(e['kind'] == 'engineering_failure' for e in selected)
    task_events = [e for e in selected if e['kind'] in ('discovery_task', 'readonly_attestation')]
    count('engineering_failures', failure_count)
    if isinstance(metrics.get('engineering_failures'), dict):
        metrics['engineering_failures']['scope_infra_excluded'] = 'HERMES_CRON/INFRA_FAILURES_NOT_INCLUDED'
    count('control_attempts_without_result', sum(e['kind'] == 'control_attempt_without_result' for e in selected))
    count('non_economic_failed_tasks', sum(e.get('status') == 'failed' for e in task_events))
    metrics['non_economic_task_success_rate'] = ratio(sum(e.get('status') == 'completed' for e in task_events), len(task_events), complete, reason)
    metrics['non_economic_task_success_rate']['scope'] = 'TASK_ENVELOPE_ONLY_NOT_GOVERNANCE_OR_BEHAVIOR_ACCEPTANCE'
    metrics['recomputable_cashflow_coverage'] = ratio(sum(bool((e.get('economic') or {}).get('cashflow_sha256') not in (None, UNKNOWN)) for e in valid),len(runs),economic_complete,economic_reason)
    metrics['recomputable_cashflow_coverage']['scope'] = 'CASHFLOW_HASH_PRESENCE_NOT_INDEPENDENT_RECOMPUTATION'
    aux = inp.get('auxiliary', {})
    registry = inp.get('sources', {}).get('acceptance_registry', {})
    records = {r['event_id']: r for r in aux.get('acceptance_registry', []) if r.get('event_id')
               and when(r.get('recorded_at')) and start <= stamp(r['recorded_at']) < end
               and stamp(r['recorded_at']) <= known_at}
    reg_complete = registry.get('status') == 'READ' and when(registry.get('first_recorded_at')) and stamp(registry['first_recorded_at']) <= start
    accepted = [r for r in records.values() if r.get('event_type') == 'CANONICAL_ACCEPTED'
                and r.get('canonical_accepted') is True and not r.get('canonical_revalidation_required')
                and not r.get('acceptance_contract_errors') and r.get('source') == 'signed_hub_acceptance_v3'
                and isinstance(r.get('acceptance_evidence_sha256'), str) and len(r['acceptance_evidence_sha256']) == 64]
    metrics['registry_recorded_acceptance'] = metric(len({(r['delivery_identity'],r['acceptance_evidence_sha256']) for r in accepted}) if reg_complete else None,
        observed=len(accepted), scope='REGISTRY_CONSUMPTION_TIME_NOT_ACCEPTOR_EXECUTION_TIME_NOT_NEW_SIGNATURE_VERIFICATION',
        reason=None if reg_complete else 'REGISTRY_PERIOD_COVERAGE_INCOMPLETE')
    metrics['acceptor_execution_count'] = metric(None, reason='REGISTRY_DISCOVERY_NOTIFICATION_OR_CHECK_REPORT_IS_NOT_SIGNED_BEHAVIORAL_ACCEPTANCE')
    return {'window': {'start': iso(start), 'end': iso(end), 'interval': '[start,end)', 'timezone': 'Asia/Shanghai'},
        'as_of': iso(known_at), 'coverage_complete': complete, 'economic_coverage_complete': economic_complete,
        'source_scope': scope, 'source_identity': snapshot['source_identity'], 'event_gap_count': len(gaps),
        'first_canonical_commit_at': canonical.get('first_commit_at', UNKNOWN),
        'observed_event_count': len(selected), 'economic_results': nets, 'metrics': metrics}


GROUPS = (
    ('development_evaluable', 'development_positive', 'development_negative', 'development_zero_trade', 'development_zero_net', 'development_indeterminate', 'independent_oos_results', 'forward_simulation_results', 'live_profit_usdt'),
    ('independent_hypothesis_supply', 'admission', 'discovery_admission', 'claimed_attempts', 'actual_economic_terminations', 'admission_to_evaluable', 'admission_to_claim_mean_seconds'),
    ('autonomous_continuation_rate', 'owner_action_count', 'successor_wait_seconds'),
    ('engineering_failures', 'control_attempts_without_result', 'non_economic_failed_tasks', 'non_economic_task_success_rate', 'new_defects', 'recovery_verified'),
    ('recomputable_cashflow_coverage', 'registry_recorded_acceptance', 'acceptor_execution_count', 'publication_lag_seconds'),
    ('lessons_adopted_and_regression_verified', 'recurrence_count', 'retracted_claim_count'),
    ('actual_api_cost_cny', 'compute_cost_cny', 'cost_per_evaluable_result_cny', 'worker_useful_busy_fraction', 'branch_reclaimed_bytes'),
)
PREFERENCE = {'development_evaluable': 'higher', 'admission': 'higher', 'admission_to_evaluable': 'higher',
    'admission_to_claim_mean_seconds': 'lower', 'engineering_failures': 'lower',
    'control_attempts_without_result': 'lower', 'non_economic_failed_tasks': 'lower',
    'non_economic_task_success_rate': 'higher'}


def groups(paired=False):
    result = list(GROUPS)
    if paired:
        result[0] += ('paired_development_receipts',)
        result[3] += ('paired_failed_receipts',)
        result[4] += ('paired_recomputed_receipt_ratio',)
    return result


def build_dimensions(snapshot, *, as_of):
    known = stamp(as_of)
    end = stamp(snapshot['window']['end'])
    events = latest_events(snapshot['events'], known)
    current = period(snapshot, events, end-DAY, end, known)
    previous = period(snapshot, events, end-2*DAY, end-DAY, known)
    dimensions = []
    for label, group in zip(NAMES, groups('paired_receipts' in snapshot.get('operating_input', {}))):
        if label == NAMES[3]:
            group += ('engineering_net_change',)
        metrics = {name: compare(current['metrics'][name], previous['metrics'][name], PREFERENCE.get(name)) for name in group}
        proven = [m['direction'] for m in metrics.values() if m['direction'] in ('改善', '恶化')]
        direction = (proven[0] if proven and len(set(proven)) == 1 else '不可比' if proven else
                     '无可测变化' if any(m['direction'] == '无可测变化' for m in metrics.values()) else '不可比')
        dimensions.append({'name': label, 'direction': direction, 'direction_scope': 'MEASURED_SUBMETRICS_ONLY_NOT_WEIGHTED_SCORE',
            'metrics': metrics, 'coverage': {'known': sum(m['value'] is not None for m in metrics.values()),
                'total': len(metrics)}, 'window': current['window'], 'baseline_window': previous['window'],
            'as_of': iso(known), 'source_identity': snapshot['source_identity']})
    # Current capacity is an observation, never retroactively available at the logical seal.
    samples = snapshot.get('operating_input', {}).get('auxiliary', {}).get('capacity', [])
    valid_samples = [s for s in samples if when(s.get('at')) and stamp(s['at']) <= stamp(snapshot['source_observed_at'])]
    latest = max(valid_samples, key=lambda s: stamp(s['at'])) if valid_samples else None
    capacity = {'latest': latest, 'observed_at': snapshot['source_observed_at'], 'is_closed_window_total': False,
        'historical_ingestion_clock': UNKNOWN, 'whole_mount_net_change': None,
        'reason': 'SAMPLE_EVENT_TIME_ONLY_NO_HISTORICAL_INGESTION_CLOCK; BRANCH_PURGE_BYTES_NOT_MOUNT_NET'}
    if latest:
        near = [s for s in valid_samples if s.get('device') == latest.get('device')
                and s.get('total_bytes') == latest.get('total_bytes') and
                end-DAY-timedelta(minutes=35) <= stamp(s['at']) <= end-DAY]
        if near and number(latest.get('used_bytes')) is not None:
            baseline = max(near, key=lambda s: stamp(s['at']))
            if number(baseline.get('used_bytes')) is not None:
                capacity.update(baseline_sample=baseline, whole_mount_net_change=int(number(latest['used_bytes'])-number(baseline['used_bytes'])),
                    comparison_scope='ACTUAL_SAMPLE_TO_SAMPLE_NOT_SEALED_24H; NO_CAUSAL_CLEANUP_CLAIM')
    retrospectives = {}
    for days in (1, 7, 30):
        now_period = period(snapshot, events, end-days*DAY, end, known)
        baseline = period(snapshot, events, end-2*days*DAY, end-days*DAY, known)
        now_period['comparison'] = {key: compare(value, baseline['metrics'][key], PREFERENCE.get(key))
                                    for key, value in now_period['metrics'].items()}
        now_period['baseline_window'] = baseline['window']
        retrospectives[str(days)+'d'] = now_period
    timed = [stamp(e['event_time']) for e in events]
    timed += [stamp(r['committed_at']) for r in snapshot.get('operating_input', {}).get('lifecycle', [])
              if when(r.get('committed_at')) and stamp(r['committed_at']) <= known]
    timed += [stamp(g['received_at']) for g in snapshot.get('operating_input', {}).get('all_event_gaps', [])
              if when(g.get('received_at')) and stamp(g['received_at']) <= known]
    earliest = stamp(window_for(min(timed))['end']) if timed else None
    retrospectives['earliest_proven'] = (period(snapshot, events, earliest, end, known) if earliest and earliest < end else None)
    if retrospectives['earliest_proven']:
        retrospectives['earliest_proven'].update(coverage_complete=False,
            coverage_note='EARLIEST_SELECTED_EVENT_NOT_PROJECT_INCEPTION; NO_PRE_CANONICAL_HISTORY_ASSUMPTION', comparison=None)
    # Preserve referenced Registry metadata, not a fresh signature verification.
    registry_rows = snapshot.get('operating_input', {}).get('auxiliary', {}).get('acceptance_registry', [])
    registry_context = [r for r in registry_rows if when(r.get('recorded_at'))
        and end-DAY <= stamp(r['recorded_at']) < end and stamp(r['recorded_at']) <= known]
    registry_context.sort(key=lambda r: (r['recorded_at'], str(r.get('event_id'))))
    costs = snapshot.get('operating_input', {}).get('auxiliary', {}).get('model_cost_projection', [])
    return {'schema': VERSION, 'dimensions': dimensions, 'retrospective': retrospectives,
        'capacity_observation': capacity,
        'batch_capacity': snapshot.get('operating_input', {}).get('auxiliary', {}).get('frozen_capacity'),
        'batch_capacity_source': snapshot.get('operating_input', {}).get('sources', {}).get('frozen_capacity', {}),
        'development_results': current['economic_results'],
        'registry_observation': {'records': registry_context[-16:],
            'records_observed': len(registry_context), 'records_returned': min(16, len(registry_context)),
            'details_truncated': len(registry_context) > 16,
            'source': snapshot.get('operating_input', {}).get('sources', {}).get('acceptance_registry', {}),
            'scope': 'RECORDED_METADATA_NOT_REVERIFIED_SIGNATURES_NOT_NEW_INDEPENDENT_ACCEPTANCE'},
        'cost_observation': {'projection': costs[0] if costs else None, 'observed_at': snapshot['source_observed_at'],
            'is_closed_window_total': False, 'is_billed_cost': False,
            'reason': 'EXISTING_ROLLING_COUNTER_PRICE_ESTIMATE_NOT_SEALED_06_TO_06_COST_OR_BILL'},
        'scope': current['source_scope'], 'as_of': iso(known),
        'history_policy': 'RECOMPUTED_WITH_THIS_REVISION_KNOWLEDGE_CUTOFF; OLD_REPORT_BYTES_UNCHANGED',
        'score': None, 'score_reason': 'NO_WEIGHTED_SCORE'}


def _scope_separation_lines(report):
    """First-screen separation: all-project known work vs bound development.

    Additive only. Pending acceptance is a status cross-mark, never summed into the
    execution categories.
    """
    sep = report.get('separations') or {}
    if sep.get('status') != 'READ':
        return []
    b = sep.get('buckets') or {}
    total = sum(int(v) for v in b.values())
    legacy = (report.get('metrics') or {}).get('economic_runs', {}).get('value')
    legacy_fail = (report.get('metrics') or {}).get('engineering_failures', {}).get('value')
    parts = []
    for key, label in [('development_declared', '声明开发集'), ('development_undeclared', '未声明开发形状'),
                       ('research_run_non_economic', '研究运行(非经济)'), ('operations', '运营/自检'),
                       ('other_unclassified', '未分类')]:
        if b.get(key):
            parts.append(str(label) + ' ' + str(b[key]))
    return ['', '### 全项目已知工作与口径分列（首屏）',
            '- 本修订绑定开发口径：经济执行 ' + str(legacy) + '；工程失败 ' + str(legacy_fail) +
            '。由登记的冻结program/trial身份及其显式哈希前序确定，不靠任务名白名单；旧封口不重写。',
            '- 本窗全项目已知终态任务结果共 ' + str(total) + ' 项：' + '、'.join(parts) + '。',
            '- 待分类/口径复核 ' + str(sep.get('needs_acceptance_count', 0)) +
            ' 项：不是正式验收待办计数，不与上述执行类别重复累加。',
            '- 分列依据同源：声明开发集＝头条口径；未声明开发形状与研究运行＝非经济或未纳入声明，逐项附排除原因（见文末“执行范围与分离”）。']
def render_dimensions(report):
    extension = report['seven_dimensions']
    current = extension['retrospective']['1d']['metrics']
    def show(value):
        return UNKNOWN if value is None else str(value)
    n = current['development_evaluable']['value']
    lines = ['## 经营判断',
        ('本期新增可评价开发结果 '+str(n)+' 项；不代表独立正证据或实盘收益。' if n else
         '本期可评价开发结果未增加。' if n == 0 else '本期经济产证总数不可完整判定，已知记录与缺口分列。'),
        '', '### 本期真正完成',
        '- 以下仅列原始终态记录；不足三项不补写成绩。']
    if 'paired_development_receipts' in current:
        lines[1] = ('本期原 Freqtrade 口径可评价开发结果 '+show(n)+' 项；另有 Hub 重算的 paired 开发对照回证 '+
                    show(current['paired_development_receipts']['value'])+' 项。两类分列，均不代表独立正证据或实盘收益。')
    lines[2:2] = _scope_separation_lines(report)
    done = [e for e in report['changes'] if e['kind'] == 'research_run' or
            (e['kind'] == 'paired_development_receipt' and e.get('paired_cashflow', {}).get('recomputed') is True) or
            (e['kind'] in ('readonly_attestation', 'discovery_task') and e.get('status') == 'completed')]
    for event in done[:3]:
        lines.append('- '+str(event['identity']['task_id']).replace('|','/')+': '+event['kind']+'；范围性终态，不代证独立验收。')
    if not done:
        lines.append('- 当前封口范围没有可列为完成的绑定终态。')
    lines += ['', '### 经济新增、退步与未完成',
        '- 开发正/负/零交易/不足以判定：'+'/'.join(show(current[x]['value']) for x in
          ('development_positive','development_negative','development_zero_trade','development_indeterminate'))+'。',
        '- 工程失败 '+show(current['engineering_failures']['value'])+'；非经济失败任务 '+show(current['non_economic_failed_tasks']['value'])+'，不算经济证伪。',
        '- 无产出的因果解释不能由计数单独证明；当前阻塞、接收者及预算见后续“当前阻塞与接续”。',
        '- 正式裁决按消费原件，NEW_UNREVIEWED/已通知不等于无人检查；本报告不自签验收。',
        '- 必要本人动作：以有效预算/许可记录为准；缺记录保持 UNKNOWN，本报告不新建请求。',
        '', '## 七维经营简表', '| 维度 | 本期已知/全部分项 | 方向 | 主要本期值 / 基线 / 绝对变化 |', '|---|---:|---|---|']
    paired = 'paired_development_receipts' in current
    for dim, group in zip(extension['dimensions'], groups(paired)):
        known = [(key, dim['metrics'][key]) for key in group if dim['metrics'][key]['value'] is not None]
        known.sort(key=lambda item: 0 if item[1]['direction'] in ('改善', '恶化') else 1)
        detail = '; '.join(f"{key}={m['value']} / {show(m['baseline'])} / {show(m['absolute_change'])}" for key,m in known[:2])
        if not detail:
            detail = 'UNKNOWN：'+str(dim['metrics'][group[0]]['reason'])
        lines.append(f"| {dim['name']} | {dim['coverage']['known']}/{dim['coverage']['total']} | {dim['direction']} | {detail} |")
    if paired:
        lines += ['', '### Paired 开发对照（不计独立机制或实盘）',
            '- 本期 Hub 认证领取/回传绑定且现金流重算通过：'+show(current['paired_development_receipts']['value'])+
            '；工程失败回证：'+show(current['paired_failed_receipts']['value'])+'。',
            '- 分母为当前登记 paired 程序在本期收到的认证回证，不是全部研究执行；接收时刻不代替真实运行终点。']
        def amount(value, dp=6):
            """Round the stored rational once, HALF_EVEN, independent of Decimal context."""
            if not isinstance(value, dict) or type(dp) is not int or not 0 <= dp <= 18:
                return UNKNOWN
            parts = [str(value.get(key, '')) for key in ('numerator', 'denominator')]
            if any(len(p) > 4096 or not p.isascii() or not p.lstrip('+-').isdigit()
                   or p.count('+') + p.count('-') > 1 for p in parts):
                return UNKNOWN
            n, d = map(int, parts)
            if not d:
                return UNKNOWN
            negative = (n < 0) != (d < 0)
            scale = 10 ** dp
            q, r = divmod(abs(n) * scale, abs(d))
            if 2 * r > abs(d) or (2 * r == abs(d) and q % 2):
                q += 1
            sign = '-' if negative else ''
            return sign + (f'{q // scale}.{q % scale:0{dp}d}' if dp else str(q))
        for item in extension['development_results']:
            if item.get('kind') != 'paired_development_receipt':
                continue
            cash = item['paired_cashflow']
            for case in ('base', 'stress'):
                c = cash['cases'][case]
                amounts = '; '.join(arm+'='+amount(c['arm_totals'][arm]['net']) for arm in cash['arms'])
                lines.append('- '+item['identity']['task_id']+' '+case+' 净额 USDT（已扣费+滑点）：'+amounts+
                             '；第二臂减第一臂='+amount(c['second_minus_first_net'])+'（同口径差额）。')
        lines += ['- 一次对照包含两臂及压力情景，不拆为多条独立产证；数量/成交为理论模型，非实际 broker fill；金额为已扣费+滑点的成本后净额，精确分数见同源 JSON 证据入口，不将缺值当零。',
            '- 研究等级：DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS（开发暴露，非独立样本外，非实盘）。']
    lines += ['', '方向仅针对有证可比子项，无加权总分；负结果增加不自动记为经营恶化。',
        '', '## 有源阶段复盘', '| 窗口 | 可评价开发结果 | 已知终态事件 | 经济覆盖完整 |', '|---|---:|---:|---|']
    for name in ('1d', '7d', '30d', 'earliest_proven'):
        period_value = extension['retrospective'][name]
        if period_value:
            lines.append(f"| {name} | {show(period_value['metrics']['development_evaluable']['value'])} | {period_value['observed_event_count']} | {period_value['economic_coverage_complete']} |")
    capacity = extension['capacity_observation']
    if capacity.get('latest'):
        sample = capacity['latest']
        lines += ['', '### 封口后容量观测（非本期累计）',
            '- 可用 '+show(sample.get('available_bytes'))+' 字节；inode余量 '+show(sample.get('free_inodes'))+
            '；恢复保留底线 '+show(sample.get('recovery_floor_bytes'))+' 字节。',
            '- 整盘样本到样本净变化 '+show(capacity['whole_mount_net_change'])+' 字节；不是分支清理回收量，不作清理因果归因。']
    batch = extension.get('batch_capacity')
    if batch:
        lines += ['', '### 冻结批次净容量（BATCH_NET，非当前整盘样本）',
            '- 批次 '+batch['batch_id']+'；源声明文件系统 '+batch['device']+' / mount '+batch['mount']+'。',
            '- U0='+str(batch['u0'])+'；U1='+str(batch['u1'])+'；净减少 '+str(batch['net_reduction_bytes'])+
            ' 字节；目标 '+str(batch['target_bytes'])+' 字节；短差 '+str(batch['shortfall_bytes'])+
            ' 字节；'+batch['target_status']+'。',
            '- 净减少比例 '+format(Decimal(batch['net_reduction_ratio'])*100,'.2f')+'%；目标 '+
            format(Decimal(batch['target_reduction_ratio'])*100,'.2f')+'%；不等于磁盘空闲率。',
            '- 样本时间 '+batch['before_at']+' 至 '+batch['after_at']+'；哈希绑定来源，不代证资产保全、独立验收或本期累计。']
    else:
        lines += ['- 冻结批次净容量 UNKNOWN：'+str(extension.get('batch_capacity_source', {}).get('reason','NO_TYPED_FROZEN_CAPACITY_REFERENCE'))+'；不推断目标通过。']
    cost = extension.get('cost_observation', {}).get('projection')
    if cost:
        lines += ['- 已有 '+show(cost.get('window_days'))+' 日模型计数价格估计 '+show(cost.get('estimated_cost_cny_derived'))+
                  ' CNY；不是实付账单或本期06:00到06:00成本，来源时点 '+show(cost.get('generated_at'))+'。']
    lines += ['最早可证仅为本次获准读取的事件起点，不冒充项目创建以来全量；7/30日覆盖不足不反推历史评分。',
        '所有窗口同为北京时间06:00边界；完整分母、缺源理由、来源水位和逐结果净额见同源JSON。', '']
    return '\n'.join(lines)
