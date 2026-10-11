"""Exact shell target and descriptor-anchored CAS under the original report lock."""
import hashlib
import os
from pathlib import Path
import stat
import sys
import uuid

HERE = Path(__file__).resolve().parent
BASE = HERE.parent/'closure-candidate-r2'
ORIGINAL_PINS = {
    'closure_upgrade.py': '42b748af1fcfee1b7cf2b4b88db533ad78197dfa9089e776f475e8a3d96ed5fe',
    'closure_publish.py': 'd4b07a028d50e1e273668c94f3f0d88b58b834c4f9686673bef62e4a642bfb32',
    'bridge_template.py': '2869a8597350a6b980890bc56c8b53690f9adff8254909a9dee1012c19ad4a0f',
}
for name, expected in ORIGINAL_PINS.items():
    path = BASE/'upgrade'/name
    if path.resolve(strict=True) != path or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('ORIGINAL_PUBLISHER_PIN_OR_ALIAS')
sys.path.insert(0, str(BASE/'upgrade'))
import closure_upgrade as upgrade

TARGETS = {
    'production_root': '/opt/quant-fabric',
    'report_directory_relative': '10_scripts',
    'report_entry_relative': '10_scripts/operating_report.py',
    'report_lock_relative': '10_scripts/.qf-report-closure/entry.lock',
    'shell_relative': '09_configs/hermes/scripts/daily_report_deliver_existing.sh',
}


def shell_path(live, definition):
    live = upgrade.p.root_path(live)
    if definition.get('targets') != TARGETS or live.name != '10_scripts':
        raise ValueError('EXACT_TARGET_DEFINITION_REQUIRED')
    # The CLI fixes live to production_root/report_directory_relative. Tests use
    # an explicitly supplied fixture root with the identical two-parent layout.
    return live.parent/TARGETS['shell_relative']


def identity(info):
    return {'device': info.st_dev, 'inode': info.st_ino, 'uid': info.st_uid,
            'gid': info.st_gid, 'mode': stat.S_IMODE(info.st_mode)}


class ShellTarget:
    def __init__(self, path):
        self.path = path
        self.fd, self.ancestors = self.open_parent(path)
        self.parent = identity(os.fstat(self.fd))

    @staticmethod
    def open_parent(path):
        if not path.is_absolute() or '..' in path.parts:
            raise ValueError('SHELL_TARGET_PATH')
        fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        ancestors = {'/': identity(os.fstat(fd))}
        current = Path('/')
        try:
            for part in path.parent.parts[1:]:
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = nxt
                current /= part
                ancestors[str(current)] = identity(os.fstat(fd))
            return fd, ancestors
        except BaseException:
            os.close(fd)
            raise

    def close(self):
        os.close(self.fd)

    def check(self, binding=None):
        fd, ancestors = self.open_parent(self.path)
        try:
            if ancestors != self.ancestors or identity(os.fstat(fd)) != self.parent:
                raise ValueError('SHELL_PARENT_CHANGED')
            if binding is not None and (binding['target'] != str(self.path)
                    or binding['ancestors'] != ancestors or binding['parent'] != self.parent):
                raise ValueError('SHELL_PREPARED_PARENT_CHANGED')
        finally:
            os.close(fd)

    def read(self):
        self.check()
        fd = os.open(self.path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 1048576:
                raise ValueError('SHELL_SINGLE_REGULAR_BOUND')
            with os.fdopen(fd, 'rb', closefd=False) as stream:
                raw = stream.read(1048577)
            after = os.fstat(fd)
            if len(raw) != before.st_size or (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError('SHELL_READ_CHANGED')
            named = os.stat(self.path.name, dir_fd=self.fd, follow_symlinks=False)
            if identity(named) != identity(before) or not stat.S_ISREG(named.st_mode) or named.st_nlink != 1:
                raise ValueError('SHELL_NAMED_OBJECT_CHANGED')
            self.check()
            return raw, identity(before)
        finally:
            os.close(fd)

    def capture(self, pin):
        # Keep original canonical-path/pin checks; the FD read additionally
        # binds the foreign parent rather than relaxing original read_pin.
        raw = upgrade.p.read_pin(self.path, pin)
        held, leaf = self.read()
        if raw != held:
            raise ValueError('SHELL_CAPTURE_CHANGED')
        return {'target': str(self.path), 'ancestors': self.ancestors, 'parent': self.parent,
                'preimage_file': leaf, 'preimage_pin': upgrade.pin(raw)}

    def replace(self, raw, expected, binding, guard):
        p = upgrade.p
        self.check(binding)
        p.assert_target_lock(guard)
        before, leaf = self.read()
        if before != expected:
            raise ValueError('SHELL_CAS_CONFLICT')
        original = binding['preimage_file']
        if (leaf['uid'], leaf['gid'], leaf['mode']) != (original['uid'], original['gid'], original['mode']):
            raise ValueError('SHELL_OWNER_GROUP_MODE_CHANGED')
        if leaf['uid'] != os.geteuid() or leaf['gid'] != os.getegid():
            raise ValueError('SHELL_OWNER_GROUP')
        temporary = '.' + self.path.name + '.' + uuid.uuid4().hex
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=self.fd)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fchmod(stream.fileno(), original['mode'])
                os.fsync(stream.fileno())
            p.assert_target_lock(guard)
            self.check(binding)
            current, current_leaf = self.read()
            if current != expected or current_leaf != leaf:
                raise ValueError('SHELL_CAS_CHANGED_BEFORE_RENAME')
            # p.atomic's guard only binds 10_scripts; keep that lock, but use
            # held foreign-directory FDs for this one shell's replace/fsync.
            os.replace(temporary, self.path.name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
            os.fsync(self.fd)
            p.assert_target_lock(guard)
            self.check(binding)
            if self.read()[0] != raw:
                raise ValueError('SHELL_POST_REPLACE_CHANGED')
        finally:
            try:
                os.unlink(temporary, dir_fd=self.fd)
            except FileNotFoundError:
                pass
