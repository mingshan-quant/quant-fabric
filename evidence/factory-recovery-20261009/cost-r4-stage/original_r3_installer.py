"""Create-only Linux custody transaction for the isolated new namespace.

No pointer update, acceptance, Root change, overwrite, dispatch or recursive delete.
Caller must protect the parent against noncooperating writers and run no consumers
during retirement. Advisory locks and hash checks alone do not provide that OS fence.
All errors preserve original stage/target/journal; post-publish uncertainty is UNKNOWN.
"""
from contextlib import contextmanager
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile

PARENT = '04_reports/freqtrade-upgrade-capacity-20261007'
TARGET = 'cost-source-namespace-r3'
MAX_FILES, MAX_BYTES, MAX_FILE = 64, 8 * 1024**2, 524288
TOP_FILES = {'readonly_entry.py', 'readonly_binding.json', 'namespace_installer.py', 'lock-contract.json'}


def require(ok, reason):
    if not ok:
        raise ValueError('namespace_install:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, indent=2) + '\n').encode()


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    def fail(_):
        raise ValueError('namespace_install:nonfinite_json')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=fail)


def relative(name):
    require(type(name) is str and '\\' not in name, 'relative_name')
    p = PurePosixPath(name)
    require(p.parts and not p.is_absolute() and str(p) == name
            and all(x not in {'.', '..'} for x in p.parts), 'relative_name')
    require(name in TOP_FILES or p.parts[0] in {'source', 'source-control'} and len(p.parts) > 1,
            'member_scope')
    return p


def plain(path, limit=MAX_FILE):
    path = Path(path)
    require(path.resolve(strict=True) == path, 'physical_path')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit, 'plain_file')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        after = os.fstat(fd)
        require(len(raw) <= limit and file_state(before) == file_state(after) == file_state(path.stat()), 'read_drift')
        return raw, file_state(before)
    finally:
        os.close(fd)


def file_state(s):
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode, s.st_uid, s.st_gid]


def parent_identity(path):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, 'parent_physical')
    s = path.stat()
    require(stat.S_ISDIR(s.st_mode) and not s.st_mode & 0o022, 'protected_parent_permissions')
    return [s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid]


def parent_for(root):
    root = Path(root)
    require(root.is_absolute() and root.resolve(strict=True) == root, 'root_physical')
    return root / PARENT


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb', closefd=False) as out:
            out.write(raw); out.flush(); os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def no_replace(source, target):
    # No fallback to rename/replace: even an existing empty directory must survive.
    libc = ctypes.CDLL(None, use_errno=True)
    fn = getattr(libc, 'renameat2', None)
    require(fn is not None, 'linux_atomic_noreplace_unavailable')
    fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    fn.restype = ctypes.c_int
    if fn(-100, os.fsencode(source), -100, os.fsencode(target), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


@contextmanager
def locked(parent, expected_parent):
    require(parent_identity(parent) == expected_parent, 'parent_cas')
    fd = os.open(parent / '.cost-source-namespace-r3.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == os.geteuid()
                and not s.st_mode & 0o077, 'lock_identity')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(parent_identity(parent) == expected_parent, 'parent_cas')
        yield
    finally:
        os.close(fd)


def inventory(tree, pins):
    require(tree.resolve(strict=True) == tree and tree.is_dir(), 'tree_physical')
    found, dirs = {}, []
    for current, subdirs, files in os.walk(tree, followlinks=False):
        here = Path(current)
        for name in subdirs:
            p = here / name
            require(not p.is_symlink() and p.resolve(strict=True) == p, 'tree_symlink')
            dirs.append(p)
        for name in files:
            p = here / name
            rel = p.relative_to(tree).as_posix()
            require(rel in pins and len(found) < MAX_FILES, 'tree_inventory')
            raw, observed = plain(p)
            require(sha(raw) == pins[rel], 'tree_pin:' + rel)
            found[rel] = {'size_bytes': len(raw), 'sha256': sha(raw), 'state': observed}
    require(set(found) == set(pins) and sum(v['size_bytes'] for v in found.values()) <= MAX_BYTES, 'tree_inventory')
    expected_dirs = {str(PurePosixPath(p)) for name in pins for p in PurePosixPath(name).parents if str(p) != '.'}
    require({p.relative_to(tree).as_posix() for p in dirs} == expected_dirs, 'tree_extra_directory')
    # Close all earlier reads: a final member read cannot silently change the first.
    for rel, before in found.items():
        raw, observed = plain(tree / rel)
        require(before == {'size_bytes': len(raw), 'sha256': sha(raw), 'state': observed}, 'tree_closed_drift')
    return found


def stage(root, members, pins, expected_parent):
    """Bounded pinned package bytes -> ABSENT target, STAGED_NOT_ACCEPTED.

    This is custody materialization only. Main qualifies the explicit package
    graph/Root, real signatures and actual protected entry independently.
    """
    require(type(members) is dict and type(pins) is dict and 0 < len(members) <= MAX_FILES
            and set(members) == set(pins), 'members')
    for name, raw in members.items():
        relative(name)
        require(type(raw) is bytes and len(raw) <= MAX_FILE and sha(raw) == pins[name], 'member_pin')
    require(sum(map(len, members.values())) <= MAX_BYTES, 'total_bytes')
    parent = parent_for(root)
    with locked(parent, expected_parent):
        target = parent / TARGET
        require(not os.path.lexists(target), 'target_not_absent')
        journal = Path(tempfile.mkdtemp(prefix='.cost-ns-journal-', dir=parent))
        durable(journal / 'INTENT.json', encoded({'schema': 'qf_namespace_stage_intent_v1',
                'root': str(root), 'target': TARGET, 'parent_identity': expected_parent,
                'pins': pins, 'before': 'ABSENT', 'activation': False}))
        body = journal / 'body'
        publication_attempted = False
        try:
            body.mkdir(mode=0o700)
            for rel, raw in sorted(members.items()):
                path = body / rel; path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                durable(path, raw)
            observed = inventory(body, pins)
            for current, _, _ in os.walk(body, topdown=False):
                fsync_dir(Path(current))
            durable(journal / 'PREPARED.json', encoded({'inventory': observed}))
            require(parent_identity(parent) == expected_parent, 'parent_cas')
            require(inventory(body, pins) == observed, 'before_publish_drift')
            # An asynchronous exception can arrive after native rename succeeds
            # but before Python observes its return. Mark the boundary BEFORE
            # the call; no return flag can safely establish nonpublication.
            publication_attempted = True
            no_replace(body, target)
            fsync_dir(parent); fsync_dir(journal)
            require(inventory(target, pins) == observed, 'after_publish_drift')
            receipt = {'schema': 'qf_namespace_stage_receipt_v1', 'state': 'STAGED_NOT_ACCEPTED',
                       'journal': journal.name, 'target': TARGET, 'pins': pins, 'inventory': observed,
                       'activation': False, 'automatic_retry': False}
            durable(journal / 'COMMITTED.json', encoded(receipt))
            return receipt
        except BaseException as error:
            try:
                durable(journal / 'HELD.json', encoded({'state': 'UNKNOWN' if publication_attempted else 'HELD',
                        'error_type': type(error).__name__, 'publication_attempted': publication_attempted,
                        'automatic_retry': False}))
            except BaseException:
                pass  # Original journal/body/target remain even when a second write fails.
            raise


def journal_at(parent, name):
    require(type(name) is str and name.startswith('.cost-ns-journal-') and Path(name).name == name, 'journal_name')
    journal = parent / name
    require(journal.resolve(strict=True) == journal and journal.is_dir(), 'journal_physical')
    return journal


def inspect(root, journal_name):
    """Never resume a write from UNKNOWN or silently promote an unconfirmed commit."""
    parent = parent_for(root); journal = journal_at(parent, journal_name)
    intent = decode(plain(journal / 'INTENT.json')[0])
    require(intent['root'] == str(root) and intent['target'] == TARGET and intent['activation'] is False, 'intent_scope')
    with locked(parent, intent['parent_identity']):
        # A failed final retirement write/return may leave both records. The
        # uncertainty terminal outranks RETIRED, and even a broken/link record
        # must fail closed rather than disappear behind an exists() check.
        if os.path.lexists(journal / 'RETIRE_UNKNOWN.json'):
            terminal = decode(plain(journal / 'RETIRE_UNKNOWN.json')[0])
            require(type(terminal) is dict and terminal.get('state') == 'UNKNOWN',
                    'retirement_unknown_terminal')
            return {'state': 'UNKNOWN', 'journal': journal_name,
                    'automatic_retry': False, 'activation': False}
        if (journal / 'HELD.json').exists():
            terminal = decode(plain(journal / 'HELD.json')[0])
            require(terminal.get('state') in {'HELD', 'UNKNOWN'}, 'terminal_state')
            # UNKNOWN cannot become HELD just because the target is currently
            # absent, or success because a COMMITTED record also exists.
            if (terminal['state'] == 'UNKNOWN' or (journal / 'COMMITTED.json').exists()
                    or os.path.lexists(parent / TARGET)):
                return {'state': 'UNKNOWN', 'journal': journal_name,
                        'automatic_retry': False, 'activation': False}
            return {'state': 'HELD', 'journal': journal_name,
                    'automatic_retry': False, 'activation': False}
        if (journal / 'RETIRED.json').exists():
            receipt = decode(plain(journal / 'RETIRED.json')[0])
            inventory(journal / 'retired', intent['pins'])
            return receipt
        if (journal / 'RETIRE_INTENT.json').exists():
            return {'state': 'UNKNOWN', 'journal': journal_name,
                    'automatic_retry': False, 'activation': False}
        if (journal / 'COMMITTED.json').exists():
            receipt = decode(plain(journal / 'COMMITTED.json')[0])
            require(inventory(parent / TARGET, intent['pins']) == receipt['inventory'], 'committed_drift')
            return receipt
        return {'state': 'UNKNOWN' if os.path.lexists(parent / TARGET) else 'HELD',
                'journal': journal_name, 'automatic_retry': False, 'activation': False}


def retire(root, journal_name):
    """CAS retirement of unchanged unactivated custody tree; move, never delete.

    No rollback of live pointers/Root/v4. Failed post-retirement verification
    preserves quarantine and UNKNOWN, and never restores over changed bytes.
    """
    parent = parent_for(root); journal = journal_at(parent, journal_name)
    intent = decode(plain(journal / 'INTENT.json')[0])
    require(intent['root'] == str(root) and intent['target'] == TARGET and intent['activation'] is False, 'intent_scope')
    with locked(parent, intent['parent_identity']):
        require(not (journal / 'HELD.json').exists(), 'terminal_uncertainty_no_retirement')
        pointer = decode(plain(Path(root) / '09_configs/research_programs_v1.json')[0])
        require('consumer_source_namespace' not in (pointer.get('development_supply') or {}), 'active_namespace_no_retirement')
        receipt = decode(plain(journal / 'COMMITTED.json')[0])
        require(receipt['state'] == 'STAGED_NOT_ACCEPTED' and receipt['activation'] is False
                and receipt['pins'] == intent['pins'], 'retirement_receipt')
        require(inventory(parent / TARGET, intent['pins']) == receipt['inventory'], 'retirement_cas')
        durable(journal / 'RETIRE_INTENT.json', encoded({'before': receipt['inventory'], 'activation': False}))
        try:
            no_replace(parent / TARGET, journal / 'retired')
            fsync_dir(parent); fsync_dir(journal)
            require(inventory(journal / 'retired', intent['pins']) == receipt['inventory'], 'retired_drift')
            result = {'state': 'RETIRED_CUSTODY_ONLY', 'journal': journal_name, 'activation': False}
            durable(journal / 'RETIRED.json', encoded(result))
            return result
        except BaseException as error:
            try:
                durable(journal / 'RETIRE_UNKNOWN.json', encoded({'state': 'UNKNOWN', 'error_type': type(error).__name__, 'automatic_retry': False}))
            except BaseException:
                pass
            raise
