"""Optional SOURCE-ONLY costs beside the existing authenticated status reader.

No SQL/files/network/Consumer/clock reads. collect() is called ONLY after the
original _native_results has verified its full SQLite snapshot and rounds.
The public cost window is exactly the existing visible ROUND window, not a
claim of whole-stream coverage. Missing fill-time quotes/units/scope stay so.
"""
import gzip
import json

MAX_EVENTS = 32
MAX_WIRE = 50000
MAX_LOGICAL = 262144
MAX_RATIO = 64
PRODUCER = 'local-01-qfthin'
KEYS = ('cost_observations', 'cost_observation_status')
COVERAGE = 'VISIBLE_ROUND_EVENTS_ONLY_COMPLETE_STREAM_UNKNOWN'


def _fault(bucket, reason):
    if type(bucket) is dict:
        count = bucket.get('failed_events', 0)
        bucket['failed_events'] = min(8192, (count if type(count) is int else 0) + 1)
        bucket['last_error'] = reason


def collect(bucket, reader, run, observation, tables, events):
    """Retain only rows in the same global last-32 order as the original view.

    References point to request-local already verified rows, never a DB handle
    or new source authority. Native observer/projection work is deferred until
    the final visible window is known. No mutable state is put on the reader.
    """
    if bucket is None:
        return
    try:
        if (type(bucket) is not dict or reader.producer_id != PRODUCER
                or type(run) is not dict or type(observation) is not dict
                or observation.get('reconciliation') != 'PASS'
                or type(tables) is not dict or set(tables) != {'trades', 'orders'}
                or type(events) is not list or len(events) > 256):
            _fault(bucket, 'COST_SOURCE_SCOPE_UNREADY')
            return
        try:
            from executor.cost_quote_status_v2 import collect as quote_collect
            quote_collect(bucket, reader, run, observation, tables)
        except Exception:
            bucket['quote_v2_state'] = 'WAIT_OPTIONAL_HELPER'
        rows = list(bucket.get('items', []))
        seen = {x['event']['event_id'] for x in rows}
        for event in events:
            try:
                if type(event) is not dict or event['run_id'] != run['run_id']:
                    raise ValueError()
                if event['event_id'] in seen:
                    continue
                trade = [x for x in tables['trades'] if type(x) is dict and x.get('id') == event['trade_id']]
                if len(trade) != 1:
                    raise ValueError()
                orders = [x for x in tables['orders'] if type(x) is dict and x.get('ft_trade_id') == event['trade_id']]
                rows.append({'event': event, 'trade': trade[0], 'orders': orders,
                    'snapshot_sha256': observation['snapshot_sha256'], 'source_at': observation['source_at']})
                seen.add(event['event_id'])
            except Exception:
                _fault(bucket, 'COST_SOURCE_ROW_UNREADY')
        bucket['items'] = sorted(rows, key=lambda x: (x['event']['closed_at'], x['event']['event_id']), reverse=True)[:MAX_EVENTS]
    except Exception:
        # A broken optional dependency/row must not turn a valid ROUND into UNKNOWN.
        _fault(bucket, 'COST_SOURCE_COLLECTION_UNREADY')


def _raw(doc):
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def _fits(doc, compressed):
    raw = _raw(doc)
    if not compressed:
        return len(raw) <= MAX_WIRE
    if len(raw) > MAX_LOGICAL:
        return False
    wire = gzip.compress(raw, compresslevel=6, mtime=0)
    return len(wire) <= MAX_WIRE and len(raw) <= len(wire) * MAX_RATIO


def _fit(doc, compressed):
    """Never trim old business rows or a subset of costs to fit transport.

    The route calls this again AFTER adding its original engineering receipts.
    Cost admission can wait; original source rows keep their exact identity.
    If even a tiny WAIT cannot fit, keep the original published shape (optional
    source absent = UNKNOWN), never claim that cost events were delivered.
    """
    if _fits(doc, compressed):
        return 'COST_SOURCE_FITS'
    base = {k: v for k, v in doc.items() if k not in KEYS}
    if not _fits(base, compressed):
        for key in KEYS:
            doc.pop(key, None)
        return 'ORIGINAL_RESPONSE_BOUND_UNCHANGED'
    pending = {**base, 'cost_observations': [], 'cost_observation_status': {
        'state': 'WAIT_STATUS_RESPONSE_CAPACITY', 'deferred_events': len(doc.get('cost_observations', [])),
        'coverage': COVERAGE, 'cost_application': 'NOT_APPLIED'}}
    for key in KEYS:
        doc.pop(key, None)
    if _fits(pending, compressed):
        doc.update({key: pending[key] for key in KEYS})
    return 'COST_BRANCH_CAPACITY_WAIT'


def _attach_v1(doc, bucket, compressed=False):
    """Optional top-level list, no changes to ROUND/signed package contracts.

    bucket=None only refits already attached costs after final route metadata.
    Runtime scope is deliberately NOT inferred from required_version, current
    quotes, exchange names in another ledger, or a diagnostic package. There
    is no cross-pair application or fabricated ranking/result improvement.
    """
    try:
        if type(compressed) is not bool or type(doc) is not dict:
            return 'COST_SOURCE_UNREADY'
        if bucket is None:
            return _fit(doc, compressed) if any(k in doc for k in KEYS) else 'COST_SOURCE_ABSENT'
        visible = doc.get('simulation', {}).get('result_events')
        if visible is None or not bucket:
            return 'COST_SOURCE_ABSENT'  # Exact legacy/no-consumer default shape.
        if type(visible) is not list or len(visible) > MAX_EVENTS:
            return 'COST_VISIBLE_WINDOW_UNREADY'
        from executor.cost_observation_v1 import build_cost_observation_v1
        from executor.cost_feedback_projection_v1 import project_cost_observation
        wanted = {e['event_id'] for e in visible}
        costs, failed = {}, bucket.get('failed_events', 0)
        for item in bucket.get('items', []):
            if item['event']['event_id'] not in wanted:
                continue
            try:
                event = item['event']
                native = build_cost_observation_v1(round_event_id=event['event_id'],
                    native_snapshot_sha256=item['snapshot_sha256'], trade=item['trade'], orders=item['orders'],
                    source_at=item['source_at'], collected_at=doc['generated_at'], execution_mode=event.get('mode','DRYRUN'))
                cost = project_cost_observation(event, native)  # No proven source_scope.
                costs.setdefault(cost['event_id'], cost)
            except Exception:
                failed += 1
        if not costs and not failed:
            return 'COST_SOURCE_ABSENT'
        optional = {'cost_observations': list(costs.values()), 'cost_observation_status': {
            'state': 'PARTIAL_SOURCE_ONLY_WAIT_SCOPE' if failed else 'SOURCE_ONLY_WAIT_SCOPE',
            'events': len(costs), 'failed_events': failed, 'coverage': COVERAGE,
            'source_scope': 'WAITING_VERIFIED_SOURCE_CONFIGURATION', 'cost_application': 'NOT_APPLIED',
            'cross_pair_transfer': 'NOT_PERFORMED'}}
        doc.update(optional)
        return _fit(doc, compressed)
    except Exception:
        # Roll back only this optional view; preserve every original result.
        for key in KEYS:
            doc.pop(key, None)
        return 'COST_SOURCE_UNREADY'


def attach(doc, bucket, compressed=False):
    # Refit v1 FIRST even after route metadata. A larger v2 appendix must not
    # consume v1's old byte allowance or cause its rows to be removed.
    keys = ('cost_quote_observations_v2', 'cost_quote_status_v2')
    previous = {k:doc.pop(k) for k in keys if k in doc}
    state = _attach_v1(doc, bucket, compressed)
    try:
        from executor.cost_quote_status_v2 import attach as quote_attach
        quote_attach(doc, bucket, compressed, _fits, previous)
    except Exception:
        pass  # Absence/UNKNOWN costs cannot alter old source or response behavior.
    return state
