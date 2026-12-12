"""Explicit derived closed-day evidence, separate from the PIT archive."""
import json,hashlib,datetime,pathlib,sys,os
from producer import pit_history as P
from continuing_plan import research_reserved_windows,research_reserved_overlap
SCHEMA='QF_DERIVED_CLOSED_DAY_SOURCE_V1'
def encode(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def build(pit,symbols,start,end,config_root):
 pit=pathlib.Path(pit).resolve(strict=True);root=pathlib.Path(config_root).resolve(strict=True);start=datetime.date.fromisoformat(start);end=datetime.date.fromisoformat(end)
 if start>=end or end>datetime.datetime.now(datetime.timezone.utc).date():raise ValueError('closed_day_window')
 if symbols!=sorted(set(symbols)) or not symbols:raise ValueError('closed_day_symbols')
 config=(root/'config/node_research.json').read_bytes();reserved=research_reserved_windows(root);utc=datetime.timezone.utc;span=(datetime.datetime.combine(start,datetime.time(),utc),datetime.datetime.combine(end,datetime.time(),utc));hit=research_reserved_overlap(reserved,[span])
 if hit:raise ValueError('closed_day_reserved:'+hit)
 entries=[];d=start
 while d<end:
  for symbol in symbols:
   try:pages=P.read_closed_day(pit,d.isoformat(),symbol)
   except FileNotFoundError as error:
    raise ValueError('closed_day_missing:'+d.isoformat()+':'+symbol) from error
   if pages is None:raise ValueError('closed_day_missing:'+d.isoformat()+':'+symbol)
   receipt_raw=(pit/'closed-days'/d.isoformat()/(symbol+'.json')).read_bytes();receipt_sha=sha(receipt_raw)
   if pages[1]!=receipt_sha:raise ValueError('closed_day_receipt_changed')
   originals=json.loads(receipt_raw)['originals']
   entries.append(dict(day=d.isoformat(),symbol=symbol,receipt_sha256=receipt_sha,pages={k:dict(path=v['path'],sha256=v['sha256'],bytes=v['bytes'],rows=v['rows']) for k,v in sorted(originals.items())}))
  d+=datetime.timedelta(days=1)
 return dict(schema=SCHEMA,origin='DERIVED_FROM_ORIGINAL_CLOSED_DAY_RECEIPTS',not_exchange_archive=True,source_root=str(pit),start=start.isoformat(),end=end.isoformat(),symbols=symbols,config_sha256=sha(config),reserved={k:[x.isoformat() for x in v] for k,v in sorted(reserved.items())},entries=entries,qualification='NOT_GRANTED')
def validate(doc,config_root):
 if type(doc) is not dict or doc.get('schema')!=SCHEMA or doc.get('not_exchange_archive') is not True or doc.get('origin')!='DERIVED_FROM_ORIGINAL_CLOSED_DAY_RECEIPTS':raise ValueError('closed_day_source_type')
 fresh=build(doc['source_root'],doc['symbols'],doc['start'],doc['end'],config_root)
 if fresh!=doc:raise ValueError('closed_day_originals_changed')
 return True
def save_once(path,doc):
 path=pathlib.Path(path);raw=encode(doc)
 try:
  with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 except FileExistsError:
  if path.read_bytes()!=raw:raise ValueError('closed_day_existing_manifest_conflict')
 return sha(raw)


def exact_index(doc):
    """Reconstruct the immutable funding-page index from validated receipts."""
    index = {symbol: [] for symbol in doc['symbols']}
    for entry in doc['entries']:
        pin = entry['pages']['fundingRate']
        index[entry['symbol']].append({key: pin[key] for key in ('path', 'bytes', 'sha256')})
    return encode(index)


def load(doc, runtime, *, start, end, symbols, reserved, exact_settlements, extras=False, extra_columns=None):
    """Load full verified UTC days, then expose only the requested closed hours."""
    import numpy as np
    import panel_from_pit as panel

    if extra_columns is not None:
        raise ValueError('closed_day_extra_columns_unsupported')
    validate(doc, runtime)
    if (symbols != doc['symbols'] or start != doc['start'] + 'T00:00:00Z'
            or exact_settlements != exact_index(doc)):
        raise ValueError('closed_day_source_binding')
    cutoff = P.clock(end)
    start_ms = P.clock(start)
    full_end = P.clock(doc['end'] + 'T00:00:00Z')
    if not start_ms < cutoff <= full_end or cutoff % 3_600_000:
        raise ValueError('closed_day_cutoff')
    data = panel.load_closed_days(doc['source_root'], start=start,
                                  end=doc['end'] + 'T00:00:00Z',
                                  symbols=symbols, reserved=reserved, extras=extras)
    ms, opn, close, qvol, funding, known, report, *more = data
    mask = ms < cutoff
    if not mask.any() or (cutoff != full_end and cutoff not in ms):
        raise ValueError('closed_day_cutoff_grid')
    sliced = []
    for stamps, rates, marks in funding:
        if not (len(stamps) == len(rates) == len(marks)):
            raise ValueError('closed_day_funding_shape')
        subset = stamps < cutoff
        sliced.append((stamps[subset], rates[subset], marks[subset]))
    report = dict(report)
    report['settlement_mark'] = dict(report['settlement_mark'])
    report['settlement_mark']['exact'] = sum(len(row[0]) for row in sliced)
    report['derived_closed_day_cutoff_ms'] = cutoff
    report['derived_source_schema'] = SCHEMA
    result = (ms[mask], opn[mask], close[mask], qvol[mask], sliced, known[mask], report)
    if more:
        result += ({name: values[mask] for name, values in more[0].items()},)
    return result


def candles(doc, runtime, symbol, kind, *, start, end):
    """Return verified original candle rows; no archive impersonation."""
    # The caller binds the entire source before and after export. Each page is
    # independently checked here by the original closed-day reader.
    if symbol not in doc['symbols'] or kind not in ('klines', 'markPriceKlines'):
        raise ValueError('closed_day_candle_source')
    day = datetime.date.fromisoformat(doc['start'])
    stop = datetime.date.fromisoformat(doc['end'])
    while day < stop:
        pages, _ = P.read_closed_day(doc['source_root'], day.isoformat(), symbol)
        for row in pages[kind]:
            if start <= row[0] < end:
                yield row
        day += datetime.timedelta(days=1)


def resolve(ref, root, runtime, state, *, source_path=None):
    """Resolve the explicit source identity embedded in a scientific plan."""
    if type(ref) is not dict or set(ref) != {'sha256'}:
        raise ValueError('closed_day_source_reference')
    if not isinstance(ref['sha256'], str) or len(ref['sha256']) != 64 or any(c not in '0123456789abcdef' for c in ref['sha256']):
        raise ValueError('closed_day_source_reference')
    path = (pathlib.Path(source_path).absolute() if source_path else pathlib.Path(state).resolve() / 'closed-day-sources' / (ref['sha256'] + '.json'))
    runtime = pathlib.Path(runtime).resolve()
    if (not path.is_absolute() or path.resolve() != path or not path.is_file()
            or not runtime.is_absolute() or runtime.resolve() != runtime):
        raise ValueError('closed_day_source_path')
    raw = path.read_bytes()
    if sha(raw) != ref['sha256']:
        raise ValueError('closed_day_source_changed')
    doc = json.loads(raw)
    if pathlib.Path(doc['source_root']).resolve() != pathlib.Path(root).resolve():
        raise ValueError('closed_day_source_root')
    validate(doc, runtime)
    return doc


def store(state, raw):
    """Atomically publish an immutable content-addressed source; restart is idempotent."""
    import tempfile
    digest = sha(raw)
    folder = pathlib.Path(state).resolve() / 'closed-day-sources'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (digest + '.json')
    if target.exists():
        if target.is_symlink() or target.read_bytes() != raw:
            raise ValueError('closed_day_source_collision')
        return target
    fd, name = tempfile.mkstemp(prefix='.source-', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        try:
            os.link(name, target)
        except FileExistsError:
            if target.is_symlink() or target.read_bytes() != raw:
                raise ValueError('closed_day_source_collision')
        directory = os.open(folder, os.O_RDONLY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        os.unlink(name)
    return target


def prepare_auto(policy, runtime, state, as_of):
    """Build the newest complete closed-day source under the existing state identity."""
    required = {'schema', 'source_root', 'symbols', 'days', 'warmup_hours', 'scan_days'}
    if (type(policy) is not dict or set(policy) != required
            or policy['schema'] != 'QF_CLOSED_DAY_AUTO_V1'
            or type(policy['days']) is not int or not 1 <= policy['days'] <= 366
            or type(policy['scan_days']) is not int or not 1 <= policy['scan_days'] <= 366
            or type(policy['warmup_hours']) is not int or policy['warmup_hours'] < 1):
        raise ValueError('closed_day_auto_policy')
    today = datetime.datetime.now(datetime.timezone.utc).date()
    if not isinstance(as_of, datetime.date) or as_of > today:
        raise ValueError('closed_day_auto_clock')
    symbols = policy['symbols']
    if type(symbols) is not list or symbols != sorted(set(symbols)) or not symbols:
        raise ValueError('closed_day_auto_symbols')
    for age in range(policy['scan_days']):
        end = as_of - datetime.timedelta(days=age)
        start = end - datetime.timedelta(days=policy['days'])
        try:
            doc = build(policy['source_root'], symbols, start.isoformat(), end.isoformat(), runtime)
        except ValueError as error:
            if str(error).startswith('closed_day_missing:'):
                continue
            raise
        raw = encode(doc)
        path = store(state, raw)
        start_time = datetime.datetime.combine(start, datetime.time(), datetime.timezone.utc) + datetime.timedelta(hours=policy['warmup_hours'])
        # The receiver's existing span requires one more hour before completed_at.
        end_time = datetime.datetime.combine(end, datetime.time(), datetime.timezone.utc) - datetime.timedelta(hours=1)
        if start_time >= end_time:
            raise ValueError('closed_day_auto_window')
        return dict(path=str(path), sha256=sha(raw), exact=exact_index(doc), symbols=symbols,
                    start=start_time.strftime('%Y-%m-%dT%H:%M:%SZ'),
                    end=end_time.strftime('%Y-%m-%dT%H:%M:%SZ'), closed_through=(end-datetime.timedelta(days=1)).isoformat())
    raise ValueError('closed_day_auto_no_complete_window')
