"""Retain public rules and top-of-book originals for frozen replay decisions."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

URL = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
BOOK_URL = 'https://fapi.binance.com/fapi/v1/ticker/bookTicker'
BOOK_WINDOW_SECONDS = 5
BOOK_MAX_BYTES = 2_000_000
SOURCES = {
    'exchangeInfo': (URL, 'exchange-info-observations'),
    'bookTicker': (BOOK_URL, 'book-ticker-observations'),
}


def receipt_path(root, target, source='exchangeInfo'):
    if target.tzinfo is None or target.utcoffset().total_seconds() != 0 or target.microsecond:
        raise ValueError('weekly_venue_target_utc')
    path = Path(root)/SOURCES[source][1]/(target.strftime('%Y%m%dT%H%M%SZ')+'.json')
    if path.resolve() != path:
        raise ValueError('weekly_venue_receipt_path')
    return path


def read_book_ticker(url):
    if url != BOOK_URL:
        raise ValueError('weekly_book_public_source')
    request = Request(url, headers={'Accept':'application/json','Cache-Control':'no-cache'})
    with urlopen(request, timeout=2) as response:
        if response.geturl()!=url or response.headers.get('Content-Encoding','identity')!='identity':
            raise ValueError('weekly_book_response_source')
        return response.read(BOOK_MAX_BYTES+1)


def observe(pit, root, target, interval, *, clock=None, read=None, attempt=None, source='exchangeInfo'):
    """A late response keeps its actual receipt time; overlapping freezes share one receipt."""
    target = datetime.fromisoformat(target)
    path = receipt_path(root, target, source)
    book = source == 'bookTicker'
    endpoint = SOURCES[source][0]
    clock = clock or (lambda: datetime.now(timezone.utc))
    read = read or (read_book_ticker if book else pit.read_url)
    if path.exists():
        return json.loads(path.read_bytes())
    if interval <= 0 or book and interval != BOOK_WINDOW_SECONDS:
        raise ValueError('weekly_venue_sample_interval')
    offset = (target-clock()).total_seconds()
    if not 0 < offset <= interval:
        return dict(status='OUTSIDE_OBSERVATION_WINDOW', target=target.isoformat())
    captured = {}

    def timed_read(url):
        if url != endpoint or captured:
            raise ValueError('weekly_venue_public_source')
        started = clock()
        if book and not 0 < (target-started).total_seconds() <= interval:
            raise ValueError('weekly_book_request_outside_window')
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

    if book:
        # This immutable quote read does not take the archive-manifest lock or
        # update latest exchange rules. It must fit the short decision window.
        try:
            raw = timed_read(endpoint)
            if not 0 < len(raw) <= BOOK_MAX_BYTES or type(json.loads(raw)) is not list:
                raise ValueError('weekly_book_response_shape')
            observed = dict(pit.original(Path(root).resolve(), raw, '.json'), state='OBSERVED_CURRENT_ONLY')
        except (OSError, ValueError) as error:
            observed = dict(type=type(error).__name__, http_status=getattr(error,'code',None))
    else:
        # Preserve the old nonblocking lease and latest-manifest semantics for venue filters.
        observed = pit.observe_current_exchange_info(root, read=timed_read)
    if not captured:
        return dict(status='MISSED_BEFORE_REQUEST', target=target.isoformat())
    received = datetime.fromisoformat(captured['received_utc'])
    started = datetime.fromisoformat(captured['request_utc'])
    timely = 0 < (target-started).total_seconds() <= interval and started <= received <= target
    current = observed.get('state') == 'OBSERVED_CURRENT_ONLY'
    record = dict(target=target.isoformat(), interval_seconds=interval, url=endpoint, **captured)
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


def _read_boundary(pit, root, target, symbols, interval, source='exchangeInfo'):
    """Return only the matching, known-at-decision public filters. No inference across unobserved times."""
    path = receipt_path(root, target, source)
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
    if (row.get('url') != SOURCES[source][0] or interval <= 0 or row.get('interval_seconds') != interval
            or not 0 <= (target-start).total_seconds() <= interval or not start <= end <= target):
        return dict(status='UNKNOWN', reason='SAMPLE_TIME_OR_SOURCE_MISMATCH')
    pin = row['original']
    if pin.get('sha256') != row.get('response_sha256') or Path(pin['path']) != Path(root)/'objects'/(pin['sha256']+'.json'):
        return dict(status='UNKNOWN', reason='VENUE_ORIGINAL_IDENTITY')
    payload = json.loads(pit.pinned(pin), object_pairs_hook=unique_fields)
    if source == 'bookTicker':
        return quote_references(payload, symbols, target, end, pin['sha256'])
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


def unique_fields(items):
    value = dict(items)
    if len(value) != len(items):
        raise ValueError('duplicate_public_response_field')
    return value


def quote_references(payload, symbols, target, received, pin):
    members, invalid = {}, {}
    wanted = set(symbols)
    seen = set()
    if type(payload) is not list or not wanted:
        raise ValueError('weekly_book_response_shape')
    for row in payload:
        if not isinstance(row,dict) or row.get('symbol') not in wanted:
            continue
        symbol = row['symbol']
        if symbol in seen:
            raise ValueError('duplicate_quote_symbol')
        seen.add(symbol)
        try:
            fields = ('bidPrice','askPrice','bidQty','askQty')
            prices = [row[key] for key in fields]
            if any(type(value) is not str or len(value)>48 for value in prices):
                raise ValueError('weekly_book_decimal')
            bid, ask, bid_qty, ask_qty = map(Decimal, prices)
            if not all(n.is_finite() and n>0 for n in (bid,ask,bid_qty,ask_qty)) or bid>ask:
                raise ValueError('weekly_book_crossed_empty_or_nonfinite')
            if type(row.get('time')) is not int or not 0<row['time']<2**53:
                raise ValueError('weekly_book_clock')
            exchange = datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=row['time'])
            if not target-timedelta(seconds=BOOK_WINDOW_SECONDS)<=exchange<=received<=target:
                raise ValueError('weekly_book_stale_or_future')
        except (KeyError, ValueError, InvalidOperation, OverflowError) as error:
            invalid[symbol] = str(error)[:80]
            continue
        members[symbol] = {k:row[k] for k in (*fields,'time')}
    gaps = {symbol:'MISSING' for symbol in sorted(wanted-seen)} | invalid
    return dict(status='PARTIAL_TOP_OF_BOOK' if gaps else 'OBSERVED_TOP_OF_BOOK',
                reference_only=True,received_utc=received.isoformat(),
                raw_sha256=pin,members=members,gaps=gaps)


def read_quotes_at_boundary(pit, root, target, symbols):
    try:
        return _read_boundary(pit, root, target, symbols, BOOK_WINDOW_SECONDS, 'bookTicker')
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
        root, collector, expected, target, interval, attempt, *requested = args
        if requested not in ([], ['bookTicker']):
            raise ValueError('weekly_venue_source')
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
            result = observe(pit, Path(root), target, int(interval), attempt=attempt,
                             source=requested[0] if requested else 'exchangeInfo')
    except pit.AcquisitionBusy:
        sys.exit(75)
    print(json.dumps({k:v for k,v in result.items() if k != 'original'}))
