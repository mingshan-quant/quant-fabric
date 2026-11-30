"""Timestamp the existing public PIT exchangeInfo read. Only prior observations can inform a replay."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path

URL = 'https://fapi.binance.com/fapi/v1/exchangeInfo'


def receipt_path(root, target):
    if target.tzinfo is None or target.utcoffset().total_seconds() != 0 or target.microsecond:
        raise ValueError('weekly_venue_target_utc')
    path = Path(root)/'exchange-info-observations'/(target.strftime('%Y%m%dT%H%M%SZ')+'.json')
    if path.resolve() != path:
        raise ValueError('weekly_venue_receipt_path')
    return path


def observe(pit, root, target, interval, *, clock=None, read=None, attempt=None):
    """A late response keeps its actual receipt time; overlapping freezes share one receipt."""
    target = datetime.fromisoformat(target)
    path = receipt_path(root, target)
    clock = clock or (lambda: datetime.now(timezone.utc))
    read = read or pit.read_url
    if path.exists():
        return json.loads(path.read_bytes())
    if interval <= 0:
        raise ValueError('weekly_venue_sample_interval')
    offset = (target-clock()).total_seconds()
    if not 0 < offset <= interval:
        return dict(status='OUTSIDE_OBSERVATION_WINDOW', target=target.isoformat())
    captured = {}

    def timed_read(url):
        if url != URL or captured:
            raise ValueError('weekly_venue_public_source')
        started = clock()
        captured['request_utc'] = started.isoformat()
        try:
            raw = read(url)
        except OSError as error:
            headers = getattr(error, 'headers', None)
            retry = headers.get('Retry-After', '') if headers else ''
            if str(retry).isdigit():
                captured['retry_after_seconds'] = int(retry)
            raise
        finally:
            captured['received_utc'] = clock().isoformat()
        captured['response_sha256'] = hashlib.sha256(raw).hexdigest()
        return raw

    # This original nonblocking lease protects both market history and rule reads.
    # Preserve the raw exchange response and latest-manifest semantics in one place.
    observed = pit.observe_current_exchange_info(root, read=timed_read)
    if not captured:
        return dict(status='MISSED_BEFORE_REQUEST', target=target.isoformat())
    received = datetime.fromisoformat(captured['received_utc'])
    started = datetime.fromisoformat(captured['request_utc'])
    timely = 0 < (target-started).total_seconds() <= interval and started <= received <= target
    current = observed.get('state') == 'OBSERVED_CURRENT_ONLY'
    record = dict(target=target.isoformat(), interval_seconds=interval, url=URL, **captured)
    if attempt is not None:
        record['attempt'] = attempt
    if current and observed['sha256'] == captured.get('response_sha256'):
        record.update(status='OBSERVED_BEFORE_BOUNDARY' if timely else 'LATE_OR_CLOCK_INVALID',
                      original={k:observed[k] for k in ('path','bytes','sha256')})
    else:
        record.update(status='SOURCE_UNAVAILABLE', error_type=observed.get('type'),
                      http_status=observed.get('http_status'))
    # Two overlapping freezes name the same actual public observation. The
    # existing Host has one writer. An unknown prior outcome never gets backdated.
    blob = pit.original(Path(root).resolve(), pit.canonical(record) + b'\n', '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(blob['path'], path)
        pit.sync_directory(path.parent)
    except FileExistsError:
        return json.loads(path.read_bytes())
    return record


def _read_boundary(pit, root, target, symbols, interval):
    """Return only the matching, known-at-decision public filters. No inference across unobserved times."""
    path = receipt_path(root, target)
    if not path.is_file():
        return dict(status='UNKNOWN', reason='NO_BOUNDARY_OBSERVATION')
    receipt = path.read_bytes()
    recorded = Path(root)/'objects'/(hashlib.sha256(receipt).hexdigest()+'.json')
    if not recorded.is_file() or recorded.resolve() != recorded or recorded.read_bytes() != receipt:
        return dict(status='UNKNOWN', reason='BOUNDARY_RECEIPT_IDENTITY')
    row = json.loads(receipt)
    if row.get('target') != target.isoformat() or row.get('status') != 'OBSERVED_BEFORE_BOUNDARY':
        return dict(status='UNKNOWN', reason='NO_TIMELY_OBSERVATION')
    start, end = (datetime.fromisoformat(row[k]) for k in ('request_utc','received_utc'))
    if (row.get('url') != URL or interval <= 0 or row.get('interval_seconds') != interval
            or not 0 <= (target-start).total_seconds() <= interval or not start <= end <= target):
        return dict(status='UNKNOWN', reason='SAMPLE_TIME_OR_SOURCE_MISMATCH')
    pin = row['original']
    if pin.get('sha256') != row.get('response_sha256') or Path(pin['path']) != Path(root)/'objects'/(pin['sha256']+'.json'):
        return dict(status='UNKNOWN', reason='VENUE_ORIGINAL_IDENTITY')
    payload = json.loads(pit.pinned(pin))
    table = {}
    for item in payload['symbols']:
        sym = item.get('symbol')
        if sym in symbols:
            if sym in table or not isinstance(item.get('filters'),list) or not item['filters']:
                return dict(status='UNKNOWN', reason='VENUE_MEMBER_SHAPE',symbol=sym)
            table[sym] = item
    if set(table) != set(symbols):
        return dict(status='UNKNOWN', reason='MISSING_MEMBER',symbols=sorted(set(symbols)-set(table)))
    return dict(status='OBSERVED_RULES_KNOWN_AT_BOUNDARY',received_utc=row['received_utc'],
                raw_sha256=pin['sha256'],members=table,unobserved_rule_changes='UNKNOWN',
                leverage_tier_history='SEPARATE_SOURCE_REQUIRED')


def read_at_boundary(pit, root, target, symbols, interval):
    try:
        return _read_boundary(pit, root, target, symbols, interval)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return dict(status='UNKNOWN',reason='INVALID_OBSERVATION:'+type(error).__name__)


def static_rules_for(pit, root, targets, symbols, interval):
    """Bind the static SDK's venue input only for supplied and actually observed action times."""
    if not targets or not symbols:
        return dict(status='UNKNOWN', reason='ACTION_TIMES_AND_MEMBERS_REQUIRED')
    first = None
    receipts = {}
    for target in sorted(set(targets)):
        result = read_at_boundary(pit, root, target, symbols, interval)
        if result['status'] == 'UNKNOWN':
            return dict(result,target=target.isoformat())
        rules = {}
        for symbol, row in result['members'].items():
            fields = ('symbol','status','contractType','baseAsset','quoteAsset','marginAsset',
                      'pricePrecision','quantityPrecision','filters')
            if (any(key not in row for key in fields) or row['contractType'] != 'PERPETUAL'
                    or row['quoteAsset'] != 'USDT' or row['marginAsset'] != 'USDT' or row['status'] != 'TRADING'):
                return dict(status='UNKNOWN',reason='STATIC_SDK_MEMBER_UNSUPPORTED',target=target.isoformat(),symbol=symbol)
            kinds = [entry.get('filterType') for entry in row['filters'] if isinstance(entry, dict)]
            if (len(kinds) != len(row['filters']) or not all(isinstance(k, str) and k for k in kinds)
                    or len(set(kinds)) != len(kinds)):
                return dict(status='UNKNOWN', reason='INVALID_VENUE_FILTERS', target=target.isoformat(), symbol=symbol)
            filters = {entry['filterType']:entry for entry in row['filters']}
            try:
                low, high, tick = (Decimal(filters['PRICE_FILTER'][k]) for k in ('minPrice','maxPrice','tickSize'))
                floor = Decimal(filters['MIN_NOTIONAL']['notional'])
                steps = [tuple(Decimal(filters[name][k]) for k in ('minQty','maxQty','stepSize'))
                         for name in ('LOT_SIZE','MARKET_LOT_SIZE')]
                # Each explicit zero disables only its own USD-M price filter.
                valid_price = all(n.is_finite() and n >= 0 for n in (low, high, tick)) and (not high or low <= high)
                valid = valid_price and floor.is_finite() and floor > 0 and all(
                    all(n.is_finite() for n in values) and 0 < values[0] <= values[1] and values[2] > 0
                    for values in steps)
            except (KeyError, InvalidOperation, TypeError, ValueError):
                valid = False
            enums = [row.get(k) for k in ('orderTypes','timeInForce')]
            if not valid or not all(isinstance(items, list) and items and all(isinstance(v,str) and v for v in items)
                                    and len(set(items)) == len(items) for items in enums):
                return dict(status='UNKNOWN',reason='STATIC_SDK_FILTERS_INCOMPLETE',target=target.isoformat(),symbol=symbol)
            if tick == 0:
                # The venue disables this rule, but the pinned SDK still needs
                # a positive tick for price_to_precision in TICK_SIZE mode.
                return dict(status='UNKNOWN',reason='STATIC_SDK_ZERO_PRICE_TICK',target=target.isoformat(),symbol=symbol)
            # The static SDK consumes complete market records, including order types.
            rules[symbol] = dict(row, filters=sorted(row['filters'], key=lambda entry: entry['filterType']),
                                 orderTypes=sorted(row['orderTypes']), timeInForce=sorted(row['timeInForce']))
        if first is None:
            first = rules
            initial = result['members']
        elif rules != first:
            return dict(status='UNKNOWN',reason='TIME_VARYING_RULES_REQUIRE_DYNAMIC_REPLAY',target=target.isoformat())
        receipts[target.isoformat()] = result['raw_sha256']
    return dict(status='STATIC_RULES_FOR_OBSERVED_ACTIONS',receipts=receipts,members=initial,
                between_observations='UNKNOWN',leverage_tiers='SEPARATE_SOURCE_REQUIRED')


def resolve(pit, root, freeze, pin, interval, extra, now):
    """Resolve only frozen decision boundaries and named additional order/stop times."""
    plan = pit.WeeklyReplayInputs(freeze, pin)
    available = plan.terminal + timedelta(days=1)
    if now < available:
        return dict(status='WAIT_TERMINAL_DAY', available_utc=available.isoformat(), freeze_sha256=pin)
    targets = {plan.start + timedelta(weeks=i, hours=h)
               for i in range(8) for h in ((0, 1) if i < 7 else (0,))}
    for stamp in extra:
        target = datetime.fromisoformat(stamp)
        if target.tzinfo is None or target.utcoffset() != timedelta(0) or not plan.start <= target <= plan.terminal:
            return dict(status='UNKNOWN', reason='ACTION_OUTSIDE_FROZEN_WINDOW', freeze_sha256=pin)
        targets.add(target)
    evidence = static_rules_for(pit, root, targets, plan.symbols, interval)
    return dict(evidence, freeze_sha256=pin, scores_computed=False)


if __name__ == '__main__':
    import sys
    args = sys.argv[1:]
    resolving = args[:1] == ['resolve']
    if resolving:
        _, root, collector, expected, interval, freeze, freeze_pin, *extra = args
    else:
        root, collector, expected, target, interval, attempt = args
    source = Path(collector)
    if source.resolve() != source or not source.is_file() or not 0 < source.stat().st_size <= 65536:
        raise ValueError('weekly_venue_collector_path')
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('weekly_venue_collector_pin')
    from types import ModuleType
    pit = ModuleType('pinned_public_collector')
    pit.__file__ = str(source)
    exec(compile(raw, str(source), 'exec'), pit.__dict__)
    try:
        if resolving:
            result = resolve(pit, Path(root), Path(freeze), freeze_pin, int(interval), extra, datetime.now(timezone.utc))
        else:
            result = observe(pit, Path(root), target, int(interval), attempt=attempt)
    except pit.AcquisitionBusy:
        sys.exit(75)
    print(json.dumps({k:v for k,v in result.items() if k != 'original'}))
