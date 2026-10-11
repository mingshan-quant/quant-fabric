"""Fixed-path, no-content canonical JSONL diagnostic. Main executes, not imports apps."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import sys
import time
import unicodedata

ROOT = Path('/opt/quant-fabric')
LEDGER = ROOT / '14_ledgers/tasks.jsonl'
LOCK = ROOT / '14_ledgers/v8_canonical_core.project.lock'
MAX_BYTES = 134217728
MAX_LINES = 65536
MAX_LINE = 262144
MAX_SECONDS = 2.0
MAX_OUTPUT = 16384
SCHEMA = 'canonical_json_first_failure_no_content_v1'


class Held(Exception):
    pass


class Deadline(Exception):
    pass


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'),
                       ensure_ascii=True, allow_nan=False) + '\n').encode('ascii')


def check(deadline):
    if time.monotonic() >= deadline:
        raise Deadline()


def identity(st):
    return {key: getattr(st, 'st_' + key) for key in
            ('dev', 'ino', 'mode', 'nlink', 'uid', 'gid', 'size', 'mtime_ns', 'ctime_ns')}


class PinnedFile:
    """Hold every directory edge; no links, creates, fallback or atime writes."""
    def __init__(self, path, *, noatime=True):
        self.fds = []
        self.edges = []
        self.fd = None
        try:
            path = Path(path)
            if not path.is_absolute() or '..' in path.parts:
                raise Held('NONPHYSICAL_PATH')
            parent = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self.fds.append(parent)
            for part in path.parts[1:-1]:
                before = os.stat(part, dir_fd=parent, follow_symlinks=False)
                if not stat.S_ISDIR(before.st_mode):
                    raise Held('ANCESTOR_NOT_DIRECTORY')
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                now = os.fstat(fd)
                if (before.st_dev, before.st_ino) != (now.st_dev, now.st_ino):
                    os.close(fd)
                    raise Held('ANCESTOR_CHANGED')
                self.edges.append((parent, part, fd))
                self.fds.append(fd)
                parent = fd
            name = path.name
            before = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise Held('LEAF_NOT_SINGLE_REGULAR_FILE')
            if noatime and not hasattr(os, 'O_NOATIME'):
                raise Held('NOATIME_UNAVAILABLE')
            flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_NOATIME if noatime else 0)
            self.fd = os.open(name, flags, dir_fd=parent)
            self.fds.append(self.fd)
            self.parent, self.name = parent, name
            self.before = identity(before)
            if identity(os.fstat(self.fd)) != self.before:
                raise Held('OPEN_IDENTITY_CHANGED')
        except BaseException:
            self.close()
            raise

    def current(self):
        for parent, name, fd in self.edges:
            a = os.stat(name, dir_fd=parent, follow_symlinks=False)
            b = os.fstat(fd)
            if not stat.S_ISDIR(a.st_mode) or (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
                raise Held('ANCESTOR_CHANGED')
        after = identity(os.fstat(self.fd))
        if identity(os.stat(self.name, dir_fd=self.parent, follow_symlinks=False)) != after:
            raise Held('LEAF_REPLACED')
        return after

    def bytes(self, maximum):
        if self.before['size'] > maximum:
            raise Held('SOURCE_SIZE_BOUND')
        os.lseek(self.fd, 0, os.SEEK_SET)
        parts, count = [], 0
        while True:
            raw = os.read(self.fd, min(16384, maximum + 1 - count))
            if not raw:
                break
            parts.append(raw)
            count += len(raw)
            if count > maximum:
                raise Held('SOURCE_SIZE_BOUND')
        if count != self.before['size'] or self.current() != self.before:
            raise Held('SOURCE_CHANGED')
        return b''.join(parts)

    def close(self):
        for fd in reversed(self.fds):
            os.close(fd)
        self.fds = []


def exception_numbers(error):
    if isinstance(error, json.JSONDecodeError):
        return dict(kind='JSONDecodeError', pos=error.pos, lineno=error.lineno,
                    colno=error.colno, start=None, end=None)
    if isinstance(error, UnicodeDecodeError):
        return dict(kind='UnicodeDecodeError', pos=None, lineno=None,
                    colno=None, start=error.start, end=error.end)
    return dict(kind='RecursionError' if isinstance(error, RecursionError) else 'ValueError',
                pos=None, lineno=None, colno=None, start=None, end=None)


def line_features(raw, number, offset, *, complete, error=None):
    bom = 'NONE'
    for marker, name in ((b'\xff\xfe\x00\x00', 'UTF32_LE'), (b'\x00\x00\xfe\xff', 'UTF32_BE'),
                         (b'\xef\xbb\xbf', 'UTF8'), (b'\xff\xfe', 'UTF16_LE'), (b'\xfe\xff', 'UTF16_BE')):
        if raw.startswith(marker):
            bom = name
            break
    categories = {name: 0 for name in ('Cc', 'Cf', 'Cs', 'Co', 'Cn', 'Zl', 'Zp', 'Zs')}
    utf8_error = None
    try:
        text = raw.decode('utf-8', errors='strict')
        utf8_valid = True
        for char in text:
            if not char.isprintable():
                category = unicodedata.category(char)
                if category in categories:
                    categories[category] += 1
    except UnicodeDecodeError as failure:
        utf8_valid = False
        utf8_error = {'start': failure.start, 'end': failure.end}
        categories = None
    return dict(physical_line_1based=number, byte_offset_0based=offset,
        captured_bytes=len(raw), length_bytes=len(raw) if complete else None,
        length_lower_bound_bytes=len(raw),
        line_sha256=hashlib.sha256(raw).hexdigest() if complete else None,
        captured_bytes_sha256=hashlib.sha256(raw).hexdigest(),
        hash_scope='COMPLETE_LINE' if complete else 'BOUNDED_PREFIX_NOT_WHOLE_LINE',
        newline=('CRLF' if raw.endswith(b'\r\n') else 'LF' if raw.endswith(b'\n') else 'NONE') if complete else 'UNPROVEN',
        bom_prefix=bom, nul_byte_count=raw.count(b'\0'),
        raw_C0_non_JSON_whitespace_count=sum(raw.count(bytes([i])) for i in range(32) if i not in (9, 10, 13, 32)),
        raw_DEL_count=raw.count(b'\x7f'), utf8_valid=utf8_valid, utf8_error=utf8_error,
        nonprintable_unicode_categories=categories,
        exception=exception_numbers(error) if error is not None else None,
        raw_content_exported=False)


def scan(stream, size, deadline, *, max_bytes=MAX_BYTES, max_lines=MAX_LINES, max_line=MAX_LINE):
    result = dict(status='UNPROVEN', rows_examined=0, valid_json_rows=0,
                  blank_rows=0, bytes_examined=0, complete_eof=False, first_issue=None)
    digest = hashlib.sha256()
    if size > max_bytes:
        result['status'] = 'FILE_SIZE_BOUND'
        return result
    while True:
        check(deadline)
        offset = result['bytes_examined']
        if result['rows_examined'] >= max_lines:
            if offset < size:
                result['status'] = 'LINE_COUNT_BOUND'
            elif stream.read(1):
                result['status'] = 'READ_SIZE_CHANGED'
            else:
                result['complete_eof'] = offset == size
                result['status'] = 'COMPLETE_JSON_SYNTAX_EOF' if offset == size else 'READ_SIZE_CHANGED'
            break
        raw = stream.readline(min(max_line + 1, max_bytes - offset + 1))
        check(deadline)
        if not raw:
            result['complete_eof'] = offset == size
            result['status'] = 'COMPLETE_JSON_SYNTAX_EOF' if offset == size else 'READ_SIZE_CHANGED'
            break
        digest.update(raw)
        result['bytes_examined'] += len(raw)
        result['rows_examined'] += 1
        number = result['rows_examined']
        if result['bytes_examined'] > max_bytes:
            result['status'] = 'BYTE_COUNT_BOUND'
            break
        if len(raw) > max_line:
            result['status'] = 'LINE_SIZE_BOUND'
            result['first_issue'] = line_features(raw, number, offset, complete=False)
            break
        if not raw.endswith(b'\n'):
            result['status'] = 'PARTIAL_LINE_NO_FINAL_LF'
            result['first_issue'] = line_features(raw, number, offset, complete=True)
            break
        if not raw.strip():
            result['blank_rows'] += 1
            continue
        try:
            # Match the actual reader's json.loads(bytes), including encoding
            # autodetection and default constants. No keys/values are inspected.
            value = json.loads(raw)
            del value
        except (ValueError, RecursionError) as error:
            result['status'] = ('INVALID_JSON' if isinstance(error, json.JSONDecodeError) else
                                'INVALID_ENCODING' if isinstance(error, UnicodeDecodeError) else
                                'PARSER_BOUND_OR_UNSUPPORTED')
            result['first_issue'] = line_features(raw, number, offset, complete=True, error=error)
            break
        result['valid_json_rows'] += 1
    check(deadline)
    result['examined_prefix_sha256'] = digest.hexdigest()
    result['whole_file_sha256'] = digest.hexdigest() if result['complete_eof'] else None
    return result


def inspect_paths(ledger_path, lock_path, source_path, *, noatime=True, seconds=MAX_SECONDS):
    started = time.monotonic()
    deadline = started + seconds
    result = dict(schema=SCHEMA, status='HELD', phase='SOURCE', predicate=None,
        file_stat_before=None, file_stat_after=None, file_stable=None,
        source_sha256=None, source_stable=None, projection_lock_held=False,
        scan=None, completion_bound_seconds=seconds, complete_stable_history=False,
        qualification='JSON_SYNTAX_DIAGNOSTIC_ONLY_NOT_CANONICAL_CUSTODY_OR_RESOURCE_PASS',
        parser='stdlib_json_loads_bytes_default', raw_content_exported=False,
        admission_issued=False, production_write=False, automatic_retry=False)
    handles = []
    try:
        source = PinnedFile(source_path, noatime=noatime); handles.append(source)
        source_raw = source.bytes(65536)
        result['source_sha256'] = hashlib.sha256(source_raw).hexdigest()
        check(deadline)
        result['phase'] = 'PROJECTION_LOCK'
        lock = PinnedFile(lock_path, noatime=noatime); handles.append(lock)
        fcntl.flock(lock.fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        result['projection_lock_held'] = True
        result['phase'] = 'CANONICAL_LEDGER'
        ledger = PinnedFile(ledger_path, noatime=noatime); handles.append(ledger)
        result['file_stat_before'] = ledger.before
        with os.fdopen(os.dup(ledger.fd), 'rb') as stream:
            result['scan'] = scan(stream, ledger.before['size'], deadline)
        result['phase'] = 'TERMINAL_STABILITY'
        result['file_stat_after'] = ledger.current()
        result['file_stable'] = ledger.before == result['file_stat_after']
        result['source_stable'] = source.bytes(65536) == source_raw
        lock_stable = lock.current() == lock.before
        check(deadline)
        if not result['file_stable'] or not result['source_stable'] or not lock_stable:
            raise Held('SOURCE_LEDGER_OR_LOCK_CHANGED')
        result['status'] = result['scan']['status']
        result['complete_stable_history'] = result['scan']['complete_eof']
        result['phase'] = 'COMPLETE'
    except Deadline:
        result['status'], result['predicate'] = 'TIME_BOUND_HELD', 'COMPLETION_TIME_BOUND'
        result['complete_stable_history'] = False
    except (Held, OSError) as error:
        if isinstance(error, Held):
            code = error.args[0]
        else:
            code = ('LOCK_BUSY' if isinstance(error, BlockingIOError) else
                    'FILE_ABSENT' if isinstance(error, FileNotFoundError) else
                    'ACCESS_DENIED' if isinstance(error, PermissionError) else 'OS_UNPROVEN')
        result['status'], result['predicate'] = 'HELD', code
        result['complete_stable_history'] = False
    finally:
        for handle in reversed(handles):
            handle.close()
    result['elapsed_seconds'] = time.monotonic() - started
    if result['elapsed_seconds'] >= seconds:
        result['status'], result['predicate'] = 'TIME_BOUND_HELD', 'COMPLETION_TIME_BOUND'
        result['complete_stable_history'] = False
    return result


def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec',
            'os.posix_spawn', 'os.fork', 'sqlite3.connect', 'ctypes.dlopen', 'os.remove',
            'os.rename', 'os.mkdir', 'os.rmdir', 'os.truncate', 'os.chmod', 'os.utime'):
        raise Held('SIDE_EFFECT_DENIED')
    if event == 'open':
        _, mode, flags = args
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            raise Held('WRITE_DENIED')


def main():
    if sys.argv[1:]:
        print(encoded({'schema': SCHEMA, 'status': 'HELD', 'predicate': 'NO_ARGUMENTS_ALLOWED'}).decode(), end='')
        return 2
    if sys.platform != 'linux' or not hasattr(os, 'O_NOATIME'):
        print(encoded({'schema': SCHEMA, 'status': 'HELD', 'predicate': 'LINUX_NOATIME_REQUIRED'}).decode(), end='')
        return 2
    sys.addaudithook(audit)
    def expired(*args):
        raise Deadline()
    prior = signal.signal(signal.SIGALRM, expired)
    started = time.monotonic()
    signal.setitimer(signal.ITIMER_REAL, MAX_SECONDS)
    try:
        result = inspect_paths(LEDGER, LOCK, Path(__file__).absolute())
    except Deadline:
        result = dict(schema=SCHEMA, status='TIME_BOUND_HELD', predicate='COMPLETION_TIME_BOUND',
                      complete_stable_history=False, raw_content_exported=False)
    except Exception:
        result = dict(schema=SCHEMA, status='HELD', predicate='DIAGNOSTIC_UNPROVEN',
                      complete_stable_history=False, raw_content_exported=False)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prior)
    raw = encoded(result)
    if time.monotonic() - started >= MAX_SECONDS:
        result.update(status='TIME_BOUND_HELD', predicate='COMPLETION_TIME_BOUND', complete_stable_history=False)
        raw = encoded(result)
    if len(raw) > MAX_OUTPUT:
        result = dict(schema=SCHEMA, status='HELD', predicate='OUTPUT_BOUND',
                      complete_stable_history=False, raw_content_exported=False)
        raw = encoded(result)
    sys.stdout.buffer.write(raw)
    return 0 if result.get('status') == 'COMPLETE_JSON_SYNTAX_EOF' and result.get('complete_stable_history') else 2


if __name__ == '__main__':
    raise SystemExit(main())
