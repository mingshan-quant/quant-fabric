"""Bounded, generation-time display annotations; validation/rendering do no IO."""
from __future__ import annotations

import hashlib
import json
import math
import os
import stat
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 'operating_render_context_v1'
SCOPE = 'CURRENT_DISPLAY_ONLY_NOT_SEALED_ECONOMICS_OR_DELIVERY'
MAX_SOURCE_BYTES = 65536
MAX_CONTEXT_BYTES = 512 * 1024
SOURCE_PATHS = {
    'consumer': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/native-publication/consumer-state.json',
    'lifecycle': '04_reports/knowledge_publication_20260916/publication-state.json',
    'pending': '04_reports/knowledge_publication_20260916/pending_inventory.json',
    'dispositions': '04_reports/development_result_dispositions.json',
    'token_metadata': '09_configs/hermes/google_token.json',
}
UNKNOWN_REASONS = {'MISSING', 'UNREADABLE', 'SOURCE_BYTE_LIMIT', 'SOURCE_CHANGED',
                   'NON_REGULAR', 'PATH_OUTSIDE_ROOT', 'MALFORMED_SOURCE'}


class RenderContextError(ValueError):
    pass


def _require(condition, reason):
    if not condition:
        raise RenderContextError('RENDER_CONTEXT_' + reason)


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _hash(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in '0123456789abcdef' for c in value))


def _time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else value
    _require(isinstance(parsed, datetime) and parsed.utcoffset() is not None, 'TIME')
    return parsed.astimezone(timezone.utc)


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'DUPLICATE_KEY')
        result[key] = value
    return result


def _reject_constant(value):
    raise RenderContextError('RENDER_CONTEXT_NONFINITE_JSON')


def _project(key, data):
    _require(isinstance(data, dict), 'SOURCE_OBJECT')
    if key == 'consumer':
        status, readback = data.get('status'), data.get('readback_verified')
        _require(status is None or isinstance(status, str), 'CONSUMER_STATUS')
        _require(readback is None or type(readback) is bool, 'CONSUMER_READBACK')
        return {'status': status, 'readback_verified': readback}
    if key == 'lifecycle':
        lifecycle = data.get('token_lifecycle', {})
        _require(isinstance(lifecycle, dict), 'LIFECYCLE')
        issued = lifecycle.get('issued_at')
        _require(issued is None or isinstance(issued, str), 'ISSUED_AT')
        return {'token_lifecycle': {'issued_at': _time(issued).isoformat() if issued else None}}
    if key == 'pending':
        result = {k: data.get(k) for k in ('count', 'bytes', 'oldest_age_days')}
        for name in ('count', 'bytes'):
            _require(result[name] is None or type(result[name]) is int and result[name] >= 0, 'PENDING_COUNT')
        age = result['oldest_age_days']
        _require(age is None or type(age) in (int, float) and math.isfinite(age) and age >= 0, 'PENDING_AGE')
        return result
    _require(key == 'dispositions' and data.get('schema') == 'development_result_dispositions_v1'
             and isinstance(data.get('entries'), dict), 'DISPOSITIONS_SCHEMA')
    entries = {}
    for task, row in data['entries'].items():
        _require(isinstance(task, str) and isinstance(row, dict), 'DISPOSITION_ROW')
        note = row.get('note')
        _require(note is None or isinstance(note, str), 'DISPOSITION_NOTE')
        if note:
            entries[task] = {'note': note}
    return {'schema': 'development_result_dispositions_v1', 'entries': entries}


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _path(root, relative):
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise OSError('PATH_OUTSIDE_ROOT')
    return path


def _read_bytes(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise OSError('NON_REGULAR')
        if before.st_size > MAX_SOURCE_BYTES:
            raise OSError('SOURCE_BYTE_LIMIT')
        raw = stream.read(MAX_SOURCE_BYTES + 1)
        if len(raw) > MAX_SOURCE_BYTES:
            raise OSError('SOURCE_BYTE_LIMIT')
        after = os.fstat(stream.fileno())
        if (_signature(before) != _signature(after) or len(raw) != before.st_size
                or _signature(after) != _signature(path.stat())):
            raise OSError('SOURCE_CHANGED')
        return raw


def _capture_source(root, key, observed_at, *, skip=False):
    record = {'path': SOURCE_PATHS[key], 'observed_at': observed_at,
              'kind': 'stat_metadata' if key == 'token_metadata' else 'json_bytes',
              'status': 'UNKNOWN', 'reason': None, 'sha256': None,
              'byte_count': None, 'values': None}
    if skip:
        record.update(status='NOT_NEEDED', reason='ISSUED_AT_AVAILABLE')
        return record
    try:
        path = _path(root, record['path'])
        if key == 'token_metadata':
            # Credential contents are never opened, hashed or persisted.
            info = path.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                raise OSError('NON_REGULAR')
            values = {'mtime_ns': info.st_mtime_ns, 'size': info.st_size}
            record.update(sha256=_sha(_bytes(values)), values=values)
        else:
            raw = _read_bytes(path)
            record.update(sha256=_sha(raw), byte_count=len(raw))
            data = json.loads(raw, object_pairs_hook=_object, parse_constant=_reject_constant)
            record['values'] = _project(key, data)
        record['status'] = 'READ'
    except FileNotFoundError:
        record['reason'] = 'MISSING'
    except OSError as exc:
        record['reason'] = str(exc) if str(exc) in UNKNOWN_REASONS else 'UNREADABLE'
    except (ValueError, TypeError, OverflowError, RecursionError):
        record['reason'] = 'MALFORMED_SOURCE'
    return record


def _binding(report):
    return {key: report[key] for key in ('report_id', 'revision', 'source_identity', 'generated_at')}


def capture_render_context(root, report):
    """Call only in generation. All failures are explicit UNKNOWN, never partial facts."""
    root = Path(root).resolve()
    observed_at = _time(report['generated_at']).isoformat()
    sources = {key: _capture_source(root, key, observed_at) for key in SOURCE_PATHS if key != 'token_metadata'}
    lifecycle = sources['lifecycle']
    issued = (lifecycle['values']['token_lifecycle']['issued_at'] if lifecycle['status'] == 'READ' else None)
    sources['token_metadata'] = _capture_source(root, 'token_metadata', observed_at, skip=bool(issued))
    context = {'schema': SCHEMA, 'scope': SCOPE, 'binding': _binding(report),
               'observed_at': observed_at, 'source_root': str(root), 'sources': sources}
    context['sha256'] = _sha(_bytes(context))
    validate_render_context(dict(report, render_context=context))
    return context


def validate_render_context(report):
    """None means legacy/unbound display, never proof of original custody."""
    if 'render_context' not in report:
        return None
    try:
        context = report['render_context']
        _require(isinstance(context, dict) and set(context) == {
            'schema', 'scope', 'binding', 'observed_at', 'source_root', 'sources', 'sha256'}, 'SHAPE')
        _require(len(_bytes(context)) <= MAX_CONTEXT_BYTES, 'BYTE_LIMIT')
        _require(context['schema'] == SCHEMA and context['scope'] == SCOPE, 'VERSION_OR_SCOPE')
        _require(_hash(context['sha256']) and context['sha256'] == _sha(_bytes({
            k: v for k, v in context.items() if k != 'sha256'})), 'HASH_MISMATCH')
        _require(context['binding'] == _binding(report), 'REPORT_BINDING')
        _require(isinstance(context['observed_at'], str)
                 and context['observed_at'] == _time(report['generated_at']).isoformat(), 'OBSERVED_AT')
        _require(isinstance(context['source_root'], str) and len(context['source_root']) <= 4096
                 and Path(context['source_root']).is_absolute(), 'SOURCE_ROOT')
        sources = context['sources']
        _require(isinstance(sources, dict) and set(sources) == set(SOURCE_PATHS), 'SOURCES')
        for key, source in sources.items():
            _require(isinstance(source, dict) and set(source) == {
                'path', 'observed_at', 'kind', 'status', 'reason', 'sha256', 'byte_count', 'values'}, 'SOURCE_SHAPE')
            _require(source['path'] == SOURCE_PATHS[key] and source['observed_at'] == context['observed_at']
                     and source['kind'] == ('stat_metadata' if key == 'token_metadata' else 'json_bytes'), 'SOURCE_BINDING')
            status, values = source['status'], source['values']
            _require(source['sha256'] is None or _hash(source['sha256']), 'SOURCE_HASH')
            _require(source['byte_count'] is None or type(source['byte_count']) is int
                     and 0 <= source['byte_count'] <= MAX_SOURCE_BYTES, 'SOURCE_SIZE')
            if status == 'READ':
                _require(_hash(source['sha256']) and source['reason'] is None, 'READ_HASH')
                if key == 'token_metadata':
                    _require(isinstance(values, dict) and set(values) == {'mtime_ns', 'size'}
                             and all(type(v) is int and v >= 0 for v in values.values())
                             and source['byte_count'] is None
                             and source['sha256'] == _sha(_bytes(values)), 'METADATA')
                    _time(datetime.fromtimestamp(values['mtime_ns'] / 1e9, timezone.utc))
                else:
                    _require(type(source['byte_count']) is int and values == _project(key, values), 'VALUES')
            elif status == 'NOT_NEEDED':
                lifecycle = sources['lifecycle']
                _require(key == 'token_metadata' and source['reason'] == 'ISSUED_AT_AVAILABLE'
                         and source['sha256'] is None and source['byte_count'] is None and values is None
                         and lifecycle['status'] == 'READ'
                         and bool(lifecycle['values']['token_lifecycle']['issued_at']), 'SKIP')
            else:
                _require(status == 'UNKNOWN' and source['reason'] in UNKNOWN_REASONS
                         and values is None, 'UNKNOWN')
        return context
    except RenderContextError:
        raise
    except (KeyError, ValueError, TypeError, OverflowError, RecursionError, OSError) as exc:
        raise RenderContextError('RENDER_CONTEXT_MALFORMED') from exc


def publication_values(context):
    """Pure derivation from captured sources and the explicit observation time."""
    sources = context['sources']
    for key in ('consumer', 'lifecycle'):
        if sources[key]['status'] != 'READ':
            return {'error': key + ':' + sources[key]['reason']}
    issued = sources['lifecycle']['values']['token_lifecycle']['issued_at']
    if issued:
        anchor, age_source = _time(issued), 'issued_at'
    else:
        token = sources['token_metadata']
        if token['status'] != 'READ':
            return {'error': 'token_metadata:' + token['reason']}
        anchor = datetime.fromtimestamp(token['values']['mtime_ns'] / 1e9, timezone.utc)
        age_source = 'file_mtime'
    age = (_time(context['observed_at']) - anchor).total_seconds() / 86400.0
    if age < 0:
        return {'error': 'CREDENTIAL_ANCHOR_AFTER_OBSERVATION'}
    pending = sources['pending']
    return dict(sources['consumer']['values'], credential_age_days=age, age_source=age_source,
                pending=pending['values'] if pending['status'] == 'READ' else None,
                pending_reason=pending['reason'])
