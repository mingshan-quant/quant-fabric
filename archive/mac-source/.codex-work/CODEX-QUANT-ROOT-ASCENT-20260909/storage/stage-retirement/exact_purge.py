"""One-shot manifest-only unlink, never a recursive discovery/deletion engine."""
import hashlib
import os
from pathlib import Path
import stat

DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def identity_matches(actual, expected):
    return all(getattr(actual, 'st_'+key) == expected[key]
               for key in ('dev', 'ino', 'mode', 'size', 'mtime_ns'))


def parent_fd(root_fd, relative):
    parts = Path(relative).parts
    if not parts or Path(relative).is_absolute() or any(p in ('.', '..') for p in parts):
        raise ValueError('unsafe_relative_path')
    current = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            child = os.open(part, DIRECTORY_FLAGS, dir_fd=current)
            os.close(current)
            current = child
        return current, parts[-1]
    except BaseException:
        os.close(current)
        raise


def purge_exact(base, rows, progress):
    """Pinned dirfds prevent symlink traversal; unknown/new entries are never removed."""
    base = Path(base)
    expected = {row['relative']:row for row in rows}
    if len(expected) != len(rows) or '.' not in expected:
        raise ValueError('manifest_shape')
    if not base.exists() and not base.is_symlink():
        return {'status':'ALREADY_ABSENT', 'removed_files':0, 'removed_directories':0}
    root_fd = os.open(base, DIRECTORY_FLAGS)
    try:
        if not identity_matches(os.fstat(root_fd), expected['.']['stage']):
            raise ValueError('root_identity_changed')
        for relative, row in sorted(expected.items()):
            before = row['stage']
            if stat.S_ISDIR(before['mode']):
                continue
            fd, name = parent_fd(root_fd, relative)
            try:
                actual = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not identity_matches(actual, before):
                    raise ValueError('file_identity_changed:'+relative)
                if stat.S_ISREG(actual.st_mode):
                    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
                    try:
                        if not identity_matches(os.fstat(handle), before):
                            raise ValueError('opened_file_identity_changed:'+relative)
                        digest = hashlib.sha256()
                        with os.fdopen(os.dup(handle), 'rb') as stream:
                            for block in iter(lambda:stream.read(1024**2), b''):
                                digest.update(block)
                        if digest.hexdigest() != row['stage_sha256'] or not identity_matches(os.fstat(handle), before):
                            raise ValueError('preunlink_hash_changed:'+relative)
                    finally:
                        os.close(handle)
                elif stat.S_ISLNK(actual.st_mode):
                    if os.readlink(name, dir_fd=fd) != before['link']:
                        raise ValueError('link_changed:'+relative)
                else:
                    raise ValueError('special_file_refused')
                if not identity_matches(os.stat(name, dir_fd=fd, follow_symlinks=False), before):
                    raise ValueError('preunlink_identity_changed:'+relative)
                os.unlink(name, dir_fd=fd)
                progress['removed_files'] += 1
            finally:
                os.close(fd)
        directories = [r for r in expected if r != '.' and stat.S_ISDIR(expected[r]['stage']['mode'])]
        for relative in sorted(directories, key=lambda r:len(Path(r).parts), reverse=True):
            fd, name = parent_fd(root_fd, relative)
            try:
                actual = os.stat(name, dir_fd=fd, follow_symlinks=False)
                before = expected[relative]['stage']
                if not stat.S_ISDIR(actual.st_mode) or (actual.st_dev, actual.st_ino) != (before['dev'], before['ino']):
                    raise ValueError('directory_identity_changed:'+relative)
                os.rmdir(name, dir_fd=fd)
                progress['removed_directories'] += 1
            finally:
                os.close(fd)
        with_parent = os.open(base.parent, DIRECTORY_FLAGS)
        try:
            actual = os.stat(base.name, dir_fd=with_parent, follow_symlinks=False)
            pinned = os.fstat(root_fd)
            if (actual.st_dev, actual.st_ino) != (pinned.st_dev, pinned.st_ino):
                raise ValueError('root_replaced_before_rmdir')
            os.rmdir(base.name, dir_fd=with_parent)
            progress['removed_directories'] += 1
        finally:
            os.close(with_parent)
    finally:
        os.close(root_fd)
    return dict(status='PURGED_EXACT_MANIFEST', **progress)
