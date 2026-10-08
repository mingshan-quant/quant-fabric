"""Versioned receiving-only adapter for the installed original Kanban API."""
import argparse
import dataclasses
import hashlib
import inspect
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
HOME = ROOT / '09_configs/hermes'
DB = HOME / 'kanban.db'
INSTALL = (ROOT / '06_services/hermes/hermes-agent').resolve()
OLD = ('t_0feef415', 't_9174d027')
CANDIDATE_SHA256 = '051e450a59b9f4ad4e4abb6d1aa1c664af90ff50bb7a932fd9c389932d066841'
REFS_SHA256 = '6957d5c5184e2285731eb6ae002e4458b3b7701348791e10041387758b700a12'


def raw(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(raw(value)).hexdigest()


def fixed(path, value):
    data = raw(value) + b'\n'
    if path.exists():
        assert path.read_bytes() == data, 'immutable_receipt_conflict:' + path.name
    else:
        with path.open('xb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())


def validate_row(row, body, title):
    assert row['body'] == body and row['title'] == title and row['status'] == 'blocked'
    assert row['assignee'] is None
    assert not any(row[k] for k in ('claim_lock', 'current_run_id', 'worker_pid',
                                  'started_at', 'completed_at', 'claim_expires'))


def rows_for(conn, key):
    return [dict(row) for row in conn.execute(
        'SELECT * FROM tasks WHERE idempotency_key=? ORDER BY created_at,id', (key,))]


def old_rows(conn):
    values = {}
    for task in OLD:
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (task,)).fetchone()
        assert row is not None, 'missing_old_task:' + task
        values[task] = dict(row)
    return values


def schema_rows(conn):
    return [tuple(row) for row in conn.execute(
        'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]


def register(conn, kb, body, key, title, had_intent, verify, expected_old_hashes=None):
    with kb.write_txn(conn):
        before, schema = old_rows(conn), schema_rows(conn)
        if expected_old_hashes is not None:
            assert {task: digest(row) for task, row in before.items()} == expected_old_hashes, 'old_preflight_drift_before_create'
        verify()
        prior = rows_for(conn, key)
        assert len(prior) <= 1, 'duplicate_all_state_key'
        if prior:
            validate_row(prior[0], body, title)
            task_id, created = prior[0]['id'], False
        else:
            assert not had_intent, 'intent_without_record_requires_reconciliation'
            changes = conn.total_changes
            task_id = kb.create_task(
                conn, title=title, body=body, assignee=None,
                created_by='Main-authorized Codex receiving agent',
                workspace_kind='scratch', workspace_path=None, project_id='',
                board='default', parents=(), initial_status='blocked',
                idempotency_key=key, max_runtime_seconds=300, max_retries=1,
                model_override=None, provider_override=None, skills=None,
                goal_mode=False, goal_max_turns=None, creator_task_id=None,
                session_id=None, completion_contract='local-only')
            assert conn.total_changes - changes == 3, 'unexpected_native_mutation_shape'
            created = True
        records = rows_for(conn, key)
        assert len(records) == 1 and records[0]['id'] == task_id
        validate_row(records[0], body, title)
        assert conn.execute('SELECT count(*) FROM task_runs WHERE task_id=?',
                            (task_id,)).fetchone()[0] == 0
        assert old_rows(conn) == before, 'old_task_mutation'
        assert schema_rows(conn) == schema, 'schema_mutation'
        verify()
    return task_id, created, {task: digest(row) for task, row in before.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('preflight', 'register', 'readback'))
    args = parser.parse_args()
    candidate_bytes = (HERE / 'CANDIDATE.json').read_bytes()
    assert hashlib.sha256(candidate_bytes).hexdigest() == CANDIDATE_SHA256, 'candidate_identity_drift'
    candidate = json.loads(candidate_bytes)
    request = json.loads(candidate['body_utf8'])
    refs = json.loads((HERE / 'EVIDENCE_REFS.json').read_bytes())
    request['evidence_refs'] = refs
    request['metadata_not_execution_grant'] = {
        'native_max_runtime_seconds': 300, 'native_max_retries': 1,
        'execution_caps': 0, 'activation_requires_separate_valid_resource_and_issuer': True}
    body_bytes = raw(request)
    body = body_bytes.decode()
    key = 'factory-b-r3-reception:' + hashlib.sha256(body_bytes).hexdigest()
    title = candidate['create_kwargs_candidate']['title']
    os.environ.update(HERMES_HOME=str(HOME), HERMES_KANBAN_DB=str(DB),
                      HERMES_KANBAN_BOARD='default', PYTHONDONTWRITEBYTECODE='1')
    assert DB.is_file() and HERE.is_dir()
    denied = []

    def audit(event, values):
        if event.startswith('socket.') or event in (
                'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
            denied.append(event)
            raise PermissionError('receiving_only:no_network_process')
        if event == 'sqlite3.connect':
            path = str(values[0]).split('?', 1)[0].removeprefix('file:')
            assert Path(path).resolve() == DB.resolve(), 'other_database_forbidden'
        if event == 'open' and not isinstance(values[0], int):
            path, mode, flags = Path(os.fsdecode(values[0])), values[1], values[2]
            assert path.name not in ('.env', 'auth.json', 'credentials.json',
                                     'canonical_delivery_acceptance.key'), 'secret_not_needed'
            writes = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and bool(flags & (
                    os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
            if writes:
                resolved = path.resolve()
                database_files = {Path(str(DB) + suffix).resolve()
                                  for suffix in ('', '-wal', '-shm', '-journal')}
                assert resolved in database_files or resolved.is_relative_to(HERE), 'other_write_forbidden'

    sys.addaudithook(audit)
    sys.path.insert(0, str(INSTALL))
    from hermes_cli import kanban_db as kb
    from hermes_cli import kanban_db_connect as kbc
    expected = candidate['native_expected']
    assert str(inspect.signature(kb.create_task)) == expected['create_signature']
    assert str(inspect.signature(kb.write_txn)) == expected['write_signature']
    assert 'blocked' in kb.VALID_INITIAL_STATUSES
    assert kb.kanban_db_path(board='default').resolve() == DB.resolve()
    for module in (kb, kbc):
        pin = expected['origins'][module.__name__]
        assert Path(module.__file__).resolve() == Path(pin['path']).resolve()
        assert hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest() == pin['sha256']

    def verify():
        assert hashlib.sha256((HERE / 'CANDIDATE.json').read_bytes()).hexdigest() == CANDIDATE_SHA256
        assert hashlib.sha256((HERE / 'EVIDENCE_REFS.json').read_bytes()).hexdigest() == REFS_SHA256
        assert request['caps'] == {name: 0 for name in (
            'model', 'Provider', 'Worker', 'engine', 'dispatch', 'retries',
            'signature', 'Registry', 'Root', 'newpaid')}, 'nonzero_execution_caps'
        assert all(request[name] is False for name in (
            'assigned', 'unblocked', 'dispatch', 'claim_completed', 'formal_acceptance',
            'grant', 'new_mission', 'new_research_ticket')), 'not_receiving_only'
        assert request['upper_budget'] is None and request['expiry'] is None
        for module in (kb, kbc):
            pin = expected['origins'][module.__name__]
            assert Path(module.__file__).resolve() == Path(pin['path']).resolve()
            assert hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest() == pin['sha256'], 'native_source_drift'
        root = request['scope']['Root']
        assert hashlib.sha256(Path(root['pointer']).read_bytes()).hexdigest() == root['pointer_sha256']
        assert hashlib.sha256(Path(root['path']).read_bytes()).hexdigest() == root['sha256']
        for ref in request['scope']['four_preimages'].values():
            path = Path(ref['path'])
            assert path.is_file() and path.stat().st_size == ref['bytes'], 'preimage_size_drift'
            assert hashlib.sha256(path.read_bytes()).hexdigest() == ref['sha256'], 'preimage_hash_drift'
        for ref in refs:
            path = Path(ref['path'])
            assert path.is_file() and path.stat().st_size == ref['bytes'], 'evidence_missing_or_size_drift'
            assert hashlib.sha256(path.read_bytes()).hexdigest() == ref['sha256'], 'evidence_hash_drift'
        assert not denied

    verify()
    conn = sqlite3.connect(DB.as_uri() + '?mode=' + ('rw' if args.mode == 'register' else 'ro'),
                           uri=True, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA busy_timeout=5000')
    conn.execute('PRAGMA foreign_keys=ON')
    if args.mode != 'register':
        conn.execute('PRAGMA query_only=ON')
    assert [dict(row) for row in conn.execute('PRAGMA table_info(tasks)')] == expected['tasks_columns']
    preflight = {'utc': datetime.now(timezone.utc).isoformat(), 'mode': args.mode,
                 'interpreter': sys.executable, 'installation': str(INSTALL),
                 'idempotency_key': key, 'body_sha256': hashlib.sha256(body_bytes).hexdigest(),
                 'body_bytes': len(body_bytes), 'old_task_row_hashes':
                 {task: digest(row) for task, row in old_rows(conn).items()},
                 'evidence_refs': refs, 'source_bound': True, 'denied_events': denied}
    if args.mode == 'preflight':
        preflight['same_key_records'] = len(rows_for(conn, key))
        print(json.dumps(preflight, sort_keys=True))
        conn.close()
        return
    created = False
    if args.mode == 'register':
        intent = HERE / 'submission-intent.json'
        value = {'key': key, 'body_sha256': preflight['body_sha256'],
                 'mode': 'BLOCKED_RECEIVING_ONLY', 'outcome': 'MAY_COMMIT_NO_BLIND_RETRY'}
        had_intent = intent.exists()
        fixed(intent, value)
        fixed(HERE / 'BOUND_REQUEST.json', request)
        task_id, created, old_hashes = register(
            conn, kb, body, key, title, had_intent, verify,
            expected_old_hashes=preflight['old_task_row_hashes'])
        assert old_hashes == preflight['old_task_row_hashes']
    else:
        records = rows_for(conn, key)
        assert len(records) == 1, 'missing_or_duplicate_record'
        task_id = records[0]['id']
    records = rows_for(conn, key)
    assert len(records) == 1
    validate_row(records[0], body, title)
    native = dataclasses.asdict(kb.get_task(conn, task_id))
    events = [dict(row) for row in conn.execute(
        'SELECT * FROM task_events WHERE task_id=? ORDER BY id', (task_id,))]
    runs = [dict(row) for row in conn.execute('SELECT * FROM task_runs WHERE task_id=?', (task_id,))]
    assert not runs and {event['kind'] for event in events} == {'created', 'blocked'}
    assert {task: digest(row) for task, row in old_rows(conn).items()} == preflight['old_task_row_hashes']
    verify()
    conn.close()
    result = dict(preflight, status='CREATED_BLOCKED_RECEIVING_ONLY' if created else 'EXACT_BLOCKED_READBACK',
                  task_id=task_id, created=created, native_readback=native, events=events, runs=runs,
                  original_tasks_preserved=True, schema_unchanged=True, assigned=False,
                  claim_completed=False, formal_acceptance=False, grant=False,
                  model_calls=0, Provider_calls=0, Worker_calls=0, signatures=0, Registry_writes=0)
    fixed(HERE / ('native-receipt.json' if args.mode == 'register' else 'native-readback.json'), result)
    print(json.dumps({k: v for k, v in result.items() if k not in ('native_readback', 'events', 'evidence_refs')}, sort_keys=True))


if __name__ == '__main__':
    main()
