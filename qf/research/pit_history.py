"""Resumable public USD-M history input acquisition for the existing research loop.

Archive presence is not point-in-time trading eligibility. Retired symbols and
unknown contract types remain in the inventory; neither exchangeInfo today nor
an archive filename promotes PIT_UNIVERSE. No orders, daemon or second queue.

Run with ``python -m producer.pit_history --help``. Raw archives, SHA256 sidecars,
listing pages and exact funding event clocks survive native-data projection.
Use init --price-features to collect supplemental index and premium candles
for research. The default archive types and native exports are unchanged.
Official format: https://github.com/binance/binance-public-data
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import fcntl
import gzip
import hashlib
import io
from itertools import islice
import json
import math
import os
from pathlib import Path
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile


ARCHIVE = 'https://data.binance.vision/'
INDEX = 'https://s3-ap-northeast-1.amazonaws.com/data.binance.vision'
KINDS = ('klines', 'markPriceKlines', 'fundingRate')
PRICE_FEATURE_KINDS = ('indexPriceKlines', 'premiumIndexKlines')
PREFIXES = tuple('data/futures/um/' + period + '/' + kind + '/'
                 for period in ('monthly', 'daily') for kind in KINDS
                 if not (period == 'daily' and kind == 'fundingRate'))
LIMIT = 64 * 1024 * 1024  # I/O bound, not a research-universe size limit.
# Official archives include Unicode symbols (for example 币安人生USDT).
# Validate one path component rather than silently imposing an ASCII coin list.
SYMBOL = re.compile(r'[^\x00-\x20/\\.]{1,128}')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def clock(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None or t.utcoffset() != timedelta(0):
        raise ValueError('pit_utc_required')
    return int(t.timestamp() * 1000)


def read_url(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        raw = response.read(LIMIT + 1)
    if not 0 < len(raw) <= LIMIT:
        raise ValueError('pit_response_bound')
    return raw


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('wb') as stream:
        stream.write(canonical(value) + b'\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def original(root, raw, suffix):
    key = digest(raw)
    path = Path(root) / 'objects' / (key + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not os.path.lexists(path):
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.pit-original-', delete=False) as stream:
            staged = Path(stream.name)
            try:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
                try:
                    os.link(staged, path)
                except FileExistsError:
                    pass
            finally:
                staged.unlink()
    if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
        raise ValueError('pit_original_changed')
    sync_directory(path.parent)
    return dict(path=str(path.resolve()), bytes=len(raw), sha256=key)


def pinned(pin):
    path = Path(pin['path'])
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError('pit_pin_path')
    raw = path.read_bytes()
    if len(raw) != pin['bytes'] or digest(raw) != pin['sha256']:
        raise ValueError('pit_pin_changed')
    return raw


class AcquisitionBusy(BlockingIOError):
    """The original nonblocking lease belongs to another operation."""


@contextmanager
def locked(root):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.acquire.lock').open('a') as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise AcquisitionBusy('PIT_ACQUIRE_BUSY') from error
        yield root


def recover_task(folder, key, task):
    """One overwriteable progress receipt per archive; not periodic backups.

    Raw content-addressed originals remain the evidence. This small checkpoint
    lets a killed batch reuse them before its one manifest write has completed.
    """
    path = folder / 'receipts' / (digest(key.encode()) + '.json')
    if path.exists():
        saved = json.loads(path.read_bytes())
        if (saved['key'] != key or any(saved['task'].get(k) != task.get(k)
                for k in ('symbol', 'kind', 'start_ms', 'end_ms', 'repairs_monthly'))):
            raise ValueError('pit_checkpoint_identity')
        task.update(saved['task'])
    return path


def load_manifest(root, *, recover=False):
    folder = Path(root).resolve()
    state = json.loads((folder / 'manifest.json').read_bytes())
    if recover:
        for key, task in state['tasks'].items():
            if task['state'] != 'ACQUIRED':
                recover_task(folder, key, task)
    return state


def initialize(root, start, end, *, candle_archive='monthly', price_features=()):
    left, right = clock(start), clock(end)
    if left >= right or left % 86400000 or right % 86400000:
        raise ValueError('pit_closed_utc_days')
    if candle_archive not in ('monthly', 'daily'):
        raise ValueError('pit_archive_period')
    config = dict(start=start, end=end, timeframe='1h', candle_archive=candle_archive,
                  discovery=list(PREFIXES), membership='DEFER_NOT_FAILED')
    features = tuple(price_features)
    if len(features) != len(set(features)) or any(k not in PRICE_FEATURE_KINDS for k in features):
        raise ValueError('pit_price_features')
    if features:
        config['price_features'] = sorted(features)
    with locked(root) as folder:
        path = folder / 'manifest.json'
        if path.exists():
            state = json.loads(path.read_bytes())
            if state['config'] != config:
                raise ValueError('pit_resume_configuration_changed')
            return state
        state = dict(schema='QF_PIT_HISTORY_ACQUISITION_V1', config=config,
                     indexes={p:dict(done=False, token=None, pages=[]) for p in PREFIXES},
                     symbols={}, tasks={}, exchange_info=None, scope='INPUT_ACQUISITION_ONLY',
                     qualification='NOT_GRANTED')
        atomic(path, state)
        return state


def listing(raw, prefix):
    root = ET.fromstring(raw)
    ns = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
    if root.findtext('s:Prefix', namespaces=ns) != prefix:
        raise ValueError('pit_index_prefix')
    values = []
    for node in root.findall('s:CommonPrefixes/s:Prefix', ns):
        value = node.text or ''
        symbol = value[len(prefix):-1]
        if not value.startswith(prefix) or not value.endswith('/') or not SYMBOL.fullmatch(symbol):
            raise ValueError('pit_index_symbol')
        values.append(symbol)
    truncated = root.findtext('s:IsTruncated', namespaces=ns)
    token = root.findtext('s:NextContinuationToken', namespaces=ns)
    if truncated not in ('true', 'false') or truncated == 'true' and not token:
        raise ValueError('pit_index_pagination')
    return values, token if truncated == 'true' else None


def discover(root, *, requests=16, read=read_url):
    """Every prefix page is durable; an interrupted run resumes the same token."""
    if type(requests) is not int or requests < 1:
        raise ValueError('pit_request_budget')
    with locked(root) as folder:
        path = folder / 'manifest.json'
        state = json.loads(path.read_bytes())
        used = 0
        for prefix, progress in state['indexes'].items():
            while not progress['done'] and used < requests:
                query = {'list-type': 2, 'prefix': prefix, 'delimiter': '/', 'max-keys': 1000}
                if progress['token']:
                    query['continuation-token'] = progress['token']
                url = INDEX + '?' + urllib.parse.urlencode(query)
                used += 1
                try:
                    raw = read(url)
                    symbols, token = listing(raw, prefix)
                    if token is not None and token == progress['token']:
                        raise ValueError('pit_index_cursor_stalled')
                    pin = original(folder, raw, '.xml')
                except Exception as error:
                    progress['error'] = dict(url=url, type=type(error).__name__, reason=str(error),
                                            http_status=getattr(error, 'code', None))
                    atomic(path, state)
                    return summary(state)
                for symbol in symbols:
                    item = state['symbols'].setdefault(symbol, dict(archive_prefixes=[],
                        contract_type='UNKNOWN', pit_eligibility='DEFER_NOT_FAILED'))
                    if prefix not in item['archive_prefixes']:
                        item['archive_prefixes'].append(prefix)
                progress['pages'].append(dict(url=url, **pin))
                progress.update(token=token, done=token is None)
                progress.pop('error', None)
                atomic(path, state)
        if all(p['done'] for p in state['indexes'].values()) and not state['tasks']:
            state['tasks'] = plan_tasks(state)
            atomic(path, state)
        return summary(state)


def observe_current_exchange_info(root, *, read=read_url):
    """Snapshot current metadata; explicitly never backdate its trading status."""
    url = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
    with locked(root) as folder:
        path = folder / 'manifest.json'
        state = json.loads(path.read_bytes())
        try:
            raw = read(url)
            data = json.loads(raw)
            if type(data.get('symbols')) is not list:
                raise ValueError('pit_exchange_info_schema')
            pin = original(folder, raw, '.json')
            for row in data['symbols']:
                symbol = row.get('symbol')
                if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol):
                    raise ValueError('pit_exchange_info_symbol')
                if row.get('contractType') in ('PERPETUAL', 'TRADIFI_PERPETUAL'):
                    state['symbols'].setdefault(symbol, dict(archive_prefixes=[],
                        contract_type='UNKNOWN', pit_eligibility='DEFER_NOT_FAILED'))
                if symbol in state['symbols']:
                    state['symbols'][symbol]['current_metadata'] = row
                    state['symbols'][symbol]['contract_type'] = row.get('contractType', 'UNKNOWN')
            state['exchange_info'] = dict(url=url, state='OBSERVED_CURRENT_ONLY', **pin)
            if all(p['done'] for p in state['indexes'].values()):
                for key, task in plan_tasks(state).items():
                    state['tasks'].setdefault(key, task)
        except Exception as error:
            state['exchange_info'] = dict(url=url, state='UNAVAILABLE', type=type(error).__name__,
                                         reason=str(error), http_status=getattr(error, 'code', None))
        atomic(path, state)
        return state['exchange_info']


def periods(start, end, period):
    left = datetime.fromtimestamp(start / 1000, timezone.utc)
    right = datetime.fromtimestamp(end / 1000, timezone.utc)
    at = left.replace(day=1) if period == 'monthly' else left
    while at < right:
        after = ((at.replace(day=28) + timedelta(days=4)).replace(day=1)
                 if period == 'monthly' else at + timedelta(days=1))
        yield at.strftime('%Y-%m' if period == 'monthly' else '%Y-%m-%d'), max(start, int(at.timestamp()*1000)), min(end, int(after.timestamp()*1000))
        at = after


def plan_tasks(state):
    config = state['config']
    tasks = {}
    for symbol in sorted(state['symbols']):
        for kind in (*KINDS, *config.get('price_features', ())):
            period = 'monthly' if kind == 'fundingRate' else config['candle_archive']
            for stamp, start, end in periods(clock(config['start']), clock(config['end']), period):
                stem = ('fundingRate' if kind == 'fundingRate' else config['timeframe'])
                prefix = f'data/futures/um/{period}/{kind}/{symbol}/'
                if kind != 'fundingRate':
                    prefix += config['timeframe'] + '/'
                key = prefix + f'{symbol}-{stem}-{stamp}.zip'
                tasks[key] = dict(symbol=symbol, kind=kind, start_ms=start, end_ms=end, state='PENDING')
    return tasks


def daily_repairs(key, task):
    """Only day objects touched by gaps in an observed, nonempty monthly candle file."""
    if (not key.startswith('data/futures/um/monthly/') or task['kind'] == 'fundingRate'
            or task['state'] != 'ACQUIRED' or not task['coverage']['rows']):
        return {}
    symbol, kind = task['symbol'], task['kind']
    repairs = {}
    for left, right in task['coverage']['gaps']:
        first_day = left - left % 86400000
        for stamp, start, _ in periods(first_day, right, 'daily'):
            daily = f'data/futures/um/daily/{kind}/{symbol}/1h/{symbol}-1h-{stamp}.zip'
            # Keep the whole day in range, including the existing hours needed
            # to check that archive overlaps still agree.
            repairs[daily] = dict(symbol=symbol, kind=kind, state='PENDING', repairs_monthly=key,
                start_ms=max(start, task['start_ms']), end_ms=min(start + 86400000, task['end_ms']))
    return repairs


def decode_archive(raw, key, task):
    """Validate actual CSV rows; no fake empty data and no fixed funding clock."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        expected = Path(key).name.removesuffix('.zip') + '.csv'
        if archive.namelist() != [expected] or archive.getinfo(expected).file_size > LIMIT:
            raise ValueError('pit_archive_members_or_bound')
        body = archive.read(expected)
    rows, previous, total = [], -1, 0
    funding = task['kind'] == 'fundingRate'
    price_feature = task['kind'] in PRICE_FEATURE_KINDS
    signed_price = task['kind'] == 'premiumIndexKlines'
    for columns in csv.reader(io.StringIO(body.decode('utf-8-sig'))):
        if columns and columns[0] in ('open_time', 'calc_time'):
            if total:
                raise ValueError('pit_repeated_header')
            continue
        if len(columns) != (3 if funding else 12):
            raise ValueError('pit_archive_columns')
        stamp = int(columns[0])
        numbers = [float(v) for v in columns[1:3 if funding else 6]]
        if (stamp <= previous or any(not math.isfinite(v) for v in numbers)
                or (funding and numbers[0] <= 0)
                or (not funding and (stamp % 3600000 or numbers[4] < 0
                                    or (not signed_price and min(numbers[:4]) <= 0)))):
            raise ValueError('pit_archive_values_or_clock')
        if price_feature:
            opened, high, low, closed = map(Decimal, columns[1:5])
            if not low <= min(opened, closed) <= max(opened, closed) <= high or int(columns[6]) != stamp + 3599999:
                raise ValueError('pit_feature_ohlc_or_close_clock')
        previous = stamp
        total += 1
        if task['start_ms'] <= stamp < task['end_ms']:
            # Raw numeric text preserves precision; all funding timestamps survive.
            rows.append([stamp, *columns[1:3 if funding else 6]])
    stamps = [row[0] for row in rows]
    report = dict(raw_rows=total, rows=len(rows), first_ms=stamps[0] if stamps else None,
                  last_ms=stamps[-1] if stamps else None, gaps=[])
    if funding:
        report.update(interval_hours_observed=sorted({row[1] for row in rows}),
                      settlement_mark='MISSING_ARCHIVE_HAS_NO_SETTLEMENT_MARK',
                      event_coverage='UNKNOWN_NO_FIXED_8H_ASSUMPTION')
    else:
        previous = task['start_ms'] - 3600000
        for stamp in stamps + [task['end_ms']]:
            if stamp > previous + 3600000:
                report['gaps'].append([previous + 3600000, stamp])
            previous = stamp
    return rows, report


def _download_archive(key, read):
    """Workers return source bytes or the original error, without touching state."""
    try:
        url = ARCHIVE + urllib.parse.quote(key, safe='/')
        checksum = read(url + '.CHECKSUM')
        declared = checksum.decode('utf-8').split()
        if (len(declared) != 2 or not re.fullmatch('[0-9a-fA-F]{64}', declared[0])
                or Path(declared[1].lstrip('*')).name != Path(key).name):
            raise ValueError('pit_checksum_schema')
        raw = read(url)
        if digest(raw) != declared[0].lower():
            raise ValueError('pit_checksum_mismatch')
        return checksum, raw
    except Exception as error:
        return error


def _validate_closed_day(raw, kind, symbol, left, right):
    rows = json.loads(raw)
    if type(rows) is not list or not rows:
        raise ValueError('pit_day_no_original_rows')
    hour = 3_600_000
    if kind == 'fundingRate':
        # One short page (limit 200) is complete for the requested range.
        clocks = []
        for row in rows:
            if (type(row) is not dict or row.get('symbol') != symbol
                    or type(row.get('fundingTime')) is not int or not left <= row['fundingTime'] < right
                    or row.get('rateType') not in ('Regular', 'Special')
                    or not Decimal(row['fundingRate']).is_finite() or not Decimal(row['markPrice']).is_finite()
                    or Decimal(row['markPrice']) <= 0):
                raise ValueError('pit_day_settlement_original')
            clocks.append((row['fundingTime'], row['rateType']))
        if len(rows) >= 200 or len(set(clocks)) != len(rows) or sorted(t for t, _ in clocks) != [t for t, _ in clocks]:
            raise ValueError('pit_day_settlement_coverage')
    else:
        stamps = range(left, right, hour)
        if len(rows) != len(stamps):
            raise ValueError('pit_day_candle_coverage')
        for stamp, row in zip(stamps, rows):
            if (type(row) is not list or len(row) != 12 or type(row[0]) is not int or row[0] != stamp
                    or type(row[6]) is not int or row[6] != stamp + hour - 1):
                raise ValueError('pit_day_candle_clock')
            opened, high, low, close, volume = map(Decimal, row[1:6])
            if (not all(v.is_finite() for v in (opened, high, low, close, volume))
                    or not 0 < low <= min(opened, close) <= max(opened, close) <= high or volume < 0):
                raise ValueError('pit_day_candle_values')
    return len(rows)


def _closed_day_bounds(day, now):
    if (not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) or now.tzinfo is None
            or date.fromisoformat(day) >= now.astimezone(timezone.utc).date()):
        raise ValueError('pit_day_not_closed_utc')
    left = clock(day + 'T00:00:00Z')
    return left, left + 86_400_000


def _closed_day_url(kind, symbol, left, right):
    query = dict(symbol=symbol, startTime=left, endTime=right-1, limit=200 if kind == 'fundingRate' else 24)
    if kind != 'fundingRate':
        query['interval'] = '1h'
    return 'https://fapi.binance.com/fapi/v1/' + kind + '?' + urllib.parse.urlencode(query)


def closed_day_receipt(root, day, symbol, *, now=None):
    """Bind the public source identities without opening a sealed price or funding page."""
    folder = Path(root).resolve()
    left, right = _closed_day_bounds(day, datetime.now(timezone.utc) if now is None else now)
    if not SYMBOL.fullmatch(symbol):
        raise ValueError('pit_day_symbols')
    target = folder / 'closed-days' / day / (symbol + '.json')
    expected = dict(schema='QF_PIT_CLOSED_DAY_V1', symbol=symbol, start_ms=left, end_ms=right)
    if target.resolve() != target:
        raise ValueError('pit_day_receipt_path')
    try:
        wire = target.read_bytes()
    except FileNotFoundError:
        return None
    receipt = json.loads(wire)
    if (not isinstance(receipt, dict) or receipt.get('identity') != expected
            or not isinstance(receipt.get('originals'), dict) or set(receipt['originals']) != set(KINDS)):
        raise ValueError(f'pit_day_receipt_identity:{day}:{symbol}')
    for kind, pin in receipt['originals'].items():
        if (Path(pin['path']) != folder / 'objects' / (pin['sha256'] + '.json')
                or not re.fullmatch(r'[0-9a-f]{64}', pin['sha256'])
                or pin['url'] != _closed_day_url(kind, symbol, left, right)):
            raise ValueError('pit_day_original_scope')
    return receipt['originals'], digest(wire)


def read_closed_day(root, day, symbol, *, now=None):
    """Verify the actual pages of the indexed day before making values available."""
    observed = datetime.now(timezone.utc) if now is None else now
    header = closed_day_receipt(root, day, symbol, now=observed)
    if header is None:
        return None
    originals, identity = header
    left, right = _closed_day_bounds(day, observed)
    pages = {}
    for kind, pin in originals.items():
        raw = pinned(pin)
        if _validate_closed_day(raw, kind, symbol, left, right) != pin['rows']:
            raise ValueError('pit_day_receipt_rows')
        pages[kind] = json.loads(raw)
    return pages, identity



class WeeklyReplayInputs:
    """Index original day receipts for a pinned pair comparison; never read market values."""

    def __init__(self, freeze, pin):
        if not re.fullmatch('[a-f0-9]{64}', pin) or freeze.resolve() != freeze:
            raise ValueError('weekly_replay_freeze_path')
        if not 0 < freeze.stat().st_size <= 65536:
            raise ValueError('weekly_replay_freeze_size')
        raw = freeze.read_bytes()
        if digest(raw) != pin:
            raise ValueError('weekly_replay_freeze_changed')
        doc = json.loads(raw)
        def utc(stamp):
            return datetime.fromtimestamp(clock(stamp) / 1000, timezone.utc)
        if doc.get('schema') == 'R1935_FOUR_CROSS_ZERO_PROSPECTIVE':
            start, terminal = utc(doc['start']), utc(doc['terminal_open'])
            warmup = utc(doc['warmup_start'])
            self.symbols = doc['pool']
            recipes = [entry['cell'] for entry in doc['cells']]
        elif doc.get('status') == 'PROSPECTIVE_COMPARISON_SPEC_FROZEN_AHEAD_OF_FIRST_OBSERVATION':
            data = doc['data']
            start, terminal = map(utc, data['comparison'])
            warmup = utc(data['warmup_start'])
            self.symbols = data['fixed_30_constituents']
            recipes = doc['evaluation']['recipes']
        else:
            raise ValueError('weekly_replay_unknown_freeze')
        if (not warmup < start or not utc(doc['registered_utc']) < start
                or start.weekday() != 2 or start != start.replace(hour=0, minute=0, second=0, microsecond=0)
                or terminal != start + timedelta(weeks=7)
                or not isinstance(self.symbols, list) or not self.symbols
                or len(self.symbols) != len(set(self.symbols)) or not all(SYMBOL.fullmatch(s) for s in self.symbols)
                or not recipes or len(set(map(canonical, recipes))) != len(recipes)
                or not all(isinstance(cell, list) and len(cell) == 5 and cell[3] == 168 for cell in recipes)):
            raise ValueError('weekly_replay_frozen_window')
        self.identity = pin
        self.warmup = warmup
        self.start = start
        self.terminal = terminal
        self.recipes = recipes
        self.recipes_sha256 = digest(canonical(recipes))
        self.stages = [('WARMUP', warmup), ('FIRST_DECISION', start)]
        self.stages.extend(('HOLDING_' + str(i), start + timedelta(weeks=i)) for i in range(1, 8))

    def observe(self, root, now):
        """At most one new stage per call. Restart from original linked receipts."""
        return self._index(root, now, None)

    def _index(self, root, now, indexed_days):
        previous = None
        first_day = self.warmup.date()
        for stage, boundary in self.stages:
            # The terminal open is packaged in a full UTC-day receipt. The later
            # hours share its identity but are outside the frozen price window.
            available = datetime.combine(boundary.date() + timedelta(days=1), datetime.min.time(), timezone.utc)
            intent = dict(freeze_sha256=self.identity, recipes_sha256=self.recipes_sha256, stage=stage,
                          first_day=first_day.isoformat(), last_day=boundary.date().isoformat(),
                          warmup=self.warmup.isoformat(), decision_start=self.start.isoformat(),
                          boundary=boundary.isoformat(), terminal=self.terminal.isoformat(),
                          available_utc=available.isoformat(), previous_receipt_sha256=previous)
            if now < available:
                return dict(status='WAIT_CLOSED_UTC_DAY', next_stage=stage, available_utc=available.isoformat(),
                            latest_receipt_sha256=previous)
            path = root/'weekly-replay-inputs'/self.identity/(stage + '.json')
            if path.resolve() != path:
                raise ValueError('weekly_replay_receipt_path')
            if not path.exists():
                if indexed_days is not None:
                    raise ValueError('weekly_replay_stage_not_indexed:' + stage)
                days = {}
                day = first_day
                while day <= boundary.date():
                    label = day.isoformat()
                    members = {}
                    for symbol in self.symbols:
                        header = closed_day_receipt(root, label, symbol, now=now)
                        if header is None:
                            return dict(status='WAIT_INPUT_RECEIPT', coverage='UNKNOWN', next_stage=stage,
                                        day=label, symbol=symbol, latest_receipt_sha256=previous)
                        members[symbol] = header[1]
                    days[label] = digest(canonical(members))
                    day += timedelta(days=1)
                record = dict(intent=intent, day_members_sha256=days)
                with locked(root):
                    if path.exists():
                        if json.loads(path.read_bytes()) != record:
                            raise ValueError('weekly_replay_existing_identity_changed')
                    else:
                        atomic(path, record)
                observed = digest(path.read_bytes())
                return dict(status='TERMINAL_INPUTS_INDEXED' if boundary == self.terminal else 'INPUTS_INDEXED',
                            stage=stage, latest_receipt_sha256=observed, receipt=str(path))
            raw = path.read_bytes()
            receipt = json.loads(raw)
            days = receipt['day_members_sha256']
            expected_dates = {(first_day + timedelta(days=i)).isoformat()
                              for i in range((boundary.date() - first_day).days + 1)}
            if (receipt['intent'] != intent or set(days) != expected_dates
                    or not all(re.fullmatch('[a-f0-9]{64}', value) for value in days.values())):
                raise ValueError('weekly_replay_previous_receipt_changed')
            if indexed_days is not None:
                indexed_days.update(days)
            previous = digest(raw)
            first_day = boundary.date() + timedelta(days=1)
        return dict(status='TERMINAL_INPUTS_INDEXED', stage=stage,
                    latest_receipt_sha256=previous, receipt=str(path))


    def terminal_inputs(self, root, now):
        """Yield verified symbol-days only after terminal-day close; commit a stream only on END."""
        if now < self.terminal + timedelta(days=1):
            raise ValueError('weekly_replay_terminal_not_mature')
        indexed = {}
        done = self._index(root, now, indexed)
        lower = clock(self.warmup.isoformat())
        upper = clock(self.terminal.isoformat())
        yield dict(type='BEGIN', freeze_sha256=self.identity, terminal_receipt_sha256=done['latest_receipt_sha256'],
                   recipes=self.recipes, symbols=self.symbols, warmup_utc=self.warmup.isoformat(),
                   decision_start_utc=self.start.isoformat(), terminal_utc=self.terminal.isoformat(),
                   venue_rules='REQUIRE_SEPARATE_TIME_MATCHED_SOURCE', scores_computed=False)
        for day, bound in sorted(indexed.items()):
            members = {}
            rows = []
            for symbol in self.symbols:
                record = read_closed_day(root, day, symbol, now=now)
                if record is None:
                    raise ValueError('weekly_replay_indexed_source_missing:' + day + ':' + symbol)
                pages, members[symbol] = record
                # A full terminal-hour candle contains prices from after the
                # experiment. Return only the two opening prices at that boundary.
                terminal_open = {}
                data = {}
                for kind in ('klines', 'markPriceKlines'):
                    data[kind] = [row for row in pages[kind] if lower <= row[0] < upper]
                    terminal_open.update({kind:row[1] for row in pages[kind] if row[0] == upper})
                data['fundingRate'] = [row for row in pages['fundingRate'] if lower <= row['fundingTime'] <= upper]
                rows.append(dict(type='SYMBOL_DAY', day=day, symbol=symbol, receipt_sha256=members[symbol],
                                 pages=data, terminal_open=terminal_open))
            if digest(canonical(members)) != bound:
                raise ValueError('weekly_replay_indexed_day_changed:' + day)
            yield from rows
        yield dict(type='END', freeze_sha256=self.identity, terminal_receipt_sha256=done['latest_receipt_sha256'],
                   symbol_days=len(indexed) * len(self.symbols))


def _closed_day(folder, day, symbols, read, *, now=None):
    now = datetime.now(timezone.utc) if now is None else now
    left, right = _closed_day_bounds(day, now)
    if not symbols or len(set(symbols)) != len(symbols) or any(not SYMBOL.fullmatch(s) for s in symbols):
        raise ValueError('pit_day_symbols')
    statuses = {}
    for symbol in symbols:
        target = folder / 'closed-days' / day / (symbol + '.json')
        expected = dict(schema='QF_PIT_CLOSED_DAY_V1', symbol=symbol, start_ms=left, end_ms=right)
        if read_closed_day(folder, day, symbol, now=now) is not None:
            statuses[symbol] = {'state': 'ACQUIRED', 'reused': True}
            continue
        pins = {}
        for kind in KINDS:
            url = _closed_day_url(kind, symbol, left, right)
            try:
                raw = read(url)
                count = _validate_closed_day(raw, kind, symbol, left, right)
            except (ValueError, TypeError, InvalidOperation, KeyError, OSError) as error:
                statuses[symbol] = dict(state='DEFERRED', kind=kind, error=type(error).__name__,
                                        http_status=getattr(error, 'code', None))
                # A rate-limit response applies to the venue, not just this symbol.
                if getattr(error, 'code', None) in (418, 429):
                    headers = getattr(error, 'headers', None)
                    header = headers.get('Retry-After', '') if headers is not None else ''
                    if re.fullmatch(r'[0-9]{1,12}', header):
                        statuses[symbol]['retry_after_seconds'] = int(header)
                    return dict(day=day, complete=False, symbols=statuses)
                break
            pins[kind] = dict(original(folder, raw, '.json'), rows=count, url=url)
        else:
            atomic(target, dict(identity=expected, originals=pins, qualification='NOT_GRANTED'))
            statuses[symbol] = {'state': 'ACQUIRED', 'reused': False}
    return dict(day=day, complete=all(row['state'] == 'ACQUIRED' for row in statuses.values()), symbols=statuses)


def collect_closed_day(root, day, symbols, *, read=read_url, now=None):
    with locked(root) as folder:
        return _closed_day(folder, day, symbols, read, now=now)


def collect(root, *, files=8, symbols=None, retry=False, read=read_url, workers=1, batches=1, record=None,
            closed_day=None, closed_day_symbols=None):
    """Run a bounded number of batches, committing each to the original manifest."""
    if type(files) is not int or files < 1:
        raise ValueError('pit_file_budget')
    if type(workers) is not int or workers < 1:
        raise ValueError('pit_worker_budget')
    if type(batches) is not int or batches < 1:
        raise ValueError('pit_batch_budget')
    if retry and batches != 1:
        raise ValueError('pit_retry_is_single_batch')
    if record is not None and batches == 1:
        raise ValueError('pit_host_receipt_requires_batches')
    reports = []
    with locked(root) as folder:
        path = folder / 'manifest.json'
        daily = None if closed_day is None else _closed_day(folder, closed_day, closed_day_symbols, read)
        before = digest(path.read_bytes()) if batches > 1 else None
        for _ in range(batches):
            result, outcomes = _collect_batch(folder, files=files, symbols=symbols, retry=retry,
                                              read=read, workers=min(workers, files),
                                              group_markets=record is not None)
            if batches == 1:
                return result if daily is None else dict(result, closed_day=daily)
            reports.append(outcomes)
            if outcomes.get('RETRYABLE_ERROR') or sum(outcomes.values()) < files:
                break
        after = digest(path.read_bytes())
        report = dict(result, batches=reports, manifest_before_sha256=before, manifest_after_sha256=after)
        if daily is not None:
            report['closed_day'] = daily
        if record is not None:
            record(report)
        return report


def _collect_batch(folder, *, files, symbols, retry, read, workers, group_markets):
    outcomes = {}
    selected = set(symbols) if symbols else None
    path = folder / 'manifest.json'
    state = json.loads(path.read_bytes())
    if not all(p['done'] for p in state['indexes'].values()):
        raise ValueError('pit_discovery_incomplete')
    if selected and not selected <= state['symbols'].keys():
        raise ValueError('pit_unknown_selection')

    tasks = state['tasks'].items()
    if group_markets:
        # The manifest sorts archive paths by kind. For bounded Host passes,
        # keep the funding, candles and marks for each market together.
        tasks = sorted(tasks, key=lambda item: (item[1]['symbol'], item[1]['start_ms'], item[0]))

    def pending():
        for key, task in tasks:
            if (selected and task['symbol'] not in selected) or task['state'] == 'ACQUIRED':
                continue
            receipt = recover_task(folder, key, task)
            if task['state'] != 'ACQUIRED' and (task['state'] == 'PENDING' or retry):
                yield key, task, receipt

    ready = islice(pending(), files)
    with (ThreadPoolExecutor(max_workers=workers) if workers > 1 else nullcontext()) as pool:
        # Limit in-flight archive bodies to one chunk, even for a large file budget.
        while batch := list(islice(ready, workers)):
            keys = (item[0] for item in batch)
            results = (pool.map(lambda key: _download_archive(key, read), keys) if pool
                       else (_download_archive(key, read) for key in keys))
            for (key, task, receipt), downloaded in zip(batch, results):
                task['attempts'] = task.get('attempts', 0) + 1
                try:
                    if isinstance(downloaded, Exception):
                        raise downloaded
                    checksum, raw = downloaded
                    rows, report = decode_archive(raw, key, task)
                    task.update(state='ACQUIRED', originals=dict(archive=original(folder, raw, '.zip'),
                        checksum=original(folder, checksum, '.CHECKSUM')),
                        selected=original(folder, canonical(rows), '.json'), coverage=report)
                    task.pop('error', None)
                except Exception as error:
                    task.update(state='MISSING' if isinstance(error, urllib.error.HTTPError) and error.code == 404 else 'RETRYABLE_ERROR',
                                error=dict(type=type(error).__name__, reason=str(error),
                                           http_status=getattr(error, 'code', None)))
                    task['failed_attempts'] = task.get('failed_attempts', 0) + 1
                    task['last_failure'] = task['error']
                atomic(receipt, dict(key=key, task=task))
                outcome = task['state']
                outcomes[outcome] = outcomes.get(outcome, 0) + 1
    # Leave replacement originals and counters in the same task ledger.
    repairs = {daily: candidate for key, task in state['tasks'].items()
               if not selected or task['symbol'] in selected
               for daily, candidate in daily_repairs(key, task).items()}
    for key, task in repairs.items():
        state['tasks'].setdefault(key, task)
    # Rehash completed data at export/consumer use, not before every next
    # download batch. Rewrite this potentially large index only once/batch.
    atomic(path, state)
    return summary(state), outcomes


def summary(state):
    counts = {}
    for task in state['tasks'].values():
        counts[task['state']] = counts.get(task['state'], 0) + 1
    return dict(scope=state['scope'], symbol_count=len(state['symbols']),
                enumeration_complete=all(p['done'] for p in state['indexes'].values()),
                listing_pages=sum(len(p['pages']) for p in state['indexes'].values()),
                tasks=counts, expected_tasks=len(state['tasks']),
                bytes_acquired=sum(t['originals']['archive']['bytes'] for t in state['tasks'].values() if t['state']=='ACQUIRED'),
                qualification='NOT_GRANTED', pit_eligibility='DEFER_NOT_FAILED',
                settlement_mark='REQUIRES_EXACT_FUNDING_API_OR_OTHER_ORIGINAL')


def archive_rows(task):
    for pin in task['originals'].values():
        pinned(pin)
    return json.loads(pinned(task['selected']))


def native_archive_rows(key, task, all_tasks, failure):
    if task['state'] != 'ACQUIRED' or not task['coverage']['rows']:
        raise ValueError(failure)
    rows = archive_rows(task)
    if not task['coverage']['gaps']:
        return rows
    # The monthly payload and its gap report remain untouched. Only its
    # declared daily alternates may complete the requested hours.
    by_hour = {row[0]: row for row in rows}
    if len(by_hour) != len(rows):
        raise ValueError('pit_native_duplicate_timestamp')
    repairs = daily_repairs(key, task)
    if not repairs:
        raise ValueError(failure)
    for daily, expected in repairs.items():
        alternate = all_tasks.get(daily)
        if (alternate is None or alternate['state'] != 'ACQUIRED'
                or any(alternate.get(k) != expected[k] for k in
                       ('symbol', 'kind', 'repairs_monthly', 'start_ms', 'end_ms'))):
            raise ValueError(failure)
        for row in archive_rows(alternate):
            hour = row[0]
            if hour not in by_hour:
                by_hour[hour] = row
            elif tuple(map(Decimal, by_hour[hour])) != tuple(map(Decimal, row)):
                raise ValueError('pit_native_daily_overlap_conflict')
    needed = range(task['start_ms'], task['end_ms'], 3600000)
    if len(by_hour) != len(needed) or any(hour not in by_hour for hour in needed):
        raise ValueError(failure)
    return [by_hour[hour] for hour in needed]


def _native_symbol(state, pair, window_end):
    if not re.fullmatch(r'[A-Z0-9]{1,24}/USDT:USDT', pair):
        raise ValueError('pit_existing_native_market_not_supported')
    symbol = pair.split('/')[0] + 'USDT'
    market = state['symbols'].get(symbol)
    if market is None:
        raise ValueError('pit_export_unknown_symbol')
    metadata = market.get('current_metadata', {})
    delivery = metadata.get('deliveryDate')
    if (market.get('contract_type') == 'PERPETUAL'
            and metadata.get('status') in {'SETTLING', 'DELIVERED'}
            and type(delivery) is int and 0 < delivery < window_end):
        raise ValueError('pit_native_beyond_recorded_delivery:' + symbol)
    return symbol


def _native_archive_window(state, symbol, kind, end, *, start=None):
    tasks = [(key, task) for key, task in state['tasks'].items()
             if task['symbol'] == symbol and task['kind'] == kind and 'repairs_monthly' not in task
             and task['start_ms'] < end and (start is None or task['end_ms'] > start)]
    failure = 'pit_export_incomplete:' + symbol + ':' + kind
    if not tasks:
        raise ValueError(failure)
    for key, task in tasks:
        for row in native_archive_rows(key, task, state['tasks'], failure):
            if row[0] < end and (start is None or row[0] >= start):
                yield row


def export_native(root, pairs, *, cutoff_ms=None):
    """Project actual collected data into the existing native history input names.

    All selected symbols stay in the denominator. Verified daily candles can
    fill holes in a monthly archive. Untouched gaps block the projection.
    Native funding flooring is
    disclosed while exact event clocks remain in the hash-bound originals.
    """
    if not pairs or len(pairs) != len(set(pairs)):
        raise ValueError('pit_export_pairs')
    with locked(root) as folder:
        state = load_manifest(folder, recover=True)
        selection = digest(canonical(dict(pairs=sorted(pairs), cutoff_ms=cutoff_ms)))
        datadir = folder / 'native' / selection
        data_files = {}
        window_end = clock(state['config']['end']) if cutoff_ms is None else cutoff_ms + 1
        for pair in sorted(pairs):
            symbol = _native_symbol(state, pair, window_end)
            for kind, suffix in zip(KINDS, ('1h-futures', '1h-mark', '1h-funding_rate')):
                values = {}
                for row in _native_archive_window(state, symbol, kind, window_end):
                    stamp = row[0]
                    native = ([stamp // 3600000 * 3600000, float(row[2])]
                              if kind == 'fundingRate' else [stamp, *map(float, row[1:])])
                    if kind != 'fundingRate' and stamp == cutoff_ms:
                        native = [stamp, *([float(row[1])] * 4), 0]
                    if native[0] in values:
                        raise ValueError('pit_native_duplicate_timestamp')
                    values[native[0]] = native
                if kind != 'fundingRate' and cutoff_ms is not None and cutoff_ms not in values:
                    raise ValueError('pit_native_cutoff_open_missing')
                raw = gzip.compress(canonical([values[t] for t in sorted(values)]), mtime=0)
                name = pair.replace('/', '_').replace(':', '_') + '-' + suffix + '.json.gz'
                path = datadir / 'futures' / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists() and path.read_bytes() != raw:
                    raise ValueError('pit_native_changed_use_new_acquisition_root')
                if not path.exists():
                    with path.open('xb') as stream:
                        stream.write(raw)
                data_files[name] = dict(bytes=len(raw), sha256=digest(raw))
        # Other symbols' later downloads and local paths do not create a new
        # scientific question. Keep the full audit snapshot outside the recipe.
        evidence = original(folder, canonical(state), '.manifest.json')
        return dict(datadir=str(datadir), data_files=data_files, evidence=evidence,
                    universe_sha256=digest(canonical(dict(config=state['config'],
                        symbols=sorted(state['symbols'])))),
                    raw_funding_clock='RETAINED_EXACT_MS', native_funding_projection='FT_HOURLY_FLOOR',
                    terminal_open_only_ms=cutoff_ms,
                    pit_eligibility='DEFER_NOT_FAILED', settlement_mark='UNKNOWN',
                    scope='OBSERVED_ARCHIVE_DATA_NOT_PIT_ELIGIBILITY')


def _register_ready(runtime, name, spec):
    """Register through the existing Core writer, then read back its lifecycle."""
    from producer import freqai_research as F
    runtime = Path(runtime).resolve()
    (runtime / 'state').mkdir(parents=True, exist_ok=True)
    key = F._offline_spec_key(spec)
    F.append_trial(runtime, name, dict(kind=F.OFFLINE_BATCH_KIND, state='READY', spec=spec))
    records, _ = F._offline_records(runtime, [name])
    old = records[name]
    return dict(experiment_id=name, recipe_key=key, registration_record_id=old['origin']['record_id'],
                state=old['latest']['result']['state'], qualification='NOT_GRANTED', pit_eligibility='DEFER_NOT_FAILED')


def _verify_exact_native_data(root, runtime, plan, state, as_of, start, end):
    from continuing_plan import research_reserved_overlap, research_reserved_windows
    from producer import freqai_historical_run as history, research_funding_clock as funding

    data = Path(plan['datadir'])
    if not data.is_absolute() or data.resolve() != data or not any(
            data.is_relative_to(Path(owner).resolve()) for owner in (root, runtime)):
        raise ValueError('pit_exact_native_data_root')
    funding_pin = plan['raw_funding_manifest']
    manifest = history.pinned(funding_pin, limit=LIMIT)
    identity = plan['recipe_identity']
    if manifest != data / 'MANIFEST.json' or identity.get('raw_funding_manifest_sha256') != funding_pin['sha256']:
        raise ValueError('pit_exact_native_funding_manifest')
    file_pins = plan['data_files']
    pairs = identity['pairs']
    names = {pair.replace('/', '_').replace(':', '_') + '-1h-' + suffix + '.json.gz'
             for pair in pairs for suffix in ('futures', 'mark', 'funding_rate')}
    if set(file_pins) != names or identity.get('data_sha256') != {name: pin['sha256'] for name, pin in file_pins.items()}:
        raise ValueError('pit_exact_native_file_scope')
    for name, pin in file_pins.items():
        history.pinned(dict(pin, path=str(data / 'futures' / name)), limit=LIMIT)
    reserved = research_reserved_windows(runtime)
    if research_reserved_overlap(reserved, [history.generated_input_span(plan)]) is not None:
        raise ValueError('pit_exact_native_reserved_window')
    # Bind exactly the pinned bytes the coverage proof hashes, not a second unchecked read.
    captured = history.pinned_bytes(funding_pin, limit=LIMIT)
    original_funding = json.loads(captured)
    binding = history._exact_history_coverage(data, plan, as_of, original_funding, reserved,
        pairs=pairs, warmup=history.PANEL_WARMUP_BARS, scope='panel', manifest_bytes=captured)
    # The monthly archive corroborates only settlement time and rate. The
    # settlement marks are supplied by the pinned raw funding pages.
    events = funding.load_events(binding)
    hour = 3600000
    for pair in pairs:
        clock_source = binding['pairs'][pair]
        symbol = _native_symbol(state, pair, clock_source['end_ms'])
        stem = pair.replace('/', '_').replace(':', '_') + '-1h-'
        if identity['funding_interval_hours'][pair] == 'ARCHIVE_EXACT':
            declared = original_funding['download_receipt']['funding_completion'][
                stem + 'funding_rate.json']['official_settlement_archives']
            acquired = {}
            for key, task in state['tasks'].items():
                if (task['state'] == 'ACQUIRED' and task['symbol'] == symbol and task['kind'] == 'fundingRate'
                        and task['start_ms'] < clock_source['end_ms'] and task['end_ms'] > clock_source['start_ms']):
                    pin = task['originals']['archive']
                    acquired[Path(key).name] = (pin['bytes'], pin['sha256'])
            if acquired != {Path(pin['path']).name: (pin['bytes'], pin['sha256']) for pin in declared}:
                raise ValueError('pit_exact_native_archive_changed:' + symbol)
        original_events = sorted((row[0], float(row[2])) for row in _native_archive_window(
            state, symbol, 'fundingRate', clock_source['end_ms'], start=clock_source['start_ms']))
        if original_events != [(stamp, rate) for stamp, rate, _ in events[pair]]:
            raise ValueError('pit_exact_native_settlement_differs:' + symbol)
        for kind, suffix, warmup in (('klines', 'futures', history.PANEL_WARMUP_BARS),
                                     ('markPriceKlines', 'mark', 24)):
            rows = sorted(_native_archive_window(state, symbol, kind, end + 1, start=start - warmup * hour))
            expected = [[row[0], *map(float, row[1:])] for row in rows]
            if expected and expected[-1][0] == end:
                expected[-1] = [end, *([expected[-1][1]] * 4), 0]
            name = stem + suffix + '.json.gz'
            pin = file_pins[name]
            with (data / 'futures' / name).open('rb') as encoded_file:
                raw = encoded_file.read(pin['bytes'] + 1)
            if len(raw) != pin['bytes'] or digest(raw) != pin['sha256']:
                raise ValueError('pit_exact_native_candle_pin_changed')
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                limit = (len(expected) + 1) * 1024
                encoded = stream.read(limit + 1)
            if len(encoded) > limit:
                raise ValueError('pit_exact_native_candle_projection_bound')
            actual = json.loads(encoded)
            if actual != expected:
                raise ValueError('pit_exact_native_candles_differ:' + symbol + ':' + kind)


def register_native(root, runtime, template, *, hypothesis, as_of):
    """Bind a frozen existing panel plan to acquired data and its original journal.

    The normal source/engine/public-cache checks remain in the existing consumer.
    This does not install source, run a child, bless data eligibility or rank it.
    """
    from producer import freqai_research as F
    from producer import freqai_historical_run as N
    from producer import public_market_proxy_v1 as Public
    import sys
    plan = json.loads(Path(template).read_bytes())
    identity = plan.get('recipe_identity', {})
    if (plan.get('schema') != 'QF_NATIVE_RULE_HISTORY_V1'
            or identity.get('strategy') != 'QFHistoricalPanel'
            or identity.get('timeframe') != '1h' or not isinstance(identity.get('pairs'), list)):
        raise ValueError('pit_existing_panel_template_required')
    required = {'pairs', 'lookback_hours', 'rebalance_hours', 'capital', 'stake_amount',
                'fee_per_side', 'public_metadata_sha256', 'timerange'}
    if (not required <= identity.keys() or type(plan.get('base_config')) is not dict
            or type(plan.get('backtest_valuation_grid')) is not dict
            or identity['capital'] != 2500 or type(identity['stake_amount']) not in (int, float)
            or not math.isfinite(identity['stake_amount']) or not 0 < identity['stake_amount'] <= identity['capital']
            or identity['pairs'] != sorted(set(identity['pairs']))
            or any(not re.fullmatch(r'[A-Z0-9]{1,24}/USDT:USDT', str(p)) for p in identity['pairs'])):
        raise ValueError('pit_native_template_contract')
    if not N._frozen_history_window(plan, 'NATIVE_RULE_BACKTEST'):
        raise ValueError('pit_existing_frozen_window_required')
    exact = plan.get('raw_funding_manifest')
    if exact is not None and (type(exact) is not dict or set(exact) != {'path', 'bytes', 'sha256'}):
        raise ValueError('pit_archive_projection_has_no_exact_settlement_marks')
    if exact is not None and 'pit_acquisition' in plan:
        raise ValueError('pit_exact_native_template_acquisition_claim')
    state = load_manifest(root, recover=True)
    start, end = [int(datetime.strptime(v, '%Y%m%d').replace(tzinfo=timezone.utc).timestamp()*1000)
                  for v in identity['timerange'].split('-')]
    names = set(N.SOURCES) - {'producer/freqai_historical_strategy.py',
        'producer/freqai_multi_target_strategy.py', 'producer/freqai/QFMultiTargetRegressor.py'}
    names.add('producer/historical_panel_strategy.py')
    if exact is not None:
        names.add('producer/research_funding_clock.py')
    if set(plan.get('source_files', {})) != names:
        raise ValueError('pit_existing_template_sources_required')
    source = Path(N.__file__).resolve().parents[1]
    N.pinned_sources(source, plan['source_files'])
    # Reuse the actual consumer's config schema and strategy settings. These
    # are local SDK validation only, never an ARM/Host/engine-run assertion.
    for directory in (source/'core/producer', source/'core/runner', source/'producer'):
        if directory.is_dir() and str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    from producer import runtime_context_v1 as R
    from producer.historical_panel_strategy import QFHistoricalPanel
    from freqtrade.enums import RunMode
    cfg = R.execution_config(plan['base_config'])
    if 'datadir' not in plan['base_config']:
        raise ValueError('pit_native_template_datadir')
    cfg.update(timeframe=identity['timeframe'], dry_run=True, runmode=RunMode.BACKTEST,
               qf_panel_history=N.panel_history_config(identity))
    cfg['exchange']['pair_whitelist'] = identity['pairs']
    startup = QFHistoricalPanel(cfg).startup_candle_count
    if (clock(state['config']['start']) > start - startup*3600000
            or clock(state['config']['end']) <= end or clock(as_of) < end):
        raise ValueError('pit_native_window_coverage')
    grid = plan['backtest_valuation_grid']
    if (set(grid) != {'start','end','step_seconds'}
            or [clock(grid[k]) for k in ('start','end')] != [start,end]
            or type(grid['step_seconds']) is not int or grid['step_seconds'] != 86400):
        raise ValueError('pit_native_template_valuation_grid')
    cache = Public.FrozenPublicCache(plan['public_cache_dir'], plan['public_freeze'],
        ledger_sha256=plan['public_ledger_sha256'], freeze_sha256=plan['public_freeze_sha256'])
    if cache.sha256 != identity.get('public_metadata_sha256'):
        raise ValueError('pit_existing_template_public_source')
    N._validate_fee(plan, backend='NATIVE_RULE_BACKTEST')
    if exact is not None:
        # The hourly exporter cannot synthesize settlement marks. Check the
        # prepared plan against acquired originals and preserve all its pins.
        _verify_exact_native_data(root, runtime, plan, state, as_of, start, end)
    else:
        data = export_native(root, identity['pairs'], cutoff_ms=end)
        plan.update(datadir=data['datadir'], data_files=data['data_files'])
        identity['data_sha256'] = {k:v['sha256'] for k,v in data['data_files'].items()}
        plan['pit_acquisition'] = {k:v for k,v in data.items() if k not in ('datadir', 'data_files')}
        # The current consumer uses the frozen pairs/data, not unused archive
        # candidates. Inventory growth alone must not manufacture another trial.
        N._validate_fee(plan, backend='NATIVE_RULE_BACKTEST')
    pin = original(Path(root).resolve(), canonical(plan), '.json')
    spec = dict(backend='NATIVE_RULE_BACKTEST', hypothesis=hypothesis, data_use='SEEN_DEVELOPMENT',
                source_sha256=F.digest(Path(F.__file__).read_bytes()), as_of=as_of, ready_at=as_of,
                inputs={'plan': pin})
    key = N.recipe_key(spec)
    name = 'pit-panel-' + key
    receipt = _register_ready(runtime, name, spec)
    if exact is not None:
        receipt.update(archive_checked=['candle_rows', 'funding_time_ms', 'funding_rate'],
                       settlement_mark='PINNED_FUNDING_PAGE_ONLY')
    return receipt


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True)
    sub = parser.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init')
    init.add_argument('--start', required=True)
    init.add_argument('--end', required=True)
    init.add_argument('--candle-archive', choices=('monthly', 'daily'), default='monthly')
    init.add_argument('--price-features', nargs='+', choices=PRICE_FEATURE_KINDS, default=[])
    scan = sub.add_parser('discover')
    scan.add_argument('--requests', type=int, default=16)
    sub.add_parser('exchange-info')
    download = sub.add_parser('collect')
    download.add_argument('--files', type=int, default=8)
    download.add_argument('--workers', type=int, default=1)
    download.add_argument('--batches', type=int, default=1)
    download.add_argument('--host-receipt', type=Path, help=argparse.SUPPRESS)
    download.add_argument('--host-attempt', help=argparse.SUPPRESS)
    download.add_argument('--closed-day', help=argparse.SUPPRESS)
    download.add_argument('--closed-day-symbols', nargs='+', help=argparse.SUPPRESS)
    download.add_argument('--symbols', nargs='+')
    download.add_argument('--retry', action='store_true')
    sub.add_parser('status')
    week = sub.add_parser('weekly-replay-inputs', help='stream one terminal-mature pinned input; require END')
    week.add_argument('--freeze', type=Path, required=True)
    week.add_argument('--sha256', required=True)
    export = sub.add_parser('export-native')
    export.add_argument('--pairs', nargs='+', required=True)
    register = sub.add_parser('register-native')
    for field in ('runtime', 'template', 'hypothesis', 'as-of'):
        register.add_argument('--' + field, required=True)
    args = parser.parse_args()
    if args.command == 'init':
        result = summary(initialize(args.root, args.start, args.end, candle_archive=args.candle_archive,
                                    price_features=args.price_features))
    elif args.command == 'weekly-replay-inputs':
        reader = WeeklyReplayInputs(args.freeze, args.sha256)
        for row in reader.terminal_inputs(Path(args.root).resolve(), datetime.now(timezone.utc)):
            print(canonical(row).decode())
        return
    elif args.command == 'discover':
        result = discover(args.root, requests=args.requests)
    elif args.command == 'exchange-info':
        result = observe_current_exchange_info(args.root)
    elif args.command == 'collect':
        record = None
        receipt = args.host_receipt
        if receipt is not None or args.host_attempt is not None:
            if (receipt is None or not receipt.is_absolute() or receipt.resolve()!=receipt
                    or receipt.name!='PIT_LAST_COLLECT.json' or receipt.parent.name!='runtime-state'
                    or not isinstance(args.host_attempt,str) or not re.fullmatch('[a-f0-9]{64}',args.host_attempt)
                    or args.batches<2):
                parser.error('pit_host_receipt_identity')

            def record(report):
                atomic(receipt, dict(attempt=args.host_attempt, exit_code=0, result=report))

        try:
            if (args.closed_day is None) != (args.closed_day_symbols is None):
                parser.error('pit_closed_day_arguments')
            result = collect(args.root, files=args.files, symbols=args.symbols, retry=args.retry,
                             workers=args.workers, batches=args.batches, record=record,
                             closed_day=args.closed_day, closed_day_symbols=args.closed_day_symbols)
        except AcquisitionBusy as error:
            if receipt is not None:
                atomic(receipt, dict(attempt=args.host_attempt, exit_code=75))
            parser.exit(75, str(error) + '\n')
    elif args.command == 'export-native':
        result = export_native(args.root, args.pairs)
    elif args.command == 'register-native':
        result = register_native(args.root, args.runtime, args.template, hypothesis=args.hypothesis, as_of=args.as_of)
    else:
        result = summary(load_manifest(args.root, recover=True))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
