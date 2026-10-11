"""Read-only structural evidence, never a canonical coverage certificate."""
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import time

ROOT = Path('/opt/quant-fabric')
PATHS = (ROOT / '02_tasks/tasks.jsonl', ROOT / '14_ledgers/tasks.jsonl')
LIMIT = 128 * 1024 * 1024
ROW = 262144


def shape(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def label(value):
    if value is None:
        return 'null_or_absent'
    if isinstance(value, str) and re.fullmatch('[A-Za-z0-9_:-]{1,64}', value):
        return value
    return 'redacted_type_' + type(value).__name__


def timeout(*_):
    raise TimeoutError('bounded_read')


def main():
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(15)
    latest, sources = {}, []
    result = {'read_only': True, 'task_calls': 0, 'database_opened': False,
              'canonical_coverage_certified': False, 'historical_record_changed': False}
    try:
        for index, path in enumerate(PATHS):
            before = path.lstat()
            assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            assert before.st_size <= LIMIT
            digest, rows, malformed, offset = hashlib.sha256(), 0, [], 0
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as handle:
                assert shape(os.fstat(handle.fileno())) == shape(before)
                while True:
                    raw = handle.readline(ROW + 1)
                    if not raw:
                        break
                    rows += 1
                    assert rows <= 65536 and len(raw) <= ROW and raw.endswith(b'\n')
                    digest.update(raw)
                    try:
                        item = json.loads(raw)
                    except (ValueError, UnicodeError):
                        assert len(malformed) < 16
                        malformed.append({'line': rows, 'offset': offset, 'bytes': len(raw),
                                          'sha256': hashlib.sha256(raw).hexdigest()})
                        offset += len(raw)
                        continue
                    offset += len(raw)
                    if not isinstance(item, dict) or not isinstance(item.get('task_id'), str):
                        continue
                    identity = hashlib.sha256(item['task_id'].encode()).hexdigest()
                    status = item.get('status')
                    keys = sorted(k for k in item if re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,63}', k))
                    latest[identity] = {
                        'task_id_sha256': identity, 'ledger': index, 'line': rows,
                        'row_sha256': hashlib.sha256(raw).hexdigest(),
                        'status_present': 'status' in item, 'status': label(status),
                        'valid_status_identifier': isinstance(status, str) and 0 < len(status) <= 64
                            and status == status.strip() and not any(c in status for c in '\x00\r\n'),
                        'keys': keys[:48], 'key_count': len(item),
                        'event': label(item.get('event') or item.get('event_type')),
                        'task_type': label(item.get('task_type')),
                        'node_relation': 'local-01' if 'local-01' in
                            (item.get('target_node'), item.get('claimed_by')) else 'other_or_unassigned'}
                assert shape(os.fstat(handle.fileno())) == shape(before) == shape(path.lstat())
            sources.append({'path': str(path), 'bytes': offset, 'rows': rows,
                            'sha256': digest.hexdigest(), 'malformed': malformed})
        bad = [v for _, v in sorted(latest.items()) if not v['valid_status_identifier']]
        result.update(status='STRUCTURAL_READ_COMPLETE_NOT_COVERAGE', sources=sources,
                      latest_count=len(latest), invalid_status_count=len(bad),
                      status_counts=dict(collections.Counter(v['status'] for v in latest.values())),
                      invalid_status_examples=bad[:8], examples_truncated=len(bad) > 8)
    except Exception as error:
        result.update(status='READ_INCOMPLETE', error_type=type(error).__name__, sources=sources)
    finally:
        signal.alarm(0)
    encoded = json.dumps(result, sort_keys=True, separators=(',', ':'))
    assert len(encoded.encode()) <= 16384
    print(encoded)
    return 0 if result['status'] == 'STRUCTURAL_READ_COMPLETE_NOT_COVERAGE' else 2


if __name__ == '__main__':
    raise SystemExit(main())
