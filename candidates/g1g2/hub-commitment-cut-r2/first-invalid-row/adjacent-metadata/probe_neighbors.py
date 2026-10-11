"""Exact bad-line binding plus adjacent V8 metadata. No DB or payload export."""
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import sys
import time
import types

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
HELPER = HERE.parent / 'diagnose_canonical_json.py'
HELPER_SHA = '2f88761c492be1e9e5f416c0e8f014c29269b7667b06dc5037567d127dc71522'
REFERENCE = {'dev': 64771, 'ino': 658205, 'original_physical_line': 1266,
    'offset': 2522585, 'length': 1966,
    'sha256': 'aad54458896166278547b0a24ad6e6d73dcb6ba7cef39fe61626a47a20b9b389'}
SCHEMA = 'known_bad_json_adjacent_metadata_v1'


def load_helper():
    for path in [*reversed(HELPER.parents), HELPER]:
        if stat.S_ISLNK(path.lstat().st_mode):
            raise ValueError('HELPER_ALIAS')
    before = HELPER.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != 14922:
        raise ValueError('HELPER_IDENTITY')
    fd = os.open(HELPER, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NOATIME', 0))
    with os.fdopen(fd, 'rb') as stream:
        raw = stream.read(14923)
        after = os.fstat(stream.fileno())
    shape = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    if shape(before) != shape(after) or shape(after) != shape(HELPER.stat()) or hashlib.sha256(raw).hexdigest() != HELPER_SHA:
        raise ValueError('HELPER_CHANGED')
    module = types.ModuleType('fixed_json_diagnostic_helper')
    module.__file__ = str(HELPER)
    exec(compile(raw, str(HELPER), 'exec'), module.__dict__)
    return module


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def hex64(value):
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def metadata(raw, offset, helper):
    result = dict(offset=offset, bytes=len(raw), line_sha256=sha(raw),
                  hash_scope='COMPLETE_LF_LINE', binding_status='UNKNOWN', outbox_locator=None)
    if len(raw) > helper.MAX_LINE:
        result.update(binding_status='ADJACENT_LINE_BOUND', line_sha256=None, hash_scope='NOT_HASHED_INCOMPLETE')
        return result
    if not raw.endswith(b'\n'):
        result.update(binding_status='ADJACENT_PARTIAL', hash_scope='OBSERVED_PARTIAL_NOT_WHOLE_LINE')
        return result
    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('DUPLICATE_KEY')
            value[key] = item
        return value
    try:
        row = json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=unique_object)
    except (ValueError, RecursionError) as error:
        result['binding_status'] = 'ADJACENT_PARSE_UNPROVEN'
        result['exception'] = helper.exception_numbers(error)
        return result
    if type(row) is not dict:
        result['binding_status'] = 'ADJACENT_NOT_OBJECT'
        return result
    seq, ordinal = row.get('_v8_commit_seq'), row.get('_v8_projection_ordinal')
    commit, payload = row.get('_v8_commit_sha256'), row.get('_v8_payload_sha256')
    command, epoch = row.get('_v8_command_id'), row.get('_v8_writer_epoch')
    if not (type(seq) is int and 0 < seq < 2**63 and type(ordinal) is int and 0 <= ordinal < 2**31
            and hex64(commit) and hex64(payload) and type(command) is str and 0 < len(command) <= 4096
            and type(epoch) is str and 0 < len(epoch) <= 256):
        result['binding_status'] = 'NO_COMPLETE_TYPED_V8_BINDING'
        return result
    try:
        command_hash, epoch_hash = sha(command.encode('utf-8')), sha(epoch.encode('utf-8'))
    except UnicodeEncodeError:
        result['binding_status'] = 'NO_COMPLETE_TYPED_V8_BINDING'
        return result
    result.update(binding_status='V8_METADATA_PRESENT_NOT_AUTHENTICATED',
        outbox_locator={'commit_seq': seq, 'ordinal': ordinal},
        commit_sha256=commit, original_record_sha256=payload,
        command_id_sha256=command_hash, writer_epoch_sha256=epoch_hash)
    return result


def inspect(ledger_path, lock_path, source_path, helper, reference=REFERENCE, *, noatime=True):
    began = time.monotonic(); deadline = began + 2.0
    handles = []
    result = dict(schema=SCHEMA, status='HELD', predicate=None, bad_line_matched=False,
        previous=None, following=None, file_stable=None, source_stable=None,
        prefix_recounted=False, bad_record_outbox_binding='UNKNOWN',
        whole_ledger_qualified=False, raw_content_exported=False, DB_read=False,
        production_write=False, automatic_retry=False)
    try:
        source = helper.PinnedFile(source_path, noatime=noatime); handles.append(source)
        own = source.bytes(65536); result['source_sha256'] = sha(own)
        dependency = helper.PinnedFile(HELPER, noatime=noatime); handles.append(dependency)
        if sha(dependency.bytes(65536)) != HELPER_SHA:
            raise helper.Held('HELPER_CHANGED')
        lock = helper.PinnedFile(lock_path, noatime=noatime); handles.append(lock)
        helper.fcntl.flock(lock.fd, helper.fcntl.LOCK_SH | helper.fcntl.LOCK_NB)
        ledger = helper.PinnedFile(ledger_path, noatime=noatime); handles.append(ledger)
        result['file_stat_before'] = ledger.before
        if ledger.before['dev'] != reference['dev'] or ledger.before['ino'] != reference['ino']:
            raise helper.Held('ORIGINAL_FILE_OBJECT_CHANGED')
        if ledger.before['size'] > helper.MAX_BYTES:
            raise helper.Held('FILE_SIZE_BOUND')
        offset, length = reference['offset'], reference['length']
        raw = os.pread(ledger.fd, length, offset)
        if len(raw) != length or sha(raw) != reference['sha256'] or not raw.endswith(b'\n'):
            raise helper.Held('KNOWN_BAD_LINE_BINDING_CHANGED')
        result['bad_line_matched'] = True
        result['known_bad_reference'] = dict(reference)
        helper.check(deadline)
        # Two bounded windows, only one adjacent record parsed on each side.
        start = max(0, offset - helper.MAX_LINE - 1)
        previous = os.pread(ledger.fd, offset - start, start)
        if offset == 0:
            result['previous'] = {'binding_status': 'NO_PREVIOUS_LINE'}
        elif len(previous) != offset-start or not previous.endswith(b'\n'):
            raise helper.Held('PREVIOUS_BOUNDARY_UNPROVEN')
        else:
            last = previous[:-1].rfind(b'\n')
            if last < 0 and start:
                result['previous'] = {'binding_status': 'PREVIOUS_LINE_BOUND'}
            else:
                result['previous'] = metadata(previous[last+1:], start+last+1, helper)
        helper.check(deadline)
        following = os.pread(ledger.fd, helper.MAX_LINE + 1, offset + length)
        following_bytes_read = len(following)
        end = following.find(b'\n')
        if end >= 0:
            following = following[:end+1]
        result['following'] = metadata(following, offset+length, helper) if following else {
            'binding_status': 'NO_FOLLOWING_AT_OBSERVED_EOF'}
        result['window_bytes_read'] = len(previous) + length + following_bytes_read
        result['file_stat_after'] = ledger.current()
        result['file_stable'] = result['file_stat_after'] == ledger.before
        result['source_stable'] = source.bytes(65536) == own and sha(dependency.bytes(65536)) == HELPER_SHA
        if not result['file_stable'] or not result['source_stable'] or lock.current() != lock.before:
            raise helper.Held('SOURCE_LEDGER_OR_LOCK_CHANGED')
        helper.check(deadline)
        result['status'] = 'BOUNDED_NEIGHBOR_METADATA_ONLY'
    except helper.Deadline:
        result['predicate'] = 'COMPLETION_TIME_BOUND'
    except (helper.Held, OSError) as error:
        result['predicate'] = error.args[0] if isinstance(error, helper.Held) else (
            'LOCK_BUSY' if isinstance(error, BlockingIOError) else 'FILE_OR_PERMISSION_UNPROVEN')
    finally:
        for handle in reversed(handles): handle.close()
    result['elapsed_seconds'] = time.monotonic()-began
    if result['elapsed_seconds'] >= 2:
        result.update(status='HELD', predicate='COMPLETION_TIME_BOUND')
    return result


def main():
    result = {'schema': SCHEMA, 'status': 'HELD', 'predicate': 'ENTRY_UNPROVEN', 'raw_content_exported': False}
    if sys.argv[1:] or sys.platform != 'linux' or not hasattr(os, 'O_NOATIME'):
        print(json.dumps(result, sort_keys=True)); return 2
    helper = load_helper()
    sys.addaudithook(helper.audit)
    def expired(*args): raise helper.Deadline()
    prior = signal.signal(signal.SIGALRM, expired)
    began = time.monotonic(); signal.setitimer(signal.ITIMER_REAL, 2.0)
    try:
        result = inspect(helper.LEDGER, helper.LOCK, Path(__file__).absolute(), helper)
    except helper.Deadline:
        result['predicate'] = 'COMPLETION_TIME_BOUND'
    except Exception:
        result['predicate'] = 'DIAGNOSTIC_UNPROVEN'
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prior)
    raw = helper.encoded(result)
    if time.monotonic()-began >= 2:
        result.update(status='HELD', predicate='COMPLETION_TIME_BOUND'); raw = helper.encoded(result)
    if len(raw) > 16384:
        result = dict(schema=SCHEMA, status='HELD', predicate='OUTPUT_BOUND', raw_content_exported=False)
        raw = helper.encoded(result)
    sys.stdout.buffer.write(raw)
    return 0 if result['status'] == 'BOUNDED_NEIGHBOR_METADATA_ONLY' else 2


if __name__ == '__main__':
    try: raise SystemExit(main())
    except Exception:
        print(json.dumps({'schema': SCHEMA, 'status': 'HELD', 'predicate': 'ENTRY_UNPROVEN', 'raw_content_exported': False}))
        raise SystemExit(2)
