"""R51 fixed original-ledger CAS candidate, Python 3.6+; NOT DEPLOYED.

The single engineering authority is STATE/OPERATING_LEDGER.json. The lock is
only a mutex. PRECLAIM_REVIEW and observations are root-produced evidence,
not another lease and not claimant-supplied facts. This module cannot create
those evidence files. Missing/UNKNOWN reconciliation always refuses claim.
"""
import copy
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import stat
import sys
import time

STATE = Path('/var/lib/quant-fabric-r51-engineering')
CUSTODY = Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY')
AUDIT = Path('/var/log/quant-fabric-r51/main-cas.jsonl')
INDEX = 'A0_20261028T121104Z/INDEX.json'
ORIGINAL = 'A0_20261028T121104Z/post-seal/closeout-231/OPERATING_LEDGER.json'
CHECKPOINT = 'A0_20261028T121104Z/post-seal/closeout-231/A0_CHECKPOINT231_DELTA.json'
INDEX_SHA = '89cf26412cfdf51c70a612d1acc8964846a962856afce54ee6e54985b2811534'
ORIGINAL_SHA = '870304f3fe8858971ba9c5abfb2bb346ee148031542e4f8de1eb5d5a91b6b15b'
CHECKPOINT_SHA = '21ea460cdc30d3cd473b481c5cc3774f7b413c9d888c60f488036cebb055510e'
LEDGER = 'OPERATING_LEDGER.json'
LOCK = '.ledger-transaction.lock'
PENDING = '.OPERATING_LEDGER.pending'
PREFLIGHT = 'PRECLAIM_REVIEW.json'
MAX_LEDGER = 2000000
MAX_PROOF = 32768
MAX_STDIN = 2048
MAX_AUDIT = 4000000
INPUT_SECONDS = 2.0
MAX_PROOF_SECONDS = 600
TASK_RE = r'[a-z0-9][a-z0-9-]{7,63}'
HASH_RE = r'[0-9a-f]{64}'
REQUEST_FIELDS = {'schema', 'expected_revision', 'expected_sha256', 'preflight_sha256', 'nonce'}
REQUEST_SCHEMA = 'qf.r51.main-claim.request.v1'
REVIEW_SCHEMA = 'qf.r51.main-preclaim-review.v1'
HANDOFF_SCHEMA = 'qf.r51.main-handoff.v1'
RECEIPT_SCHEMA = 'qf.r51.main-claim-receipt.v1'
WRITER = {'principal': 'qfmain', 'node': 'mac-mini'}
OBSERVATIONS = {
    'last_call': ('HUB_ENGINEERING_LAST_CALL.json', 'qf.r51.hub-last-call-review.v1',
                  {'last_call': 'RECONCILED', 'unknown_side_effects': 'NONE_CONFIRMED',
                   'prior_main_frozen': 'CONFIRMED'}),
    'inflight': ('HUB_ENGINEERING_INFLIGHT.json', 'qf.r51.hub-inflight-review.v1',
                 {'engineering_inflight': 'NONE_CONFIRMED'}),
    'outbox': ('HUB_ENGINEERING_OUTBOX.json', 'qf.r51.hub-outbox-review.v1',
               {'outbox': 'RECONCILED', 'unknown_results': 'NONE_CONFIRMED'}),
}


class Denied(ValueError):
    pass


def need(condition, reason):
    if not condition:
        raise Denied(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8') + b'\n'


def decode(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            need(key not in result, 'duplicate_json_field')
            result[key] = value
        return result
    def constant(value):
        raise Denied('nonfinite_json')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeError, ValueError, RecursionError):
        raise Denied('invalid_json')
    need(type(value) is dict, 'json_object_required')
    return value


def is_hash(value):
    return type(value) is str and re.fullmatch(HASH_RE, value) is not None


def stamp(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def epoch(value):
    need(type(value) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value), 'timestamp_shape')
    try:
        return datetime.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        raise Denied('timestamp_value')


def safe_stat(info, owner_uid, directory=False, private=False):
    need(info.st_uid == owner_uid, 'unexpected_owner')
    need(not info.st_mode & 0o022, 'writable_by_others')
    need(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode), 'unexpected_file_type')
    if private:
        need(stat.S_IMODE(info.st_mode) == (0o700 if directory else 0o600), 'private_mode_required')
    if not directory:
        need(info.st_nlink == 1, 'hardlink_not_allowed')


def open_directory(path, owner_uid=0, private=False):
    path = Path(path)
    need(path.is_absolute() and '..' not in path.parts, 'fixed_path_shape')
    need(hasattr(os, 'O_NOFOLLOW') and hasattr(os, 'O_DIRECTORY'), 'nofollow_unavailable')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        root = os.fstat(fd)
        need(root.st_uid == 0 and not root.st_mode & 0o022, 'unsafe_root_ancestor')
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            need(stat.S_ISDIR(info.st_mode) and info.st_uid in (0, owner_uid)
                 and not info.st_mode & 0o022, 'unsafe_parent')
        safe_stat(os.fstat(fd), owner_uid, directory=True, private=private)
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_leaf(directory, name, limit, owner_uid=0, private=True, optional=False, allow_empty=False):
    fd = None
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        before = os.fstat(fd)
        safe_stat(before, owner_uid, private=private)
        need((0 if allow_empty else 1) <= before.st_size <= limit, 'file_size_bound')
        blocks, remaining = [], limit + 1
        while remaining:
            block = os.read(fd, min(65536, remaining))
            if not block:
                break
            blocks.append(block)
            remaining -= len(block)
        raw = b''.join(blocks)
        after = os.fstat(fd)
        identity = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns, x.st_nlink)
        need(identity(before) == identity(after) and len(raw) == before.st_size, 'file_changed_during_read')
        need(len(raw) <= limit, 'file_size_bound')
        return raw
    except FileNotFoundError:
        if optional:
            return None
        raise Denied('required_file_missing')
    finally:
        if fd is not None:
            os.close(fd)


def custody_object(root, relative, expected, owner_uid=0):
    directory = open_directory(Path(root).joinpath(*relative.split('/')[:-1]), owner_uid)
    try:
        raw = read_leaf(directory, relative.split('/')[-1], MAX_LEDGER, owner_uid, private=False)
        need(sha(raw) == expected, 'custody_hash_mismatch')
        return raw
    finally:
        os.close(directory)


def load_original(custody=CUSTODY, owner_uid=0):
    custody_object(custody, INDEX, INDEX_SHA, owner_uid)
    raw = custody_object(custody, ORIGINAL, ORIGINAL_SHA, owner_uid)
    checkpoint = custody_object(custody, CHECKPOINT, CHECKPOINT_SHA, owner_uid)
    value = decode(raw)
    need(value.get('schema') == 'original_Mission_operating_ledger_v1'
         and type(value.get('revision')) is int and value['revision'] == 231
         and value.get('last_delta', {}).get('sha256') == sha(checkpoint)
         and value.get('R46', {}).get('closeout', {}).get('machine_CAS_lease') == 'NOT_IMPLEMENTED_NOT_CLAIMED',
         'original_231_contract')
    return raw


def lock_state(directory, owner_uid=0, create=False):
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if create:
        flags |= os.O_CREAT
    fd = os.open(LOCK, flags, 0o600, dir_fd=directory)
    try:
        safe_stat(os.fstat(fd), owner_uid, private=True)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Denied('transaction_busy')
        return fd
    except BaseException:
        os.close(fd)
        raise


def write_all(fd, raw):
    position = 0
    while position < len(raw):
        count = os.write(fd, raw[position:])
        need(count > 0, 'short_write')
        position += count


def persist(directory, raw, owner_uid=0, create_only=False, fault=None):
    """One canonical authority; failed commit acknowledgement is UNKNOWN.

    fault is fixture-only and never reachable from CLI/JSON/environment.
    A crash leaving PENDING refuses another write until root reconciles it.
    """
    fd, replaced = None, False
    try:
        try:
            fd = os.open(PENDING, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
        except FileExistsError:
            raise Denied('pending_write_requires_status_and_root_reconciliation')
        safe_stat(os.fstat(fd), owner_uid, private=True)
        write_all(fd, raw)
        os.fsync(fd)
        if fault:
            fault('after_file_fsync')
        if create_only:
            os.link(PENDING, LEDGER, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
            replaced = True
            os.unlink(PENDING, dir_fd=directory)
        else:
            os.replace(PENDING, LEDGER, src_dir_fd=directory, dst_dir_fd=directory)
            replaced = True
        if fault:
            fault('after_replace')
        os.fsync(directory)
        if fault:
            fault('after_directory_fsync')
    except BaseException:
        if replaced:
            raise Denied('write_result_unknown_check_status')
        raise
    finally:
        if fd is not None:
            os.close(fd)
        if not replaced:
            # Only remove a pending file that THIS invocation created.
            if fd is not None:
                try:
                    os.unlink(PENDING, dir_fd=directory)
                    os.fsync(directory)
                except OSError:
                    pass


def restore_original(state=STATE, custody=CUSTODY, owner_uid=0, fault=None):
    """Root bootstrap only; qfmain dispatcher never routes this function."""
    original = load_original(custody, owner_uid)
    directory = open_directory(state, owner_uid, private=True)
    lock = None
    try:
        lock = lock_state(directory, owner_uid, create=True)
        existing = read_leaf(directory, LEDGER, MAX_LEDGER, owner_uid, optional=True)
        if existing is not None:
            need(existing == original, 'restore_destination_differs_no_overwrite')
            return {'state': 'ALREADY_RESTORED_EXACT_231', 'sha256': sha(existing), 'revision': 231}
        persist(directory, original, owner_uid, create_only=True, fault=fault)
        need(read_leaf(directory, LEDGER, MAX_LEDGER, owner_uid) == original, 'restore_readback_failed')
        return {'state': 'RESTORED_EXACT_231', 'sha256': sha(original), 'revision': 231}
    finally:
        if lock is not None:
            os.close(lock)
        os.close(directory)


def parse_command(command):
    need(type(command) is str and len(command) <= 160, 'command_bound')
    if command == 'engineering ledger-read':
        return 'read', None
    match = re.fullmatch(r'engineering ledger-(status|claim) (' + TASK_RE + r')', command)
    need(match is not None, 'command_not_allowed')
    return match[1], match[2]


def request(raw):
    need(type(raw) is bytes and 0 < len(raw) <= MAX_STDIN, 'stdin_bound')
    value = decode(raw)
    need(set(value) == REQUEST_FIELDS and value['schema'] == REQUEST_SCHEMA, 'request_schema')
    need(type(value['expected_revision']) is int and value['expected_revision'] >= 0, 'revision_shape')
    need(all(is_hash(value[k]) for k in ('expected_sha256', 'preflight_sha256', 'nonce')), 'request_hash_shape')
    return value


def validate_preflight(directory, task, req, custody, owner_uid, now):
    raw = read_leaf(directory, PREFLIGHT, MAX_PROOF, owner_uid)
    need(sha(raw) == req['preflight_sha256'], 'preflight_hash_mismatch')
    value = decode(raw)
    fields = {'schema', 'task_id', 'nonce', 'expected_revision', 'expected_sha256',
              'issued_at', 'expires_at', 'writer', 'decision', 'historical_freeze', 'sources'}
    need(set(value) == fields and value['schema'] == REVIEW_SCHEMA, 'preflight_schema')
    need(value['task_id'] == task and value['nonce'] == req['nonce'] and value['writer'] == WRITER,
         'preflight_identity')
    need(value['expected_revision'] == req['expected_revision']
         and type(value['expected_revision']) is int
         and value['expected_sha256'] == req['expected_sha256'], 'preflight_preimage')
    issued, expires = epoch(value['issued_at']), epoch(value['expires_at'])
    need(issued <= now <= expires and 0 < expires - issued <= MAX_PROOF_SECONDS, 'preflight_expired_or_future')
    need(value['decision'] == 'ALLOW_CLAIM', 'preflight_unknown_or_denied')
    need(value['historical_freeze'] == {'object_id': 'checkpoint231', 'sha256': CHECKPOINT_SHA,
                                      'json_pointer': '/Main_engineering'}, 'historical_freeze_pointer')
    checkpoint = decode(custody_object(custody, CHECKPOINT, CHECKPOINT_SHA, owner_uid))
    need(checkpoint.get('Main_engineering') == 'QUIESCENT_RE_FROZEN_AFTER_A0', 'historical_freeze_unknown')
    sources = value['sources']
    need(type(sources) is dict and set(sources) == set(OBSERVATIONS), 'preflight_source_set')
    for key, (name, schema, checks) in OBSERVATIONS.items():
        source = sources[key]
        need(type(source) is dict and set(source) == {'file', 'sha256', 'json_pointer'}
             and source['file'] == name and source['json_pointer'] == '/checks'
             and is_hash(source['sha256']), 'preflight_source_pointer')
        body = read_leaf(directory, name, MAX_PROOF, owner_uid)
        need(sha(body) == source['sha256'], 'preflight_source_hash')
        proof = decode(body)
        need(set(proof) == {'schema', 'task_id', 'nonce', 'expected_revision', 'expected_sha256',
                            'observed_at', 'checks', 'source_refs'} and proof['schema'] == schema,
             'observation_schema')
        need(proof['task_id'] == task and proof['nonce'] == req['nonce']
             and type(proof['expected_revision']) is int
             and proof['expected_revision'] == req['expected_revision']
             and proof['expected_sha256'] == req['expected_sha256'], 'observation_identity')
        observed = epoch(proof['observed_at'])
        need(issued - 60 <= observed <= issued and proof['checks'] == checks, 'current_observation_unknown')
        refs = proof['source_refs']
        need(type(refs) is list and 1 <= len(refs) <= 16, 'observation_refs_required')
        for ref in refs:
            need(type(ref) is dict and set(ref) == {'source_id', 'sha256', 'json_pointer'}
                 and type(ref['source_id']) is str and re.fullmatch(r'[a-z0-9][a-z0-9._-]{1,95}', ref['source_id'])
                 and is_hash(ref['sha256']) and type(ref['json_pointer']) is str
                 and re.fullmatch(r'/[A-Za-z0-9_~/-]{1,191}', ref['json_pointer']), 'observation_ref_shape')
    return value


def receipt_for(value, task):
    handoff = value.get('engineering_handoff')
    if handoff is None:
        need(value.get('current_engineering_writer') is None, 'writer_without_receipt')
        return None
    need(type(handoff) is dict and set(handoff) == {'schema', 'claims'}
         and handoff['schema'] == HANDOFF_SCHEMA and type(handoff['claims']) is dict
         and len(handoff['claims']) == 1, 'handoff_contract')
    fields = {'schema', 'task_id', 'request_sha256', 'nonce', 'preflight_sha256',
              'previous_revision', 'previous_ledger_sha256', 'committed_revision',
              'claimed_at', 'writer', 'prior_machine_CAS_lease', 'receipt_id'}
    for key, receipt in handoff['claims'].items():
        need(type(receipt) is dict and set(receipt) == fields
             and receipt['schema'] == RECEIPT_SCHEMA and receipt['task_id'] == key
             and re.fullmatch(TASK_RE, key) and receipt['writer'] == WRITER
             and all(is_hash(receipt[k]) for k in ('receipt_id', 'request_sha256', 'nonce',
                       'preflight_sha256', 'previous_ledger_sha256'))
             and type(receipt['previous_revision']) is int and receipt['previous_revision'] == 231
             and type(receipt['committed_revision']) is int and receipt['committed_revision'] == 232
             and receipt['previous_ledger_sha256'] == ORIGINAL_SHA
             and receipt['prior_machine_CAS_lease'] == 'NOT_IMPLEMENTED_NOT_CLAIMED', 'receipt_contract')
        epoch(receipt['claimed_at'])
        identity = dict(receipt)
        identity.pop('receipt_id')
        need(sha(canonical(identity)) == receipt['receipt_id'], 'receipt_identity_mismatch')
        need(value['revision'] >= receipt['committed_revision']
             and value.get('current_engineering_writer') == dict(WRITER, task_id=key,
                 claim_receipt_id=receipt['receipt_id'], claim_revision=232), 'writer_receipt_mismatch')
    return handoff['claims'].get(task)


def respond(command, raw=b'', state=STATE, custody=CUSTODY, owner_uid=0, now=None, fault=None):
    verb, task = parse_command(command)
    need(type(raw) is bytes and len(raw) <= MAX_STDIN, 'stdin_bound')
    req = request(raw) if verb == 'claim' else None
    if verb != 'claim':
        need(raw == b'', 'read_status_stdin_must_be_empty')
    directory = open_directory(state, owner_uid, private=True)
    lock = None
    try:
        lock = lock_state(directory, owner_uid)
        before = read_leaf(directory, LEDGER, MAX_LEDGER, owner_uid)
        value = decode(before)
        need(value.get('schema') == 'original_Mission_operating_ledger_v1'
             and type(value.get('revision')) is int and value['revision'] >= 231, 'ledger_contract')
        metadata = {'revision': value['revision'], 'sha256': sha(before), 'bytes': len(before)}
        event = {'operation': 'ledger-' + verb, 'task_id': task, 'ledger_sha256': sha(before)}
        if verb == 'read':
            return before, event
        found = receipt_for(value, task)
        if verb == 'status':
            pending = read_leaf(directory, PENDING, MAX_LEDGER, owner_uid, optional=True, allow_empty=True)
            result = {'state': 'COMMITTED' if found else 'NOT_COMMITTED', 'task_id': task,
                      'receipt': found, 'ledger': metadata,
                      'current_engineering_writer': value.get('current_engineering_writer'),
                      'pending_write_present': pending is not None}
            return canonical(result), event
        fingerprint = sha(canonical({'task_id': task, 'request': req}))
        if found is not None:
            need(found.get('request_sha256') == fingerprint, 'task_reused_with_different_request')
            result = {'state': 'COMMITTED', 'idempotent': True, 'receipt': found, 'ledger': metadata}
            return canonical(result), event
        need(value.get('current_engineering_writer') is None and value.get('engineering_handoff') is None,
             'engineering_already_claimed')
        need(value['revision'] == req['expected_revision'] and sha(before) == req['expected_sha256'],
             'ledger_preimage_mismatch')
        need(sha(before) == ORIGINAL_SHA and value['revision'] == 231,
             'initial_handoff_requires_exact_original_231')
        current_time = time.time() if now is None else now
        review = validate_preflight(directory, task, req, custody, owner_uid, current_time)
        record = {'schema': RECEIPT_SCHEMA, 'task_id': task, 'request_sha256': fingerprint,
                  'nonce': req['nonce'], 'preflight_sha256': req['preflight_sha256'],
                  'previous_revision': value['revision'], 'previous_ledger_sha256': sha(before),
                  'committed_revision': value['revision'] + 1, 'claimed_at': stamp(current_time),
                  'writer': dict(WRITER), 'prior_machine_CAS_lease': 'NOT_IMPLEMENTED_NOT_CLAIMED'}
        record['receipt_id'] = sha(canonical(record))
        after = copy.deepcopy(value)
        after['revision'] += 1
        after['updated_utc'] = stamp(current_time)
        after['engineering_handoff'] = {'schema': HANDOFF_SCHEMA, 'claims': {task: record}}
        after['current_engineering_writer'] = dict(WRITER, task_id=task,
            claim_receipt_id=record['receipt_id'], claim_revision=after['revision'])
        allowed = {'revision', 'updated_utc', 'engineering_handoff', 'current_engineering_writer'}
        need({k:v for k,v in value.items() if k not in allowed}
             == {k:v for k,v in after.items() if k not in allowed}, 'protected_fields_changed')
        output = canonical(after)
        need(0 < len(output) <= MAX_LEDGER, 'ledger_growth_bound')
        persist(directory, output, owner_uid, fault=fault)
        need(read_leaf(directory, LEDGER, MAX_LEDGER, owner_uid) == output, 'claim_readback_unknown_check_status')
        metadata = {'revision': after['revision'], 'sha256': sha(output), 'bytes': len(output)}
        event.update(committed=True, receipt_id=record['receipt_id'], ledger_sha256=sha(output))
        return canonical({'state': 'COMMITTED', 'idempotent': False, 'receipt': record, 'ledger': metadata}), event
    finally:
        if lock is not None:
            os.close(lock)
        os.close(directory)


def read_input(fd=0, seconds=INPUT_SECONDS):
    deadline = time.monotonic() + seconds
    output = bytearray()
    while True:
        remaining = deadline - time.monotonic()
        need(remaining > 0, 'stdin_deadline')
        ready, _, _ = select.select([fd], [], [], remaining)
        need(ready, 'stdin_deadline')
        block = os.read(fd, min(4096, MAX_STDIN + 1 - len(output)))
        if not block:
            return bytes(output)
        output.extend(block)
        need(len(output) <= MAX_STDIN, 'stdin_bound')


def write_output(raw, fd=1, seconds=INPUT_SECONDS):
    """A client that stops draining stdout/stderr cannot pin a root process."""
    deadline = time.monotonic() + seconds
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    position = 0
    try:
        while position < len(raw):
            remaining = deadline - time.monotonic()
            need(remaining > 0, 'output_deadline_check_status')
            _, ready, _ = select.select([], [fd], [], remaining)
            need(ready, 'output_deadline_check_status')
            try:
                count = os.write(fd, raw[position:position + 65536])
            except BlockingIOError:
                continue
            need(count > 0, 'output_short_write_check_status')
            position += count
    finally:
        fcntl.fcntl(fd, fcntl.F_SETFL, flags)


def audit(event, path=AUDIT, owner_uid=0):
    path = Path(path)
    directory = open_directory(path.parent, owner_uid, private=True)
    fd = None
    try:
        fd = os.open(path.name, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=directory)
        safe_stat(os.fstat(fd), owner_uid, private=True)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Denied('audit_busy')
        raw = canonical(event)
        need(os.fstat(fd).st_size + len(raw) <= MAX_AUDIT, 'audit_capacity')
        write_all(fd, raw)
        os.fsync(fd)
        os.fsync(directory)
    finally:
        if fd is not None:
            os.close(fd)
        os.close(directory)


def validate_installed_source():
    source = Path(__file__).absolute()
    for path in (source,) + tuple(source.parents):
        info = path.lstat()
        need(not stat.S_ISLNK(info.st_mode), 'installed_source_symlink')
        safe_stat(info, 0, directory=path != source)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    event = {'schema': 'qf.r51.main-cas-access.v1', 'at': stamp(time.time())}
    allowed = False
    try:
        need(os.geteuid() == 0, 'root_required')
        validate_installed_source()
        if argv == ['--restore-original-231']:
            need(os.environ.get('SUDO_USER') != 'qfmain', 'qfmain_cannot_restore')
            result = restore_original()
            audit(dict(event, operation='root-restore-original-231', status='COMPLETE'))
            write_output(canonical(result))
            return 0
        need(argv == ['--serve'] and os.environ.get('SUDO_USER') == 'qfmain', 'entrypoint_or_caller_denied')
        allowed = True
        command = os.environ.get('SSH_ORIGINAL_COMMAND', '')
        parse_command(command)
        raw = read_input()
        output, facts = respond(command, raw)
        audit(dict(event, status='COMPLETE', **facts))
        write_output(output)
        return 0
    except (Denied, OSError, ValueError, RecursionError):
        error = sys.exc_info()[1]
        reason = str(error) if isinstance(error, Denied) else 'local_io_failure_check_status'
        if allowed:
            try:
                audit(dict(event, status='DENIED_OR_UNKNOWN', reason=reason))
            except (Denied, OSError):
                pass
        try:
            write_output(canonical({'error': reason, 'claim_results_unknown_use_status_first': True}), fd=2)
        except (Denied, OSError):
            pass
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
