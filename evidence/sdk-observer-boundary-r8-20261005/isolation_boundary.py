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
import sqlite3
from contextvars import ContextVar

class BoundaryViolation(RuntimeError):
    pass

class Boundary:
    def __init__(self, home, read_roots):
        self.home = Path(home).resolve()
        self.read_roots = tuple(Path(p).resolve() for p in read_roots) + (self.home,)
        self.denied = []
        self.sqlite_paths = []
        self._sqlite_scope = ContextVar('qualified_sqlite_connect', default=False)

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
            # CPython's open audit event omits dir_fd. Relative paths therefore
            # have no observable base: do not assume cwd or trust an os.open wrapper.
            if not isinstance(args[0], int) and not Path(os.fsdecode(args[0])).is_absolute():
                self.reject('relative_open_base_unobservable')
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
            if not self._sqlite_scope.get():
                self.reject('sqlite_connect_without_attach_policy')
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
        original_connect = sqlite3.connect
        def connect(*args, **kwargs):
            # A handle audit fires before native Connection.__init__ completes,
            # so install the authorizer after a controlled native connect returns.
            factory = args[5] if len(args) > 5 else kwargs.get('factory', sqlite3.Connection)
            if factory is not sqlite3.Connection:
                self.reject('sqlite_connection_factory_unobservable')
            token = self._sqlite_scope.set(True)
            try:
                connection = original_connect(*args, **kwargs)
            finally:
                self._sqlite_scope.reset(token)
            def authorize(action, first, second, database, origin):
                if action == sqlite3.SQLITE_ATTACH:
                    self.denied.append('sqlite_attach_not_permitted')
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            try:
                connection.set_authorizer(authorize)
            except Exception:
                connection.close()
                self.reject('sqlite_authorizer_install_failed')
            return connection
        sqlite3.connect = connect

class BoundedOutput(io.StringIO):
    def __init__(self, limit=262144):
        super().__init__()
        self.limit = limit
        self.used = 0
        self.exceeded = False
    def write(self, value):
        self.used += len(value.encode('utf-8'))
        if self.exceeded or self.used > self.limit:
            self.exceeded = True
            raise BoundaryViolation('qualification_output_bound')
        return super().write(value)
    def identity(self):
        data = self.getvalue().encode('utf-8')
        return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                'attempted_bytes': self.used, 'limit_exceeded': self.exceeded}
