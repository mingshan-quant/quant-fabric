"""Bounded cost reception ONLY, beside the existing feedback/producer loop.

Reads the original verified status cache. No network, model, backtest, queue,
cost tuning or old feedback writes. Typed first-event evidence is immutable;
later same-semantic observations replace only a current witness view. This
does not retain/reconstruct every raw GET or authorize cost application.
"""
from copy import deepcopy
import json
from pathlib import Path
import re
import stat

import cost_feedback_v1 as F
import feedback_state as FS
import supply_core as S

MAX_EVENTS = 32
MAX_RECORDS = 256
MAX_SOURCE = MAX_RECORD = 8192
MAX_TOTAL = 4 * 1024 * 1024  # Reserved source + record, excluding one lock byte.
SOURCES = 'state/cost_feedback_sources'
RECORDS = 'state/cost_feedback_records'
REPRESENTATION = 'STATUS_COST_EVENT_CANONICAL_V1'
_FILE = re.compile(r'[0-9a-f]{64}\.json\Z')
_SOURCE_KEYS = {'schema_version', 'evidence_kind', 'event', 'source_get'}
_RECORD_KEYS = {'schema_version', 'kind', 'event_id', 'reception', 'latest_status_source', 'disposition'}


def _need(ok, reason):
    if not ok:
        raise ValueError('cost_receive_' + reason)


def _bytes(value):
    return S.canonical(value) + b'\n'


def _read(path, limit):
    _need(not path.is_symlink() and path.is_file(), 'file_boundary')
    st = path.stat()
    _need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= limit, 'file_boundary')
    raw = path.read_bytes()
    _need(len(raw) == st.st_size and len(raw) <= limit, 'file_changed')
    def pairs(items):
        out = {}
        for key, value in items:
            _need(key not in out, 'duplicate_key')
            out[key] = value
        return out
    def bad(value):
        raise ValueError('cost_receive_nonfinite')
    doc = json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)
    _need(_bytes(doc) == raw, 'noncanonical_record')
    return doc, raw


def _folder(root, name):
    path = root / name
    _need(not path.parent.is_symlink() and not path.is_symlink(), 'path_boundary')
    if path.exists():
        _need(path.is_dir(), 'path_boundary')
    return path


def _files(folder):
    if not folder.exists():
        return []
    files = sorted(folder.iterdir())
    _need(len(files) <= MAX_RECORDS and all(_FILE.fullmatch(p.name) for p in files), 'partition_boundary')
    return files


def _get_identity(doc, wire, representation, identity):
    _need(representation in ('HTTP_BODY_AS_RECEIVED', FS.GZIP_REP), 'actual_status_cache_required')
    F.at(doc.get('generated_at'))
    return {'path': '/api/research/status', 'as_of': doc['generated_at'],
        'wire_sha256': S.digest(wire), 'wire_bytes': len(wire), 'wire_representation': representation,
        'logical_sha256': identity.get('logical_sha256', S.digest(wire)),
        'logical_bytes': identity.get('logical_bytes', len(wire)),
        'http_content_encoding': identity.get('http_content_encoding', 'identity')}


def _check_get(value):
    keys = {'path', 'as_of', 'wire_sha256', 'wire_bytes', 'wire_representation',
            'logical_sha256', 'logical_bytes', 'http_content_encoding'}
    _need(type(value) is dict and set(value) == keys and value['path'] == '/api/research/status', 'source_identity')
    F.at(value['as_of'])
    _need(all(type(value[k]) is str and re.fullmatch(r'[0-9a-f]{64}', value[k])
              for k in ('wire_sha256', 'logical_sha256')), 'source_identity')
    _need(type(value['wire_bytes']) is int and 0 < value['wire_bytes'] <= 50000
          and type(value['logical_bytes']) is int and 0 < value['logical_bytes'] <= 262144, 'source_identity')
    if value['http_content_encoding'] == 'gzip':
        _need(value['wire_representation'] == FS.GZIP_REP
              and value['logical_bytes'] <= value['wire_bytes'] * 64, 'source_identity')
    else:
        _need(value['http_content_encoding'] == 'identity' and value['wire_representation'] == 'HTTP_BODY_AS_RECEIVED'
              and value['wire_bytes'] == value['logical_bytes']
              and value['wire_sha256'] == value['logical_sha256'], 'source_identity')


def _source_ref(key, raw):
    # Filename binds event semantics; hash binds the distinct typed evidence.
    return {'path': SOURCES + '/' + key + '.json', 'sha256': S.digest(raw),
            'bytes': len(raw), 'representation': REPRESENTATION}


def _check_source(path):
    source, raw = _read(path, MAX_SOURCE)
    _need(type(source) is dict and set(source) == _SOURCE_KEYS and type(source['schema_version']) is int
          and source['schema_version'] == 1 and source['evidence_kind'] == REPRESENTATION, 'source_shape')
    key = F.validate_event(source['event'])
    _need(path.name == key + '.json', 'source_event_binding')
    _check_get(source['source_get'])
    return source, raw


def _disposition(event):
    return {'state': 'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE' if 'source_scope' not in event
            else 'WAITING_TARGET_POLICY_SCOPE', 'applied': False,
            'reason': 'RECEPTION_ONLY_NO_COST_MODEL_OR_SUCCESSOR_APPLICATION'}


def _new_record(source, raw):
    event = source['event']; key = F.validate_event(event)
    reception = F.reception_proposal(event, _source_ref(key, raw))
    reception['status'] = 'RECEIVED_COST_ONLY_NOT_APPLIED'
    return {'schema_version': 1, 'kind': 'COST_OBSERVATION_RECORD_V1', 'event_id': event['event_id'],
        'reception': reception, 'latest_status_source': deepcopy(source['source_get']), 'disposition': _disposition(event)}


def _check_record(path, sources):
    record, raw = _read(path, MAX_RECORD)
    _need(type(record) is dict and set(record) == _RECORD_KEYS and type(record['schema_version']) is int
          and record['schema_version'] == 1 and record['kind'] == 'COST_OBSERVATION_RECORD_V1', 'record_shape')
    key = path.stem
    _need(key in sources, 'record_source_missing')
    source, source_raw = sources[key]
    base = _new_record(source, source_raw)
    reception = record['reception']
    _need(type(reception) is dict and set(reception) == set(base['reception'])
          and all(reception[k] == base['reception'][k] for k in reception if k != 'latest_witness')
          and record['event_id'] == source['event']['event_id']
          and record['disposition'] == base['disposition'], 'record_source_binding')
    witness = reception['latest_witness']
    _need(type(witness) is dict and set(witness) == {'evidence', 'source_ref', 'retained_form'}, 'witness_shape')
    F.validate_event({**source['event'], 'evidence': witness['evidence']})
    if witness['source_ref'] is None:
        _need(witness['retained_form'] == 'LATEST_METADATA_ONLY_NOT_RAW_GET', 'witness_shape')
    else:
        _need(witness == base['reception']['latest_witness'], 'witness_shape')
    _check_get(record['latest_status_source'])
    _need(F.at(record['latest_status_source']['as_of']) >= F.at(source['source_get']['as_of']), 'witness_time')
    return record, raw


def _save_record(path, record):
    raw = _bytes(record)
    _need(len(raw) <= MAX_RECORD, 'record_bound')
    S.atomic_bytes(path, raw, maximum=MAX_RECORD)


def _consume_locked(root, doc, summary, report):
    sources_dir, records_dir = _folder(root, SOURCES), _folder(root, RECORDS)
    sources = {p.stem: _check_source(p) for p in _files(sources_dir)}
    records = {p.stem: _check_record(p, sources) for p in _files(records_dir)}
    _need(len(sources) * (MAX_SOURCE + MAX_RECORD) <= MAX_TOTAL, 'total_reserved_bound')
    # Source-first publication can be interrupted. Reconstruct only its exact
    # immutable event, even if the next visible GET has already evicted it.
    for key, (source, raw) in sources.items():
        if key not in records:
            record = _new_record(source, raw)
            _save_record(records_dir / (key + '.json'), record)
            records[key] = (record, _bytes(record)); report['recovered'] += 1
    rows = doc.get('cost_observations', [])
    _need(type(rows) is list and len(rows) <= MAX_EVENTS, 'visible_event_bound')
    for event in rows:
        key = F.validate_event(event)
        report['seen'] += 1
        if key in records:
            record = deepcopy(records[key][0])
            if F.at(summary['as_of']) >= F.at(record['latest_status_source']['as_of']):
                record['reception'] = F.reception_proposal(event, previous=record['reception'])
                record['latest_status_source'] = deepcopy(summary)
                if record != records[key][0]:
                    _save_record(records_dir / (key + '.json'), record)
                records[key] = (record, _bytes(record))
            report['duplicates'] += 1
            continue
        _need(len(sources) < MAX_RECORDS and (len(sources) + 1) * (MAX_SOURCE + MAX_RECORD) <= MAX_TOTAL,
              'capacity_wait')
        source = {'schema_version': 1, 'evidence_kind': REPRESENTATION,
                  'event': deepcopy(event), 'source_get': deepcopy(summary)}
        raw = _bytes(source)
        _need(len(raw) <= MAX_SOURCE, 'source_bound')
        record = _new_record(source, raw)
        _need(len(_bytes(record)) <= MAX_RECORD, 'record_bound')
        S.exclusive(sources_dir / (key + '.json'), raw)
        # First source stays authoritative after any interrupted record write.
        _save_record(records_dir / (key + '.json'), record)
        sources[key], records[key] = (source, raw), (record, _bytes(record))
        report['received'] += 1
    report.update(records=len(records), reserved_bytes=len(sources) * (MAX_SOURCE + MAX_RECORD),
        actual_bytes=sum(len(raw) for _, raw in sources.values()) + sum(len(raw) for _, raw in records.values()),
        state='COST_RECEIVED_WAITING' if records else 'OPTIONAL_NOT_PRESENT')
    return report


def consume(root):
    """One narrow call from the existing loop; all failures pause only costs."""
    report = {'state': 'COST_BRANCH_WAIT', 'seen': 0, 'received': 0, 'duplicates': 0,
        'recovered': 0, 'applied': 0, 'blocks_original_research': False,
        'limits': {'events_per_get': MAX_EVENTS, 'records': MAX_RECORDS,
            'source_bytes': MAX_SOURCE, 'record_bytes': MAX_RECORD, 'reserved_total_bytes': MAX_TOTAL}}
    try:
        root = Path(root)
        _need(root.is_dir() and not root.is_symlink() and not (root / 'state').is_symlink(), 'root_boundary')
        root = root.resolve()
        doc, wire, representation, identity = FS.status_source(root)
        summary = _get_identity(doc, wire, representation, identity)
        _check_get(summary)
        if 'cost_observations' not in doc and not _folder(root, SOURCES).exists() and not _folder(root, RECORDS).exists():
            return {**report, 'state': 'OPTIONAL_NOT_PRESENT'}
        lock = root / 'state/cost_feedback.lock'
        _need(not lock.is_symlink() and (not lock.exists() or lock.is_file() and lock.stat().st_nlink == 1), 'lock_boundary')
        with S.lock(lock, wait=False):
            # The fast legacy-absence check above grants no snapshot authority.
            # Re-read the complete verified cache under this branch's writer lock.
            doc, wire, representation, identity = FS.status_source(root)
            summary = _get_identity(doc, wire, representation, identity)
            _check_get(summary)
            return _consume_locked(root, doc, summary, report)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError) as exc:
        reason = str(exc)
        return {**report, 'reason': reason if re.fullmatch(r'cost_(?:receive|feedback)_[a-z_]+', reason)
                else 'cost_receive_source_or_io_unavailable'}
