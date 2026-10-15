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


# Versioned machine-source bindings; same original five-member closure.
"""Explicit existing machine sources for report-only context, not control/admission.

No discovery, native DB access, publisher, refresh, scheduler or sender. Bindings
are supplied to the existing generator and read under its existing report roots.
Observation, event, custody arrival and this read clock are separate fields.
"""
import copy
import hashlib
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from reporting_snapshot import stamp, iso, digest

BINDINGS_SCHEMA = 'quant-fabric/report-source-bindings/1'
KINDS = {'runtime_state_return','receiver_install','owner_fee_source','producer_event'}
MAX_FILES = 32
MAX_TOTAL = 2*1024*1024
# This ABI accepts only explicit business event/transition clocks. Other native
# time fields require their own evidenced semantic adapter, not a blacklist guess.
EVENT_CLOCK_FIELDS = frozenset(('event_at','occurred_at','transition_at'))


def runtime_state_v1_digest(value):
    """Existing runtime /1 producer wire identity; not report JSON identity."""
    return hashlib.sha256((json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(',', ':'),allow_nan=False)+'\n').encode()).hexdigest()


def business_event_selector(fields):
    need(type(fields) is dict and set(fields)=={'status','event_at','task_id'},'PRODUCER_FIELDS')
    keys=fields['event_at']
    need(type(keys) is list and 1<=len(keys)<=8 and
         all(type(k) is str and 0<len(k)<=80 for k in keys) and
         keys[-1] in EVENT_CLOCK_FIELDS,'PRODUCER_EVENT_CLOCK_NOT_BUSINESS_EVENT')


def need(ok, reason):
    if not ok: raise ValueError(reason)


def pin(v): return type(v) is str and re.fullmatch('[0-9a-f]{64}',v) is not None
def word(v, limit=160):
    need(type(v) is str and 0 < len(v) <= limit and not any(c in v for c in '\n\r\x00'), 'FIELD_STRING')
    return v


def read_input_refs(root, *, clock=None):
    """One report-only pointer from the EXISTING publisher, not discovery.

    Enables the original natural generator argv without changing its launcher.
    Absent/malformed pointers never select alternative paths or imply zero work.
    """
    root=Path(root).resolve();p=root/'14_ledgers/operating_report_inputs.json'
    meta=dict(path=str(p),status='FIELD_NOT_CONNECTED',reason='NO_PUBLISHER_INPUT_POINTER',
              successful_read_completed_at=None,read_clock='ACTUAL_READER_CLOCK_NOT_EVENT_OR_ARRIVAL')
    try:
        need(p.resolve()==p and p.is_file(),'INPUT_POINTER_PATH')
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
        with os.fdopen(fd,'rb') as f:raw=f.read(4097)
        need(len(raw)<=4096,'INPUT_POINTER_BOUND');doc=parse(raw)
        need(type(doc) is dict and set(doc)=={'schema','evidence_index','source_bindings'} and
             doc['schema']=='quant-fabric/report-input-refs/1','INPUT_POINTER_SCHEMA')
        refs={}
        for name in ('evidence_index','source_bindings'):
            ref=doc[name]
            if ref is None:continue
            need(type(ref) is dict and set(ref)=={'path','sha256'} and pin(ref['sha256']) and
                 type(ref['path']) is str and len(ref['path'])<=250 and
                 ref['path'].split('/')[0] in ('04_reports','14_ledgers','15_hub_acceptance') and
                 not any(x in ('','.','..') for x in ref['path'].split('/')),'INPUT_POINTER_REF')
            refs[name]=copy.deepcopy(ref)
        meta.update(status='READ',reason=None,sha256=hashlib.sha256(raw).hexdigest(),size_bytes=len(raw),
                    successful_read_completed_at=iso((clock or (lambda:datetime.now(timezone.utc)))()))
        return refs,meta
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        if p.exists():meta.update(status='SOURCE_UNAVAILABLE',reason='INVALID_OR_UNBOUND_INPUT_POINTER',error_class=type(exc).__name__)
        return {},meta


def producer_event_from_capture(raw, *, original_source, fields, ident, category, scope, clock=None):
    """Pure adapter for the EXISTING original publisher's readonly JSON capture.

    Performs no reads/writes/calls. The publisher persists its own original and
    this wrapper using its existing writer. Chat prose is not an input type.
    """
    need(type(raw) is bytes and len(raw)<=1048576 and type(original_source) is dict
         and hashlib.sha256(raw).hexdigest()==original_source.get('sha256'),'PRODUCER_CAPTURE_PIN')
    doc=parse(raw);need(type(doc) is dict and category in ('material_semantics','native_task_state','engineering_failure'),
                        'PRODUCER_CAPTURE_SCHEMA')
    business_event_selector(fields)
    recorded=stamp((clock or (lambda:datetime.now(timezone.utc)))())
    event=stamp(selected(doc,fields['event_at']));need(event<=recorded,'PRODUCER_CAPTURE_CLOCK')
    return dict(schema='quant-fabric/report-source-event/1',id=word(ident,80),category=category,scope=word(scope),
        status=word(selected(doc,fields['status']),80),task_id=word(selected(doc,fields['task_id']),80),
        event_at=iso(event),recorded_at=iso(recorded),original_source=copy.deepcopy(original_source),
        original_document_identity=digest(doc),fields=copy.deepcopy(fields),
        authority='SOURCE_REPORTED_NOT_GRANT_OR_ACCEPTANCE')


def read_bindings(root, ref, *, observed_at, clock=None, budget_seconds=0.3):
    clock = clock or (lambda:datetime.now(timezone.utc))
    result = dict(schema='quant-fabric/report-source-context/1',status='FIELD_NOT_CONNECTED',
                  records=[],reads={},scope='EXPLICIT_REPORT_SOURCES_NOT_ALL_MISSION',
                  full_mission_coverage_complete=False,canonical_metrics_changed=False)
    if ref is None: return result
    root=Path(root).resolve(); started=time.monotonic(); total=0; cache={}
    def read(source, limit=1048576):
        nonlocal total
        need(type(source) is dict and set(source)=={'path','sha256'} and pin(source['sha256']),'REF_SHAPE')
        rel=source['path']; need(type(rel) is str and len(rel)<=250 and
            rel.split('/')[0] in ('04_reports','14_ledgers','15_hub_acceptance') and
            not any(p in ('','.','..') for p in rel.split('/')),'REF_SCOPE')
        key=(rel,source['sha256'])
        if key not in cache:
            need(len(cache)<MAX_FILES and time.monotonic()-started<=budget_seconds,'READ_BUDGET')
            p=root/rel; need(p.resolve()==p and p.is_file(),'SOURCE_PATH')
            fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
            with os.fdopen(fd,'rb') as f: raw=f.read(limit+1)
            total+=len(raw); need(len(raw)<=limit and total<=MAX_TOTAL,'READ_BYTE_BOUND')
            need(hashlib.sha256(raw).hexdigest()==source['sha256'],'SOURCE_PIN_DRIFT')
            document=parse(raw); completed=iso(clock())
            cache[key]=(document,raw)
            result['reads'][rel]=dict(status='READ',sha256=source['sha256'],size_bytes=len(raw),
                successful_read_completed_at=completed,clock='ACTUAL_READER_CLOCK',
                event_at=None,source_clock_semantics='READ_NOT_EVENT_OR_ARRIVAL')
        return cache[key]
    def known(row):
        # Existing custody receipt + exact engineering manifest bind arrival to
        # this particular original. No file mtime/index clock can substitute.
        arrival=row.get('arrival')
        if arrival is None:return None
        need(type(arrival) is dict and set(arrival)=={'receipt','manifest','original_path'},'ARRIVAL_SHAPE')
        receipt,_=read(arrival['receipt']); manifest,raw=read(arrival['manifest'])
        need(type(receipt) is dict and type(manifest) is dict,'ARRIVAL_DOCUMENT_SHAPE')
        need(receipt.get('schema')=='quant-fabric/hub-github-custody-receipt/1' and
            receipt.get('repository_id')==1400728485 and receipt.get('status')=='STAGED_VERIFIED_NOT_ACCEPTED' and
            receipt.get('production_execution') is False and receipt.get('independent_acceptance') is False and
            receipt.get('manifest_sha256')==hashlib.sha256(raw).hexdigest() and
            receipt.get('commit')==manifest.get('commit'),'ARRIVAL_MANIFEST_BINDING')
        files=manifest.get('files'); need(type(files) is list and len(files)<=32,'ARRIVAL_FILES')
        matches=[f for f in files if f.get('path')==arrival['original_path'] and f.get('sha256')==row['source']['sha256']]
        need(len(matches)==1 and receipt.get('verified_files')==len(files),'ARRIVAL_SOURCE_NOT_BOUND')
        at=stamp(receipt['received_at_utc']); need(at<=stamp(observed_at),'ARRIVAL_FUTURE')
        return iso(at)
    try:
        index,_=read(ref,32768)
        need(type(index) is dict and set(index)=={'schema','records'} and index['schema']==BINDINGS_SCHEMA,'INDEX_SCHEMA')
        rows=index['records']; need(type(rows) is list and len(rows)<=16,'INDEX_BOUND')
        seen=set()
        for row in rows:
            need(type(row) is dict and {'id','kind','source'}<=set(row) and
                 set(row)<={'id','kind','source','witness','arrival'},'BINDING_SHAPE')
            ident=word(row['id'],80); need(ident not in seen and row['kind'] in KINDS,'BINDING_ID');seen.add(ident)
            item=dict(id=ident,kind=row['kind'],source=copy.deepcopy(row['source']),
                status='SOURCE_UNAVAILABLE',value=None,event_at=None,known_at=None,observed_at=None,
                fact_scope='SOURCE_REPORTED_NOT_REVERIFIED',independent_acceptance=False,
                is_closed_window_total=False,changes_canonical_metrics=False)
            try:
                doc,raw=read(row['source']);need(type(doc) is dict,'SOURCE_DOCUMENT_SHAPE'); known_at=known(row)
                kind=row['kind']
                if kind=='runtime_state_return':
                    response=doc['response']; snapshot=response['snapshot']
                    need(doc.get('schema')=='quant-fabric/hub-runtime-state-return/1' and
                         doc.get('repository_id')==1400728485 and
                         doc.get('authority')=='READ_ONLY_STATE_NOT_CUSTODY_OR_GOVERNANCE_ACCEPTANCE' and
                         response.get('schema')=='quant-fabric/runtime-state-response/1' and
                         doc.get('business_identity')==response.get('business_identity') and
                         pin(doc['business_identity']) and doc.get('response_sha256')==runtime_state_v1_digest(response),'STATE_ENVELOPE')
                    body=dict(snapshot); identity=body.pop('snapshot_identity',None)
                    need(identity==runtime_state_v1_digest(body) and snapshot.get('authority')=='DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE'
                         and snapshot.get('formal_acceptance') is False and snapshot.get('production_execution') is False
                         and response.get('independent_acceptance') is False,'STATE_SNAPSHOT_IDENTITY')
                    at=stamp(response['collected_at']);need(at<=stamp(observed_at) and snapshot['generated_at']==response['collected_at'],'STATE_OBSERVATION_CLOCK')
                    need(response.get('status') in ('OBSERVED_WITH_GAPS','BOUNDED_STATE_OBSERVED'),'STATE_STATUS')
                    # Existing typed headers, not a native-review claim/status source.
                    item.update(observed_at=iso(at),value={'status':response['status'],'snapshot_identity':identity},
                        source_reads=copy.deepcopy(snapshot.get('source_watermarks') or {}),
                        scope=snapshot.get('coverage_scope'),status='SOURCE_REPORTED_OBSERVATION')
                elif kind=='receiver_install':
                    witness,_=read(row['witness'])
                    need(doc.get('schema')=='quant-fabric/github-receiver-install/2' and
                        witness.get('schema')=='quant-fabric/github-receiver-install-transaction/4' and
                        witness.get('status')=='COMMITTED' and witness.get('kind')=='FORWARD' and
                        doc.get('transaction')==witness.get('transaction') and pin(doc.get('transaction')),'INSTALL_COMMIT_WITNESS')
                    matches=[x for x in witness.get('targets',[]) if x.get('path')=='04_reports/github_delivery_receiver_install/receipt.json']
                    need(len(matches)==1 and matches[0]['after']['sha256']==row['source']['sha256'],'INSTALL_RECEIPT_TARGET')
                    event=iso(stamp(doc['installed_at_utc']))
                    item.update(event_at=event,scope='SPECIFIC_REPORTED_FORWARD_CAS_NOT_CURRENT_RUNTIME_OR_ACCEPTANCE',
                        value={'status':'COMMITTED','transaction':doc['transaction'],'regression_verified':None},status='SOURCE_REPORTED')
                elif kind=='owner_fee_source':
                    terms=doc['scoped_terms'];need(type(terms) is dict and type(terms.get('maximum_total')) is str
                        and len(terms['maximum_total'])<=32,'OWNER_AMOUNT_TYPE'); amount=Decimal(terms['maximum_total'])
                    need(doc.get('schema')=='quant-fabric/owner-single-governance-fee-source/1' and
                        doc.get('status')=='DIRECT_OWNER_APPROVAL_FOR_SPECIFIC_PROPOSAL_FORWARDED_BY_ORIGINAL_COORDINATOR' and
                        doc.get('hermes_decision') is False and doc.get('signature') is False and
                        terms.get('currency')=='CNY' and amount.is_finite() and amount>0 and
                        type(terms.get('maximum_physical_requests')) is int and terms['maximum_physical_requests']>0,'OWNER_SOURCE_SHAPE')
                    approval=stamp(doc['approval_at']);expiry=stamp(terms['expires_at']);need(approval<expiry,'OWNER_CLOCK')
                    item.update(event_at=iso(approval),scope=word(terms['purpose']),status='SOURCE_REPORTED',value={
                        'status':'SPECIFIC_OWNER_APPROVAL_SOURCE_REPORTED','approval_message_id':word(doc['approval_message_id']),
                        'proposal_message_id':word(doc['proposal_message_id']),'maximum_cny':str(amount),
                        'maximum_physical_requests':terms['maximum_physical_requests'],'expires_at':iso(expiry),
                        'native_transcript_independently_fetched':doc.get('native_transcript_independently_fetched') is True,
                        'actual_paid_cny':None,'resource_grant':'UNKNOWN','remaining_funds':'UNKNOWN'})
                else:
                    # Minimal new producer interface for sources the existing
                    # reporting DBs do not carry. No producer is invented here.
                    need(doc.get('schema')=='quant-fabric/report-source-event/1' and doc.get('id')==ident and
                         doc.get('category') in ('material_semantics','native_task_state','engineering_failure') and
                         doc.get('authority')=='SOURCE_REPORTED_NOT_GRANT_OR_ACCEPTANCE','PRODUCER_EVENT_SCHEMA')
                    original,_=read(doc['original_source'])
                    need(digest(original)==doc.get('original_document_identity'),'PRODUCER_ORIGINAL_BINDING')
                    fields=doc['fields'];business_event_selector(fields)
                    need(selected(original,fields['status'])==doc['status'] and
                         iso(stamp(selected(original,fields['event_at'])))==iso(stamp(doc['event_at'])) and
                         selected(original,fields['task_id'])==doc.get('task_id'),'PRODUCER_VALUES_NOT_FROM_ORIGINAL')
                    recorded=stamp(doc['recorded_at']);event=stamp(doc['event_at']);need(event<=recorded<=stamp(observed_at),'PRODUCER_CLOCKS')
                    item.update(event_at=iso(event),known_at=iso(recorded),scope=word(doc['scope']),
                        status='SOURCE_REPORTED',value={'category':doc['category'],'status':word(doc['status'],80),
                        'task_id':word(doc['task_id'],80) if doc.get('task_id') else None})
                if item['event_at'] is not None:
                    need(stamp(item['event_at'])<=stamp(observed_at),'EVENT_FUTURE')
                    if known_at is not None:
                        need(stamp(item['event_at'])<=stamp(known_at),'ARRIVAL_BEFORE_EVENT')
                if item['known_at'] is None:item['known_at']=known_at
                item['successful_read_completed_at']=result['reads'][row['source']['path']]['successful_read_completed_at']
            except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError,OverflowError,ArithmeticError) as exc:
                # Missing inputs do not yield a zero or a status from partial fields.
                item.update(status='SOURCE_UNAVAILABLE',value=None,error_class=type(exc).__name__,reason='INVALID_OR_UNBOUND_SOURCE')
            result['records'].append(item)
        result.update(status='READ',index=copy.deepcopy(ref),bytes_read=total)
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
        result.update(status='SOURCE_UNAVAILABLE',records=[],reason='INVALID_OR_UNBOUND_INDEX',error_class=type(exc).__name__)
    return result


def project_bindings(report, observations):
    result=copy.deepcopy(observations)
    start,end,cutoff=map(stamp,(report['window']['start'],report['window']['end'],report['as_of']))
    for item in result['records']:
        item['period']='UNAVAILABLE'
        if item['status']=='SOURCE_UNAVAILABLE':continue
        if item.get('observed_at') is not None:
            item['period']='OBSERVATION_CONTEXT_NOT_EVENT_OR_CLOSED_WINDOW'
        elif item.get('known_at') is None:
            item['period']='ARRIVAL_UNBOUND_SOURCE_CONTEXT_ONLY'
        elif stamp(item['known_at'])>cutoff:
            item.update(period='NOT_KNOWN_AT_CUTOFF',value=None)
        elif start<=stamp(item['event_at'])<end:item['period']='CLOSED_WINDOW_SOURCE_REPORTED_FACT'
        elif stamp(item['event_at'])>=end:
            item['period']='POST_WINDOW_CONTEXT_NOT_OLD_WINDOW_FACT'
        else:item['period']='HISTORICAL_DETAIL_NOT_WINDOW_ACHIEVEMENT'
    result['report_id']=report['report_id'];result['as_of']=report['as_of']
    return result
