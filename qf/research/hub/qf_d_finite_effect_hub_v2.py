"""Source-fixed adapter to the original API claim lock/canonical command.

The two routes must perform original node-bound authentication and secure
transport before calling this adapter. Registration writes only the original
task lifecycle projection; it never dispatches, adopts D, issues a grant, or
changes a historical charge. A missing ACK is reconciled by readback, not retry.
"""
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
from pathlib import Path
import sqlite3
import time
from types import CodeType, FunctionType

import qf_d_finite_effect_protocol_v2 as p
KERNEL_SHA = '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
INTERVAL_CODES = frozenset(('REGISTERED_INTERVAL_BOUND', 'CANONICAL_CLAIM_INTERVAL_BOUND'))


def registered_from_connection(connection, ledger):
    """All ACCEPTED registration commands through existing primary indexes.

    A later minimal lifecycle/retirement row cannot drop an occupied promise.
    No JSONL quarantine skip, latest-by-task omission, pending=0 substitution or
    time/status-based refund is used for this component.
    """
    import json
    started = time.monotonic()
    def bounded():
        p.need(0 <= time.monotonic()-started <= 2, 'REGISTERED_INTERVAL_BOUND')
    steps = 0
    def progress():
        nonlocal steps
        steps += 100
        return steps > 100000 or time.monotonic()-started > 2
    connection.set_progress_handler(progress,100)
    result, total = {}, 0
    try:
        rows = connection.execute('SELECT o.payload_json FROM commands c '
            'INDEXED BY sqlite_autoindex_commands_1 JOIN commits m ON m.command_id=c.command_id '
            'JOIN outbox o ON o.commit_seq=m.commit_seq '
            'WHERE c.command_id>=? AND c.command_id<? AND c.command_type=? '
            'AND o.ordinal=0 AND o.ledger_path=? ORDER BY c.command_id LIMIT 257',
            ('D_effect_register:','D_effect_register;','D_effect_register',str(ledger)))
        for count,row in enumerate(rows,1):
            bounded()
            p.need(count<=p.MAX_RECORDS,'NO_TRUNCATION_RECORD_BOUND')
            raw=row[0];total+=len(raw.encode('utf-8'))
            p.need(total<=2097152 and len(raw.encode('utf-8'))<=262144,'REGISTERED_BYTES_BOUND')
            task=json.loads(raw);record=p.validate_record(task.get(p.FIELD))
            p.need(task['task_id'] == record['task_id'],'ACCEPTED_REGISTRATION_IDENTITY')
            p.need(task['task_id'] not in result,'REGISTERED_TASK_CONFLICT')
            result[task['task_id']]=task
            bounded()
    finally:connection.set_progress_handler(None,0)
    # SQLite's VM callback does not observe JSON work, final cursor EOF or
    # callback cleanup. Their elapsed cost precedes this last pure check.
    bounded()
    return result


def registered_view(root,ledger):
    started=time.monotonic()
    database=Path(root)/'14_ledgers/v8_canonical_core.sqlite3'
    p.need(database.resolve()==database and database.stat().st_nlink==1,
           'ORIGINAL_DATABASE_IDENTITY')
    connection=sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=0.05,isolation_level=None)
    try:
        connection.execute('PRAGMA query_only=ON');connection.execute('PRAGMA cache_size=-2048')
        connection.execute('PRAGMA mmap_size=0');connection.execute('BEGIN')
        result=registered_from_connection(connection,ledger)
    finally:connection.close()
    p.need(0<=time.monotonic()-started<=2,'REGISTERED_INTERVAL_BOUND')
    return result


def source(namespace):
    p.need(type(namespace) is dict and p.sha(namespace.get('API_LOADED_SOURCE_SHA256')),
           'LOADED_API_IDENTITY')
    path = Path(namespace['__file__'])
    p.need(path.is_absolute() and path.resolve() == path and path.stat().st_size <= 1048576
        and hashlib.sha256(path.read_bytes()).hexdigest() == namespace['API_LOADED_SOURCE_SHA256'],
        'API_SOURCE_CHANGED')
    for name in ('latest_task_states', 'latest_node_state'):
        fn = namespace.get(name)
        p.need(type(fn) is FunctionType and fn.__globals__ is namespace, 'ORIGINAL_API_READER')
    def member(compiled,name):
        matches=[v for v in compiled.co_consts if type(v) is CodeType and v.co_name==name]
        p.need(len(matches)==1,'LOADED_SOURCE_BODY')
        return matches[0]
    compiled=compile(path.read_bytes(),str(path),'exec',dont_inherit=True)
    for name in ('latest_task_states','latest_node_state'):
        p.need(namespace[name].__code__ == member(compiled,name),'LOADED_SOURCE_BODY')
    # The adapter is assembled with this exact original kernel, not an injected
    # caller writer. Loaded code/file qualification is checked by the fixed
    # dependency manifest and again here at the mutation boundary.
    import v8_canonical_kernel as kernel
    p.need(namespace.get('v8_submit_command') is kernel.submit_command,
           'ORIGINAL_CANONICAL_WRITER')
    kernel_raw=Path(kernel.__file__).read_bytes()
    p.need(len(kernel_raw)<=131072 and hashlib.sha256(kernel_raw).hexdigest()==KERNEL_SHA,
           'ORIGINAL_KERNEL_SOURCE_CHANGED')
    compiled=compile(kernel_raw,kernel.__file__,'exec',dont_inherit=True)
    for name in ('submit_command','initialize','_connect','_normalize_projection','_command_document'):
        fn=getattr(kernel,name)
        p.need(type(fn) is FunctionType and fn.__globals__ is vars(kernel)
            and fn.__code__==member(compiled,name),'LOADED_SOURCE_BODY')
    return namespace['API_LOADED_SOURCE_SHA256']


def pending(connection, ledger):
    return connection.execute('SELECT 1 FROM outbox INDEXED BY outbox_pending_idx '
        'WHERE projected_at IS NULL AND ledger_path=? LIMIT 1', (str(ledger),)).fetchone() is not None


def actual_claim(connection, ledger, task_id):
    """Bounded tail of ACCEPTED original outbox, no JSONL omission authority."""
    import json
    started = time.monotonic()
    def bounded():
        p.need(0 <= time.monotonic()-started <= 2, 'CANONICAL_CLAIM_INTERVAL_BOUND')
    steps = 0
    def progress():
        nonlocal steps
        steps += 100
        return steps > 100000 or time.monotonic()-started > 2
    connection.set_progress_handler(progress, 100)
    total = 0
    found = None
    try:
        cursor = connection.execute('SELECT payload_json FROM outbox '
            'INDEXED BY sqlite_autoindex_outbox_2 WHERE ledger_path=? '
            'ORDER BY commit_seq DESC,ordinal DESC LIMIT 513', (str(ledger),))
        for count, row in enumerate(cursor, 1):
            bounded()
            p.need(count <= 512, 'CANONICAL_CLAIM_TAIL_BOUND')
            raw = row[0]
            total += len(raw.encode('utf-8'))
            p.need(total <= 2097152 and len(raw.encode('utf-8')) <= 262144,
                   'CANONICAL_CLAIM_BYTES_BOUND')
            task = json.loads(raw)
            if task.get('task_id') == task_id:
                found = task
                break
            bounded()
    finally:
        connection.set_progress_handler(None, 0)
    bounded()
    p.need(found is not None, 'ACCEPTED_CLAIM_UNOBSERVED')
    return found


def handle(namespace, request, *, register=False):
    stage = 'SOURCE'
    try:
        own = source(namespace)
        p.binding(request)
        root, ledger = namespace['PROJECT_ROOT'], namespace['TASKS_LEDGER']
        lock_path = namespace['TASK_CLAIM_LOCK']
        p.need(lock_path.resolve() == lock_path and lock_path.stat().st_nlink == 1,
               'ORIGINAL_CLAIM_LOCK')
        stage = 'CLAIM_LOCK'
        with lock_path.open('rb') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            stage = 'ORIGINAL_CURRENT_VIEW'
            states = namespace['latest_task_states']() if register else None
            node = namespace['latest_node_state']().get(request['node_id'])
            now = datetime.now(timezone.utc).isoformat()
            task = states.get(request['task_id']) if register else None
            if not register:
                occupied = registered_view(root,ledger)
                task = occupied.get(request['task_id'])
                record = p.reconcile_fence(task, request)
                return dict(p.acknowledgement(record, own),
                    registered_component=p.project(occupied, volume_id=request['volume_id'],
                        project_id=request['project_id'], excluding_effect_id=record['effect_id']),
                    canonical_write=False, readback_only=True)
            changed, ack, write = p.register(states, node, request, now, own)
            if not write:
                # Exact accepted row readback is reconciliation; no second
                # registration command, no replacement nonce, no retry effects.
                return dict(ack, canonical_write=False, reconciled_existing=True)
            expected = deepcopy(task)
            def check(connection):
                p.need(not pending(connection, ledger), 'ORIGINAL_TASK_PROJECTION_PENDING')
                current = actual_claim(connection, ledger, request['task_id'])
                # Canonical payload has no projection framing fields. Ignore
                # only original _v8 framing, not lifecycle/params/effects.
                normalize = lambda t:{k:v for k,v in t.items() if not k.startswith('_v8_')}
                p.need(normalize(current) == normalize(expected), 'ACCEPTED_CLAIM_CAS_CHANGED')
                p.need(source(namespace) == own, 'TERMINAL_API_SOURCE_CHANGED')
                terminal_node=namespace['latest_node_state']().get(request['node_id'])
                p.fence(current, request, terminal_node, datetime.now(timezone.utc).isoformat())
                # Last pure clock follows all fallible reader/source work and
                # expensive input validation. No I/O/callback after this point.
                finished=datetime.now(timezone.utc)
                p.need(finished<p.instant(current['lease_expires_at'])
                    and 0<=(finished-p.instant(terminal_node['timestamp'])).total_seconds()<=90,
                    'LEASE_EXPIRED')
            stage = 'CANONICAL_ACCEPT'
            command = 'D_effect_register:' + ack['record']['effect_id']
            receipt = namespace['v8_submit_command'](command, 'D_effect_register',
                [(ledger, changed)], root=root,
                metadata={'schema':p.SCHEMA, 'request_sha256':ack['record']['request_sha256']},
                precommit_check=check)
            stage = 'CANONICAL_READBACK'
            accepted = registered_view(root,ledger).get(request['task_id'], {})
            p.need(accepted.get(p.FIELD) == ack['record'], 'REGISTERED_PROJECTION_READBACK_UNKNOWN')
            p.need(source(namespace) == own, 'TERMINAL_API_SOURCE_CHANGED')
            return dict(ack, canonical_command_id=command,
                commit_seq=receipt.get('commit_seq'), reconciled_existing=False)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, sqlite3.Error) as error:
        code = p.safe_code(error.args[0] if type(error) is ValueError and len(error.args)==1 else None)
        if type(error) is ValueError and len(error.args)==1 and type(error.args[0]) is str:
            exact=error.args[0].removeprefix('D_effect:')
            if exact in INTERVAL_CODES:code=exact
        return dict(schema=p.SCHEMA, status='UNKNOWN_OCCUPIED_NO_RETRY', stage=stage,
            predicate=code,
            automatic_retry=False, raw_error_exported=False,
            external_pending_growth_bytes=None, external_pending_peak_bytes=None,
            full_external_pending_coverage=False, execution_eligible=False,
            old_charge_released=False, canonical_acceptance='UNKNOWN' if stage in
                ('CANONICAL_ACCEPT','CANONICAL_READBACK') else 'NOT_ATTEMPTED')
