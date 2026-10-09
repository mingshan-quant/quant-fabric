"""Main-only one-pass read-only SQL measurement; not dryrun, ingest or a grant."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import time

sys.dont_write_bytecode = True
CALLER_SHA = '8b1069e06ab9eed2a5d6b1f23327c101a366b93d8852acfada7745c8fb16d42c'


def measure(caller, common):
    started = time.monotonic()
    result = {'schema': 'worker165_r3_readonly_query_measurement_v1',
              'observed_utc': datetime.now(timezone.utc).isoformat(), 'task_id': caller.TASK,
              'caller_sha256': CALLER_SHA, 'sqlite_version': sqlite3.sqlite_version,
              'original_common_sha256': caller.COMMON_SHA, 'database_guard_seconds': 5,
              'guard_extended_or_reset': False, 'existing_task': None, 'query_calls': 0,
              'intent_created': False, 'original_CLI_calls': 0, 'Provider_calls': 0,
              'production_writes': 0, 'dispatch_qualified': False,
              'status': 'READONLY_QUERY_UNKNOWN_NO_RETRY'}
    db = None
    try:
        # This is the same original read-only connection, BEGIN and five-second
        # progress handler used by invoke. It is neither reset nor replaced.
        db = common.database()
        result['canonical_ceiling'] = common.ceiling(db)
        query_started = time.monotonic()
        result['query_calls'] = 1
        result['existing_task'] = caller.existing_task(db)
        result['query_seconds'] = time.monotonic()-query_started
        result['status'] = 'READONLY_QUERY_COMPLETED_NOT_DISPATCH_PERMISSION'
    except Exception as exc:
        result['error_type'] = type(exc).__name__
    finally:
        if db is not None:
            db.close()
    result['total_seconds'] = time.monotonic()-started
    return result


def main():
    path = Path(__file__).resolve().parent/'d_once.py'
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != CALLER_SHA:
        raise ValueError('fixed_R3_caller_identity_required')
    spec = importlib.util.spec_from_file_location('fixed_R3_caller_measure_only', path)
    caller = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(caller)
    caller.require_generation()
    common = caller.original_common()
    result = measure(caller, common)
    print(json.dumps(result))
    if result['status'] == 'READONLY_QUERY_UNKNOWN_NO_RETRY':
        return 2
    return 3 if result['existing_task'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
