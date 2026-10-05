"""Fresh-process import/recovery qualification boundary; never a grant or runner.

HERMES_HOME is the native supported state root. No production config, dotenv,
credential or database is copied. The OS must independently retain its strict
filesystem and PrivateNetwork containment for onsite qualification.
"""
import hashlib
import errno
import io
import os
from pathlib import Path
import sys
import sqlite3
from contextvars import ContextVar

class BoundaryViolation(RuntimeError):
    pass

SYSTEM_PROBES = ('/proc/1/cgroup', '/proc/stat', '/proc/self/mountinfo')

class Boundary:
    def __init__(self, home, read_roots, *, virtual_missing_paths=()):
        self.home = Path(home).resolve()
        self.read_roots = tuple(Path(p).resolve() for p in read_roots) + (self.home,)
        self.denied = []
        self.denial_details = []
        self.diagnostics_truncated = False
        self.sqlite_paths = []
        self.probe_targets = {name: Path(name).resolve() for name in SYSTEM_PROBES}
        self.virtual_missing_paths = frozenset(virtual_missing_paths)
        self.non_denied_observations = []
        self.observation_details_truncated = False
        self._sqlite_scope = ContextVar('qualified_sqlite_connect', default=False)

    def record_denial(self, reason, *, audit_event=None, requested=None, resolved=None):
        self.denied.append(reason)
        if len(self.denial_details) >= 256:
            self.diagnostics_truncated = True
            return
        row = {'reason': reason, 'audit_event': audit_event, 'callers': self.callers()}
        # Only filesystem names, never audit arguments containing network bodies,
        # environment values, SQL statements or credential file contents.
        for key, value in (('requested_path', requested), ('resolved_path', resolved)):
            if value is not None:
                value = str(value) if isinstance(value, (int, Path)) else os.fsdecode(value)
                if len(value) > 4096:
                    self.diagnostics_truncated = True
                row[key] = value[:4096]
        if reason == 'relative_open_base_unobservable':
            row['base'] = 'UNKNOWN_AUDIT_OMITS_DIR_FD'
        self.denial_details.append(row)

    def reject(self, event, **details):
        self.record_denial(event, **details)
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

    @staticmethod
    def callers():
        # Code locations only: never locals, arguments, source lines or exception bodies.
        rows = []
        frame = sys._getframe(2)
        for _ in range(16):
            if frame is None:
                break
            rows.append({'file': frame.f_code.co_filename[:4096],
                         'function': frame.f_code.co_name[:256], 'line': frame.f_lineno})
            frame = frame.f_back
        return rows

    def observe(self, kind, requested, resolved=None):
        if len(self.non_denied_observations) >= 256:
            self.observation_details_truncated = True
            return
        row = {'kind': kind, 'audit_event': 'open', 'requested_path': os.fsdecode(requested),
               'callers': self.callers()}
        if resolved is not None:
            row['resolved_path'] = str(resolved)
        self.non_denied_observations.append(row)

    def absent_lookup(self, path, requested, kind):
        # lstat, not exists(): a dangling symlink or any inode must still fail.
        try:
            path.lstat()
        except FileNotFoundError:
            self.observe(kind, requested, path)
            # Do not resume native open after a check: this deterministic ENOENT
            # cannot race into reading a newly created credential/relative file.
            raise FileNotFoundError(errno.ENOENT, 'qualification absent lookup; no file opened', requested)
        self.reject('lookup_materialized_file_not_permitted', audit_event='open',
                    requested=requested, resolved=path)

    def audit(self, event, args):
        if event in ('socket.connect', 'socket.bind', 'socket.getaddrinfo',
                     'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.fork',
                     'os.exec', 'os.symlink', 'os.kill', 'os.killpg'):
            self.reject(event, audit_event=event)
        if event == 'open':
            mode, flags = args[1], args[2]
            writing = bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT |
                                    os.O_TRUNC | os.O_APPEND)) or (
                isinstance(mode, str) and any(x in mode for x in 'wax+'))
            # CPython's open audit event omits dir_fd. Relative paths therefore
            # have no observable base: do not assume cwd or trust an os.open wrapper.
            if not isinstance(args[0], int) and not Path(os.fsdecode(args[0])).is_absolute():
                requested = os.fsdecode(args[0])
                if not writing and requested in self.virtual_missing_paths:
                    self.absent_lookup(Path.cwd() / requested, requested, 'REGISTERED_VIRTUAL_FILE_LOOKUP_ABSENT')
                self.reject('relative_open_base_unobservable', audit_event=event, requested=args[0])
            path = self.path(args[0])
            # Check resolved AND lexical name: no credential symlink aliases.
            names = (path.name,) if isinstance(args[0], int) else (
                path.name, Path(os.fsdecode(args[0])).name)
            if any(n in ('.env', '.op.env', 'auth.json', 'credentials.json') for n in names):
                if (not writing and not isinstance(args[0], int) and
                        Path(os.fsdecode(args[0])) == self.home / '.env'):
                    self.absent_lookup(self.home / '.env', args[0], 'NEW_HOME_DOTENV_LOOKUP_ABSENT')
                self.reject('credential_file_access', audit_event=event, requested=args[0], resolved=path)
            if not writing:
                exact_probe = (os.fsdecode(args[0]) in self.probe_targets and
                               path == self.probe_targets[os.fsdecode(args[0])]) if not isinstance(args[0], int) else (
                                   path in self.probe_targets.values())
                if exact_probe:
                    self.observe('EXACT_SYSTEM_PROBE_READ', str(args[0]), path)
                    return  # Native readonly open and OS containment still apply.
            if not self.inside(path, (self.home,) if writing else self.read_roots):
                self.reject('file_write_outside_isolation' if writing else 'file_read_outside_bound_roots',
                            audit_event=event, requested=args[0], resolved=path)
        elif event == 'sqlite3.connect':
            if not self._sqlite_scope.get():
                self.reject('sqlite_connect_without_attach_policy', audit_event=event)
            database = os.fsdecode(args[0])
            if database == ':memory:':
                return
            if database.startswith('file:'):
                self.reject('sqlite_uri_not_bound', audit_event=event)
            path = self.path(database)
            if not self.inside(path, (self.home,)):
                self.reject('sqlite_outside_isolation', audit_event=event, resolved=path)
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
                self.reject('relative_dirfd_mutation_unbound', audit_event=event)
            for value in values:
                if not self.inside(self.path(value), (self.home,)):
                    self.reject('mutation_outside_isolation', audit_event=event, requested=value,
                                resolved=self.path(value))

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
                    self.record_denial('sqlite_attach_not_permitted', audit_event='sqlite_authorizer')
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
        self.raw = bytearray()
    def write(self, value):
        data = value.encode('utf-8')
        self.raw.extend(data[:max(0, self.limit - len(self.raw))])
        self.used += len(data)
        if self.exceeded or self.used > self.limit:
            self.exceeded = True
            raise BoundaryViolation('qualification_output_bound')
        return super().write(value)
    def identity(self):
        data = bytes(self.raw)
        return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                'attempted_bytes': self.used, 'limit_exceeded': self.exceeded}

def preserve_output(home, name, output):
    """Exclusive bounded raw artifact, only under this qualification's new home."""
    if name not in ('sdk-import.stdout', 'sdk-import.stderr', 'logging-warnings.log',
                    'python-warnings.log'):
        raise BoundaryViolation('qualification_artifact_name')
    path = Path(home).resolve(strict=True) / name
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        data = bytes(output.raw)
        offset = 0
        while offset < len(data):
            count = os.write(descriptor, data[offset:])
            if count <= 0:
                raise OSError('qualification_artifact_short_write')
            offset += count
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return dict(output.identity(), path=str(path), mode='0600', preserved=True,
                representation='exact UTF-8 byte prefix; may end inside a multibyte character')
