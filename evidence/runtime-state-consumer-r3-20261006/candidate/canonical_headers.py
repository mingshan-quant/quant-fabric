"""Fixed metadata queries on a caller-owned, qualified read-only connection.

No DB opener, root guess, file writer, arbitrary SQL, dynamic imports or services.
Caller supplies a dedicated mode=ro connection under the original OS read-only
profile; query_only is necessary but does NOT attest URI mode or WAL behavior.
"""
import json
import os
import sqlite3
import time

from runtime_visibility import bounded, digest, iso, observation, require

VERSION = 'canonical_headers_r3'
TASK_FIELDS = {
    'task_id': '$.task_id', 'task_type': '$.task_type', 'status': '$.status',
    'claim_id': '$.claim_id', 'node_id': '$.node_id', 'target_node': '$.target_node',
    'result_id': '$.result_id', 'result_status': '$.result_status',
    'timestamp': '$.timestamp', 'claimed_at': '$.claimed_at',
    'running_at': '$.running_at', 'completed_at': '$.completed_at',
}
RESULT_FIELDS = {
    'task_id': '$.task_id', 'result_id': '$.result_id',
    'result_claim_id': '$.producer_attestation.lineage.claim_id',
    'engine_started': '$.details.engine_started',
    'run_id': '$.details.structured_backtest_result.native_execution_conformance.report.observed.run_id',
    'timestamp': '$.timestamp',
}
READ_COLUMNS = {
    'commits': {'commit_seq', 'commit_sha256', 'created_at'},
    'outbox': {'ledger_path', 'commit_seq', 'ordinal', 'payload_sha256', 'payload_json'},
}


def authorize(action, first, second, database, trigger):
    if trigger is not None:
        return sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_TRANSACTION):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and database == 'main' and second in READ_COLUMNS.get(first, set()):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and second == 'json_extract':
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def projection(fields):
    # Static source constants only, never caller-provided JSON paths or SQL.
    return 'json_extract(o.payload_json,' + ','.join("'"+p+"'" for p in fields.values()) + ')'


def decode(values, fields, kind):
    seq, ordinal, sha, committed, projected = values
    raw = json.loads(projected)
    require(type(raw) is list and len(raw) == len(fields), 'HEADER_JSON_SHAPE')
    # Container/object values are never surfaced as scalar identifiers.
    require(all(v is None or type(v) in (str, int, float, bool) for v in raw), 'HEADER_NOT_SCALAR')
    row = dict(zip(fields, raw))
    row.update(kind=kind, commit_seq=seq, ordinal=ordinal, payload_sha256=sha, committed_at=committed)
    bounded(row)
    return row


def read_headers(conn, *, database_path, task_ledger, result_ledger,
                 observed_at, collected_at, row_limit=128, timeout_seconds=2):
    """One bounded snapshot. Returns observation; errors UNKNOWN, never zero.

    Owns transaction, progress handler and authorizer on a dedicated connection;
    rejects an existing transaction. Caller opens/closes the connection and owns
    actual URI/OS/path/hash qualification. No connection/DB state is refreshed.
    """
    iso(observed_at); iso(collected_at)
    require(type(conn) is sqlite3.Connection and not conn.in_transaction, 'DEDICATED_CONNECTION_REQUIRED')
    require(type(row_limit) is int and 1 <= row_limit <= 128, 'HEADER_ROW_BUDGET')
    require(type(timeout_seconds) in (int,float) and 0 < timeout_seconds <= 2, 'HEADER_TIME_BUDGET')
    paths = [database_path, task_ledger, result_ledger]
    require(all(type(p) is str and os.path.isabs(p) and os.path.normpath(p) == p for p in paths), 'EXPLICIT_PATH_BINDING')
    parent = os.path.dirname(database_path)
    require(os.path.basename(database_path) == 'v8_canonical_core.sqlite3' and
            task_ledger == os.path.join(parent,'tasks.jsonl') and result_ledger == os.path.join(parent,'results.jsonl'), 'CANONICAL_LEDGER_BINDING')
    require(conn.execute('PRAGMA query_only').fetchone() == (1,), 'QUERY_ONLY_REQUIRED')
    databases = conn.execute('PRAGMA database_list').fetchall()
    require(len(databases) == 1 and databases[0][1:] == ('main',database_path), 'DATABASE_IDENTITY_OR_ATTACH_CONFLICT')
    deadline = time.monotonic()+timeout_seconds
    status, reason = 'READ', None
    data = {'rows': [], 'truncated': True, 'watermark': None,
            'coverage_scope': 'RECENT_TASK_HEADERS_AND_SAME_COMMIT_RESULT_HEADERS',
            'source_mode': 'CALLER_MUST_QUALIFY_MODE_RO_AND_OS_READONLY',
            'row_limit': row_limit, 'timeout_seconds': timeout_seconds}
    conn.set_authorizer(authorize)
    conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 500)
    try:
        conn.execute('BEGIN')
        wm = conn.execute('SELECT commit_seq,commit_sha256,created_at FROM commits ORDER BY commit_seq DESC LIMIT 1').fetchone()
        if wm:
            data['watermark'] = dict(zip(('commit_seq','commit_sha256','created_at'),wm))
        query = ('SELECT o.commit_seq,o.ordinal,o.payload_sha256,c.created_at,'+projection(TASK_FIELDS)+
                 ' FROM outbox o JOIN commits c ON c.commit_seq=o.commit_seq WHERE o.ledger_path=?'
                 ' ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT ?')
        tasks = conn.execute(query,(task_ledger,row_limit+1)).fetchall()
        data['truncated'] = len(tasks)>row_limit
        seen = set()
        for values in tasks[:row_limit]:
            require(time.monotonic()<deadline, 'HEADER_DEADLINE')
            row = decode(values,TASK_FIELDS,'task'); data['rows'].append(row)
            if row.get('result_id') and row['commit_seq'] not in seen:
                seen.add(row['commit_seq'])
                result_query = ('SELECT o.commit_seq,o.ordinal,o.payload_sha256,c.created_at,'+projection(RESULT_FIELDS)+
                    ' FROM outbox o JOIN commits c ON c.commit_seq=o.commit_seq'
                    ' WHERE o.ledger_path=? AND o.commit_seq=? ORDER BY o.ordinal LIMIT 3')
                results = conn.execute(result_query,(result_ledger,row['commit_seq'])).fetchall()
                require(len(results)<=2, 'RESULT_HEADER_MULTIPLICITY')
                data['rows'].extend(decode(v,RESULT_FIELDS,'result') for v in results)
        require(len(data['rows'])<=256 and time.monotonic()<deadline, 'HEADER_TOTAL_BUDGET')
    except (sqlite3.Error,ValueError,TypeError,KeyError,OverflowError) as exc:
        status, reason = 'UNKNOWN', 'CANONICAL_QUERY_OR_BUDGET_OR_HEADER_FAILURE'
        data = {**data,'rows':[],'truncated':True,'watermark':None}
        if isinstance(exc,sqlite3.Error):
            data['sqlite_failure'] = {'code':getattr(exc,'sqlite_errorcode',None),
                'name':getattr(exc,'sqlite_errorname',None)}
    finally:
        # Rollback is read-snapshot cleanup, not ledger mutation. Deadline may
        # already have elapsed, so detach progress before cleanup.
        conn.set_progress_handler(None,0)
        if conn.in_transaction:
            conn.rollback()
        conn.set_authorizer(None)
    return observation(data,source_version=VERSION,source_hash=digest(data),
        source_hash_kind='PROJECTED_HEADERS',observed_at=observed_at,collected_at=collected_at,
        event_at=data['watermark']['created_at'] if data['watermark'] else None,
        coverage_complete=status=='READ' and not data['truncated'],status=status,reason=reason)
