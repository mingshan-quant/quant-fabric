"""Fresh-process import/recovery qualification boundary; never a grant or runner.

HERMES_HOME is the native supported state root. No production config, dotenv,
credential or database is copied. The OS must independently retain its strict
filesystem and PrivateNetwork containment for onsite qualification.
"""
import hashlib
import io
import os
from pathlib import Path
import sys

class BoundaryViolation(RuntimeError):
    pass

class Boundary:
    def __init__(self, home, read_roots):
        self.home = Path(home).resolve()
        self.read_roots = tuple(Path(p).resolve() for p in read_roots) + (self.home,)
        self.denied = []
        self.sqlite_paths = []

    def reject(self, event):
        self.denied.append(event)
        raise BoundaryViolation('qualification_boundary:' + event)

    def path(self, value):
        if isinstance(value, int):
            target = os.readlink('/proc/self/fd/' + str(value))
            if not target.startswith('/'):
                self.reject('file_descriptor_path_unbound')
            return Path(target).resolve()
        return Path(os.fsdecode(value)).resolve()

    def inside(self, path, roots):
        return any(path.is_relative_to(root) for root in roots)

    def audit(self, event, args):
        if event in ('socket.connect', 'socket.bind', 'socket.getaddrinfo',
                     'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.fork',
                     'os.exec', 'os.symlink', 'os.kill', 'os.killpg'):
            self.reject(event)
        if event == 'open':
            path = self.path(args[0])
            # Check resolved AND lexical name: no credential symlink aliases.
            names = (path.name,) if isinstance(args[0], int) else (
                path.name, Path(os.fsdecode(args[0])).name)
            if any(n in ('.env', '.op.env', 'auth.json', 'credentials.json') for n in names):
                self.reject('credential_file_access')
            mode, flags = args[1], args[2]
            writing = bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT |
                                    os.O_TRUNC | os.O_APPEND)) or (
                isinstance(mode, str) and any(x in mode for x in 'wax+'))
            if not self.inside(path, (self.home,) if writing else self.read_roots):
                self.reject('file_write_outside_isolation' if writing else 'file_read_outside_bound_roots')
        elif event == 'sqlite3.connect':
            database = os.fsdecode(args[0])
            if database == ':memory:':
                return
            if database.startswith('file:'):
                self.reject('sqlite_uri_not_bound')
            path = self.path(database)
            if not self.inside(path, (self.home,)):
                self.reject('sqlite_outside_isolation')
            self.sqlite_paths.append(str(path))
        elif event in ('os.remove', 'os.rmdir', 'os.mkdir', 'os.chmod', 'os.chown',
                       'os.truncate', 'os.utime', 'os.rename', 'os.link'):
            values = args[:2] if event in ('os.rename', 'os.link') else args[:1]
            # Relative dir_fd mutations cannot be resolved against cwd safely.
            if event in ('os.rename', 'os.link'):
                dirfds = args[2:4]
            elif event in ('os.mkdir', 'os.chmod', 'os.chown', 'os.utime'):
                dirfds = args[-1:] if len(args) > 1 else ()
            elif event == 'os.truncate':
                dirfds = ()
            else:
                dirfds = args[1:2]
            if any(isinstance(fd, int) and fd != -1 for fd in dirfds):
                self.reject('relative_dirfd_mutation_unbound')
            for value in values:
                if not self.inside(self.path(value), (self.home,)):
                    self.reject('mutation_outside_isolation')

    def install(self):
        sys.addaudithook(self.audit)  # Irreversible: this process must terminate.

class BoundedOutput(io.StringIO):
    def __init__(self, limit=262144):
        super().__init__()
        self.limit = limit
        self.used = 0
    def write(self, value):
        self.used += len(value.encode('utf-8'))
        if self.used > self.limit:
            raise BoundaryViolation('qualification_output_bound')
        return super().write(value)
    def identity(self):
        data = self.getvalue().encode('utf-8')
        return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
