"""R51 restricted custody reader candidate; not an installer or Main claim tool.

After independent review, an administrator may install a fixed hash as a
root-owned, non-writable file and expose only --serve through an SSH forced
command and exact sudoers command. SSH account/key provisioning is separate.
No deployment, ledger writes, service restart, producer access, or shell exec.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

CUSTODY = Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY')
INDEX_SHA256 = '89cf26412cfdf51c70a612d1acc8964846a962856afce54ee6e54985b2811534'
OBJECTS = {
    'index': 'A0_20261028T121104Z/INDEX.json',
    'ledger229': 'OPERATING_LEDGER.json',
    'checkpoint229': 'CHECKPOINT229_DELTA.json',
    'ledger230': 'final-checkpoint230/OPERATING_LEDGER.json',
    'checkpoint230': 'final-checkpoint230/CHECKPOINT230_DELTA.json',
    'ledger231': 'A0_20261028T121104Z/post-seal/closeout-231/OPERATING_LEDGER.json',
    'checkpoint231': 'A0_20261028T121104Z/post-seal/closeout-231/A0_CHECKPOINT231_DELTA.json',
}
MAX_BYTES = 2_000_000
AUDIT_PATH = Path('/var/log/quant-fabric-r51/custody-access.jsonl')
MAX_AUDIT_BYTES = 4_000_000


class Denied(ValueError):
    pass


def need(condition, code):
    if not condition:
        raise Denied(code)


def parse_request(command):
    need(type(command) is str and len(command) <= 128, 'request_bound')
    need(re.fullmatch(r'[a-z0-9 ]+', command) is not None, 'request_alphabet')
    fields = command.split(' ')
    need(len(fields) == 2 and fields[0] in ('read', 'stat') and fields[1] in OBJECTS,
         'request_not_allowed')
    return fields[0], fields[1]


def _safe_stat(info, owner_uid, directory=False):
    need(info.st_uid == owner_uid, 'unexpected_owner')
    need(not info.st_mode & 0o022, 'writable_by_others')
    need(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
         'unexpected_file_type')


def read_object(root, object_id, *, owner_uid=0):
    """Open every ancestor with O_NOFOLLOW; callers cannot supply a pathname."""
    need(object_id in OBJECTS, 'unknown_object')
    root = Path(root)
    need(root.is_absolute() and '..' not in root.parts, 'root_shape')
    nofollow = getattr(os, 'O_NOFOLLOW', 0)
    directory = getattr(os, 'O_DIRECTORY', 0)
    need(nofollow and directory, 'required_open_flags_missing')
    fds = []
    try:
        current = os.open('/', os.O_RDONLY | directory | nofollow)
        fds.append(current)
        # All runtime ancestors are root-controlled. Tests may pass their own
        # uid only for the fixture subtree; the CLI never exposes that option.
        for component in root.parts[1:]:
            current = os.open(component, os.O_RDONLY | directory | nofollow, dir_fd=current)
            fds.append(current)
            info = os.fstat(current)
            trusted_sticky_directory = bool(info.st_uid == 0 and info.st_mode & stat.S_ISVTX)
            need(stat.S_ISDIR(info.st_mode) and info.st_uid in (0, owner_uid)
                 and (not info.st_mode & 0o022 or trusted_sticky_directory),
                 'unsafe_root_ancestor')
        _safe_stat(os.fstat(current), owner_uid, directory=True)
        parts = OBJECTS[object_id].split('/')
        for component in parts[:-1]:
            current = os.open(component, os.O_RDONLY | directory | nofollow, dir_fd=current)
            fds.append(current)
            _safe_stat(os.fstat(current), owner_uid, directory=True)
        # A FIFO must reach the file-type check instead of blocking in open().
        leaf = os.open(parts[-1], os.O_RDONLY | nofollow | os.O_NONBLOCK, dir_fd=current)
        fds.append(leaf)
        before = os.fstat(leaf)
        _safe_stat(before, owner_uid)
        need(0 < before.st_size <= MAX_BYTES, 'object_size')
        blocks = []
        remaining = MAX_BYTES + 1
        while remaining:
            block = os.read(leaf, min(65536, remaining))
            if not block:
                break
            blocks.append(block)
            remaining -= len(block)
        raw = b''.join(blocks)
        after = os.fstat(leaf)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        need(identity(before) == identity(after) and len(raw) == before.st_size,
             'object_changed_during_read')
        need(len(raw) <= MAX_BYTES, 'object_size')
        return raw, {'object_id': object_id, 'bytes': len(raw),
                     'sha256': hashlib.sha256(raw).hexdigest(),
                     'source_mtime_ns': before.st_mtime_ns}
    except OSError as error:
        # Never reflect an attacker-supplied path, file contents or raw OS error.
        raise Denied('object_open_failed') from error
    finally:
        for fd in reversed(fds):
            os.close(fd)


def respond(command, root=CUSTODY, *, index_sha256=INDEX_SHA256, owner_uid=0):
    verb, object_id = parse_request(command)
    index, index_meta = read_object(root, 'index', owner_uid=owner_uid)
    need(index_meta['sha256'] == index_sha256, 'custody_index_mismatch')
    raw, metadata = ((index, index_meta) if object_id == 'index'
                     else read_object(root, object_id, owner_uid=owner_uid))
    output = raw if verb == 'read' else (json.dumps(metadata, sort_keys=True) + '\n').encode()
    return output, {'operation': verb, **metadata}


def audit(event, *, owner_uid=0):
    import fcntl
    path = Path(AUDIT_PATH)
    need(path.is_absolute() and '..' not in path.parts, 'audit_path_shape')
    fds = []
    try:
        current = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fds.append(current)
        for component in path.parts[1:-1]:
            current = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                              dir_fd=current)
            fds.append(current)
            info = os.fstat(current)
            # Runtime defaults to root; owner_uid is a fixture-only keyword.
            need(stat.S_ISDIR(info.st_mode) and info.st_uid in (0, owner_uid)
                 and not info.st_mode & 0o022, 'unsafe_audit_parent')
        _safe_stat(os.fstat(current), owner_uid, directory=True)
        fd = os.open(path.name, os.O_WRONLY | os.O_APPEND | os.O_CREAT |
                     os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=current)
        fds.append(fd)
        info = os.fstat(fd)
        _safe_stat(info, owner_uid)
        need(not info.st_mode & 0o077, 'audit_permissions')
        need(info.st_nlink == 1, 'audit_hardlink')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Denied('audit_busy')
        # Refresh the size only after owning the lock; another completed append
        # may have occurred between validation and this non-blocking claim.
        info = os.fstat(fd)
        raw = (json.dumps(event, sort_keys=True) + '\n').encode()
        need(info.st_size + len(raw) <= MAX_AUDIT_BYTES, 'audit_capacity')
        written = os.write(fd, raw)
        need(written == len(raw), 'audit_short_write')
        os.fsync(fd)
    finally:
        for fd in reversed(fds):
            os.close(fd)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    event = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'schema': 'qf.r51.custody-read.v1'}
    allowed_caller = False
    try:
        need(argv == ['--serve'], 'entrypoint_not_allowed')
        need(os.geteuid() == 0 and os.environ.get('SUDO_USER') == 'qfmain', 'caller_not_qfmain')
        allowed_caller = True
        # The fixed installed file and every ancestor must be root-controlled.
        script = Path(__file__).absolute()
        for path in (script, *script.parents):
            info = path.lstat()
            need(not stat.S_ISLNK(info.st_mode), 'installed_source_symlink')
            _safe_stat(info, 0, directory=path != script)
        output, facts = respond(os.environ.get('SSH_ORIGINAL_COMMAND', ''))
        event.update(facts, status='READ_COMPLETE')
        audit(event)  # Refuse an unlogged successful read; never rotate/delete here.
        sys.stdout.buffer.write(output)
        return 0
    except (Denied, OSError) as error:
        code = str(error) if isinstance(error, Denied) else 'local_io_failure'
        if allowed_caller:
            try:
                audit({**event, 'status': 'DENIED', 'reason': code})
            except (Denied, OSError):
                pass  # Audit failure still refuses all original bytes.
        sys.stderr.write(json.dumps({'error': code}) + '\n')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
