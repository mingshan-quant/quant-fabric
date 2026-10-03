"""Bounded hash-bound report observations, never an acceptance or control gate.

The existing publisher may supply an explicit source-index reference to the
collector. No implicit search, new ledger, signature construction or API calls.
Source-reported facts stay separate from canonical counters and new independent
verification. An original producer must qualify the real index before adoption.
"""
import copy
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import time

from reporting_snapshot import stamp, iso, UNKNOWN

SCHEMA = 'quant-fabric/operating-evidence-index/1'
PROJECTION = 'quant-fabric/operating-evidence-projection/1'
CATEGORIES = {'adoption', 'formal_acceptance', 'actual_api_cost', 'owner_action', 'knowledge_coverage'}
MAX_RECORDS = 16
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_SOURCE_BYTES = 1024 * 1024
MAX_INDEX_BYTES = 32768
UNKNOWN_LABELS = {'FIELD_NOT_CONNECTED': '字段未接',
    'SOURCE_UNAVAILABLE_OR_UNVERIFIED': '原件不可达/不可核',
    'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE': '已绑定范围内业务未发生',
    'NOT_KNOWN_AT_CUTOFF': '封口时未知',
    'SOURCE_REPORTED': '原件报告事实（未重验）'}


def strict_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def parse(raw):
    return json.loads(raw, object_pairs_hook=strict_pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('NONFINITE_JSON')))


def selected(document, keys):
    if not isinstance(keys, list) or not 1 <= len(keys) <= 8 or any(type(k) is not str or len(k) > 80 for k in keys):
        raise ValueError('SELECTOR_SHAPE')
    value = document
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def read_sources(root, index_ref, *, observed_at, budget_seconds=0.2):
    """Optional bounded input. Missing connection is not business non-occurrence."""
    root = Path(root).resolve()
    base = {'schema': PROJECTION, 'status': 'FIELD_NOT_CONNECTED', 'facts': [],
        'source': {'status': 'FIELD_NOT_CONNECTED', 'reason': 'NO_EXPLICIT_EVIDENCE_INDEX', 'observed_at': iso(observed_at)},
        'authority': 'HASH_BOUND_SOURCE_REPORTED_OBSERVATIONS_NOT_NEW_ACCEPTANCE',
        'owner': 'original report evidence publisher',
        'recheck_if': ['real index and referenced originals available; native clocks and scope bound']}
    if index_ref is None:
        return base
    started, total, cache = time.monotonic(), 0, {}
    def read(ref, limit):
        nonlocal total
        if type(ref) is not dict or set(ref) != {'path', 'sha256'}:
            raise ValueError('REFERENCE_SHAPE')
        rel = ref['path']
        if (type(rel) is not str or len(rel) > 1024 or any(p in ('', '.', '..') for p in rel.split('/'))
                or PurePosixPath(rel).is_absolute() or rel.split('/')[0] not in {'04_reports', '14_ledgers', '15_hub_acceptance'}
                or not re.fullmatch('[0-9a-f]{64}', str(ref['sha256']))):
            raise ValueError('REFERENCE_SCOPE_OR_PIN')
        key = (rel, ref['sha256'])
        if key not in cache:
            if time.monotonic() - started > budget_seconds:
                raise ValueError('EVIDENCE_READ_BUDGET')
            path = root / rel
            if path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
                raise ValueError('PHYSICAL_FILE_OR_BOUND')
            with path.open('rb') as stream:
                raw = stream.read(limit + 1)
            total += len(raw)
            if len(raw) > limit or total > MAX_TOTAL_BYTES:
                raise ValueError('BYTE_BOUND')
            if hashlib.sha256(raw).hexdigest() != ref['sha256']:
                raise ValueError('SOURCE_PIN_DRIFT')
            cache[key] = (parse(raw), len(raw))
        return cache[key]
    try:
        index, size = read(index_ref, MAX_INDEX_BYTES)
        base['source'].update(index=copy.deepcopy(index_ref), index_size_bytes=size)
        if type(index) is not dict or set(index) != {'schema', 'records'} or index['schema'] != SCHEMA:
            raise ValueError('INDEX_SCHEMA')
        rows = index['records']
        if not isinstance(rows, list) or len(rows) > MAX_RECORDS:
            raise ValueError('RECORD_BOUND')
        identities, facts = set(), []
        for row in rows:
            if type(row) is not dict or set(row) != {'id', 'category', 'scope', 'source', 'fields'}:
                raise ValueError('RECORD_SHAPE')
            if (not re.fullmatch('[A-Za-z0-9_.-]{1,80}', str(row['id'])) or row['id'] in identities
                    or row['category'] not in CATEGORIES or type(row['scope']) is not str or not 1 <= len(row['scope']) <= 160):
                raise ValueError('RECORD_IDENTITY')
            identities.add(row['id'])
            fields = row['fields']
            if type(fields) is not dict or not {'identity', 'value', 'event_at', 'known_at'} <= set(fields) or set(fields) - {'identity', 'value', 'event_at', 'known_at', 'scope', 'unit', 'coverage_complete', 'is_billed_cost'}:
                raise ValueError('FIELDS_SHAPE')
            try:
                document, size = read(row['source'], MAX_SOURCE_BYTES)
            except (OSError, ValueError, TypeError) as exc:
                facts.append({k: copy.deepcopy(row[k]) for k in ('id', 'category', 'scope', 'source')} | {
                    'status': 'SOURCE_UNAVAILABLE_OR_UNVERIFIED', 'value': None,
                    'reason': str(exc)[:160], 'error_class': type(exc).__name__,
                    'independent_signature_reverified': False, 'changes_canonical_metrics': False})
                continue
            values = {key: selected(document, selector) for key, selector in fields.items()}
            native_scope = values.pop('scope', None)
            if values.get('identity') != row['id']:
                raise ValueError('NATIVE_SOURCE_IDENTITY_NOT_BOUND')
            # No mtime/generated_at/report timestamp may replace an arrival clock.
            if fields['known_at'][-1] not in {'known_at', 'received_at', 'recorded_at', 'committed_at'}:
                raise ValueError('KNOWN_CLOCK_SEMANTICS')
            if fields['event_at'][-1] in {'generated_at', 'source_observed_at', 'mtime'}:
                raise ValueError('FACT_CLOCK_IS_NOT_ENVELOPE_OR_MTIME')
            fact = {k: copy.deepcopy(row[k]) for k in ('id', 'category', 'scope', 'source')}
            fact.update(values, selectors=copy.deepcopy(fields), source_size_bytes=size,
                index_scope=row['scope'], scope=native_scope,
                status='SOURCE_REPORTED', reason=None,
                independent_signature_reverified=False, changes_canonical_metrics=False)
            value = values.get('value')
            scalar = type(value) in {str, bool, int, float} and (type(value) is not float or math.isfinite(value))
            coverage = (type(value) is dict and set(value) == {'known', 'expected'}
                and all(type(value[k]) is int for k in value) and 0 <= value['known'] <= value['expected'])
            if not (scalar or coverage) or (type(value) is str and len(value) > 256):
                fact.update(status='FIELD_NOT_CONNECTED', reason='SOURCE_VALUE_FIELD_MISSING_OR_UNSUPPORTED')
            if native_scope != row['scope']:
                fact.update(status='FIELD_NOT_CONNECTED', reason='NATIVE_SOURCE_SCOPE_MISSING_OR_MISMATCH')
            if row['category'] == 'knowledge_coverage' and (not coverage or values.get('unit') != 'FIELDS'):
                fact.update(status='FIELD_NOT_CONNECTED', reason='KNOWLEDGE_COVERAGE_REQUIRES_KNOWN_EXPECTED_FIELDS')
            try:
                occurred, known = stamp(values['event_at']), stamp(values['known_at'])
                if not occurred <= known <= stamp(observed_at):
                    raise ValueError('FACT_CLOCK_ORDER')
                fact.update(event_at=iso(occurred), known_at=iso(known), fact_time_field=fields['event_at'][-1])
            except (ValueError, TypeError, OverflowError, OSError):
                fact.update(status='FIELD_NOT_CONNECTED', reason='FACT_OR_ARRIVAL_CLOCK_NOT_BOUND')
            if row['category'] == 'actual_api_cost' and (values.get('is_billed_cost') is not True or values.get('unit') != 'CNY'
                    or type(value) not in {int, float} or type(value) is float and not math.isfinite(value) or value < 0):
                fact.update(status='FIELD_NOT_CONNECTED', reason='ESTIMATE_OR_UNIT_IS_NOT_ACTUAL_CNY_BILL')
            if row['category'] == 'formal_acceptance' and type(value) is str and value in {'ACK', 'NOTIFIED', 'STAGED_VERIFIED_NOT_ACCEPTED'}:
                fact.update(status='FIELD_NOT_CONNECTED', reason='CUSTODY_OR_ACK_IS_NOT_ACCEPTANCE')
            if (fact['status'] == 'SOURCE_REPORTED' and row['category'] in {'adoption', 'formal_acceptance', 'owner_action'}
                    and (value is False or type(value) is int and value == 0) and values.get('coverage_complete') is True):
                fact['status'] = 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE'
            facts.append(fact)
        base.update(status='READ', facts=facts)
        base['source'].update(status='READ', bytes_read=total, distinct_sources=len(cache), budget_seconds=budget_seconds)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError) as exc:
        base.update(status='SOURCE_UNAVAILABLE_OR_UNVERIFIED', facts=[])
        base['source'].update(status='SOURCE_UNAVAILABLE_OR_UNVERIFIED', reason=str(exc)[:160], error_class=type(exc).__name__, bytes_read=total)
    return base


def project(report, observations=None):
    """Pure same-JSON evidence view; source arrivals retain the seal cutoff."""
    view = copy.deepcopy(observations or report.get('owner_evidence_input') or {
        'schema': PROJECTION, 'status': 'FIELD_NOT_CONNECTED', 'facts': [],
        'source': {'reason': 'NO_EXPLICIT_EVIDENCE_INDEX'},
        'owner': 'original report evidence publisher', 'recheck_if': ['bind real original evidence index']})
    start, end, cutoff = stamp(report['window']['start']), stamp(report['window']['end']), stamp(report['as_of'])
    for fact in view.get('facts', []):
        fact['closed_window_count_increment'] = False
        try:
            occurred, known = stamp(fact['event_at']), stamp(fact['known_at'])
            fact['late_known'] = known > end
            if known > cutoff:
                fact.update(status='NOT_KNOWN_AT_CUTOFF', value=None, period='DEFERRED_UNTIL_ARRIVAL')
            elif start <= occurred < end:
                fact['period'] = 'CLOSED_WINDOW_SOURCE_REPORTED_FACT'
            elif occurred < start:
                fact['period'] = 'HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT'
            else:
                fact['period'] = 'CURRENT_OR_LATER_CONTEXT_NOT_CLOSED_WINDOW'
        except (KeyError, ValueError, TypeError, OverflowError, OSError):
            fact['period'] = 'FACT_CLOCK_NOT_BOUND'
    view.update(as_of=report['as_of'], source_identity=report['source_identity'],
        window=copy.deepcopy(report['window']), authority='DERIVED_READ_ONLY_NOT_NEW_ACCEPTANCE',
        canonical_metrics_changed=False, full_mission_completeness_claimed=False,
        coverage_semantics='KNOWN_FIELDS_OVER_EXPECTED_FIELDS_NOT_SCORE',
        registry_semantics='RECORDED_AT_AND_DELIVERY_EVIDENCE_DEDUPE_NOT_NEW_INDEPENDENT_VERIFICATION')
    return view


def field_status(report, metric_name, source_name):
    ext = report.get('seven_dimensions') or {}
    metric = ext.get('retrospective', {}).get('1d', {}).get('metrics', {}).get(metric_name) or {}
    source = (report.get('source_watermarks') or {}).get(source_name)
    if metric.get('value') is not None:
        return 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE' if type(metric['value']) is int and metric['value'] == 0 and metric.get('reason') is None else 'SOURCE_REPORTED'
    return ('SOURCE_UNAVAILABLE_OR_UNVERIFIED' if source and source.get('status') not in {'READ', 'OK', 'FIELD_NOT_CONNECTED'}
            else 'FIELD_NOT_CONNECTED')


def summary_lines(report, text):
    view = report.get('owner_evidence') or project(report)
    names = {'adoption': 'G2采用原件', 'formal_acceptance': '原验收记录',
             'actual_api_cost': '账单金额原件（付款未验证）', 'owner_action': 'Owner动作原件', 'knowledge_coverage': '知识清单字段覆盖'}
    lines = []
    for category, label in names.items():
        facts = [f for f in view.get('facts', []) if f.get('category') == category]
        if not facts:
            status = view.get('status') if view.get('status') != 'READ' else 'FIELD_NOT_CONNECTED'
            lines.append(f'- {label} UNKNOWN［{UNKNOWN_LABELS.get(status, status)}］；待原发布者联结带时点原件。')
            continue
        # Input index order has no relevance. Prefer known closed-window facts,
        # then current context, historical context and finally unknown fields.
        periods = ('CLOSED_WINDOW_SOURCE_REPORTED_FACT', 'CURRENT_OR_LATER_CONTEXT_NOT_CLOSED_WINDOW',
                   'HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT')
        def relevance(fact):
            try:
                occurred = stamp(fact.get('event_at')).timestamp()
            except (ValueError, TypeError, OverflowError, OSError):
                occurred = float('-inf')
            period = fact.get('period')
            return (0 if fact.get('status') in {'SOURCE_REPORTED', 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE'} else 1,
                    periods.index(period) if period in periods else len(periods), -occurred, str(fact.get('id', '')))
        counts = [sum(f.get('period') == period for f in facts) for period in periods]
        unknown = sum(f.get('status') not in {'SOURCE_REPORTED', 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE'} for f in facts)
        selection = (f"共{len(facts)}条，本窗{counts[0]}/封口后{counts[1]}/历史{counts[2]}/时窗未接{len(facts)-sum(counts)}；状态未知{unknown}；"
                     f"展示1条，其余{len(facts)-1}条见JSON")
        for fact in sorted(facts, key=relevance)[:1]:
            status = fact.get('status')
            value = fact.get('value')
            if status not in {'SOURCE_REPORTED', 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE'}:
                value = None  # retain raw selected value in JSON, never label an estimate as paid
            if type(value) is dict and set(value) == {'known', 'expected'}:
                value = f"{value['known']}/{value['expected']}已知字段/应有字段，非评分"
            elif category == 'actual_api_cost' and value is not None:
                value = f"{value} {fact.get('unit', 'UNKNOWN')}"
            period = {'CLOSED_WINDOW_SOURCE_REPORTED_FACT': '本窗原件',
                'HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT': '历史分列',
                'CURRENT_OR_LATER_CONTEXT_NOT_CLOSED_WINDOW': '封口后观测',
                'DEFERRED_UNTIL_ARRIVAL': '晚到待修订', 'FACT_CLOCK_NOT_BOUND': '事实时点缺项'}.get(fact.get('period'), '范围未接')
            lines.append(f"- {label} {text(value if value is not None else UNKNOWN, 34)}［{UNKNOWN_LABELS.get(status, status)}］；"
                f"{text(fact.get('fact_time_field'), 16)}={text(fact.get('event_at'), 25)}，{period}；{selection}；源SHA {text(fact.get('source', {}).get('sha256'), 12)}。")
    return lines
