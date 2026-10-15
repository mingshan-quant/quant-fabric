# Embedded by generate_release.py; no runtime sidecar or target override.
_REPORT_PM_STATE_LINK_BINDING = None


def _report_pm_state_scope(dependency_state):
    """One measured state alias; reconstruct generation from fixed facts bytes."""
    import stat
    binding = _REPORT_PM_STATE_LINK_BINDING
    _native_need(type(binding) is dict and binding.get('schema') == 'report216_state_link_binding_v1',
                 'DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    logical, physical = Path(binding['logical_state']), Path(binding['physical_state'])
    _native_need(Path(dependency_state) == logical and os.name == 'posix',
                 'DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    owner = binding['owner_uid']
    pins = binding['identities']
    def need(ok):
        _native_need(ok, 'DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    def ident(st):
        return {k: getattr(st, 'st_' + k) for k in ('dev', 'ino', 'mode', 'uid', 'gid')}
    def reparse(st):
        return bool(getattr(st, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 1024))
    def protected(path, directory=None):
        need(path.is_absolute() and path.resolve(strict=True) == path)
        for p in (path, *path.parents):
            st = p.lstat()
            need(not stat.S_ISLNK(st.st_mode) and not reparse(st) and
                 st.st_uid in (0, owner) and not st.st_mode & 0o022)
        st = path.lstat()
        if directory is True:need(stat.S_ISDIR(st.st_mode))
        if directory is False:need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
        return st
    def stable_read(path, maximum):
        before = protected(path, False)
        need(0 <= before.st_size <= maximum)
        shape = lambda s: (*ident(s).values(), s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            need(shape(os.fstat(stream.fileno())) == shape(before))
            raw = stream.read(maximum + 1)
            need(len(raw) == before.st_size and shape(os.fstat(stream.fileno())) == shape(before))
        need(shape(path.lstat()) == shape(before))
        return raw
    def no_pending():
        _native_need(not os.path.lexists(physical / 'publication.json'),
                     'DEPENDENCY_ENVIRONMENT', 'PM_PUBLICATION_PENDING')
    ancestors = {str(p): ident(protected(p, True))
                 for p in {*logical.parents, *physical.parents}}
    def measured():
        protected(logical.parent, True)
        for name, pin in ancestors.items():need(ident(protected(Path(name), True)) == pin)
        for name, pin in pins.items():
            path = Path(name)
            st = path.lstat()
            need(ident(st) == {k: pin[k] for k in ('dev', 'ino', 'mode', 'uid', 'gid')})
            if path == logical:
                need(stat.S_ISLNK(st.st_mode) and not reparse(st) and
                     st.st_size == pin['size'] and os.readlink(path) == str(physical) == pin['symlink'])
            else:
                protected(path, directory=path not in (physical / 'facts.json', physical / '.install.lock'))
                if stat.S_ISREG(st.st_mode):need(st.st_size == pin['size'])
        need(logical.resolve(strict=True) == physical)
        no_pending()
        raw = stable_read(physical / 'facts.json', 16384)
        need(len(raw) == pins[str(physical / 'facts.json')]['size'] and
             hashlib.sha256(raw).hexdigest() == binding['facts_sha256'])
        return raw
    def pairs(rows):
        result = {}
        for key, value in rows:
            need(key not in result)
            result[key] = value
        return result
    raw = measured()
    facts = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs,
                       parse_constant=lambda _: need(False))
    value = facts['packages']['venv']['environment']
    need(type(value) is str)
    environment = Path(value)
    need(environment.is_absolute() and '..' not in environment.parts)
    if environment.is_relative_to(logical):
        environment = physical / environment.relative_to(logical)
    parts = environment.relative_to(physical / 'environments').parts
    need(len(parts) == 2 and parts[1] == 'venv' and parts[0] not in ('', '.', '..'))
    generation = environment.parent
    directories = (physical / 'environments', generation, environment)
    captured = {str(p): ident(protected(p, True)) for p in directories}
    config = environment / 'pyvenv.cfg'
    config_raw = stable_read(config, 16384)
    config_identity = ident(config.lstat())
    marker = generation / '.lease-managed'
    managed = os.path.lexists(marker)
    marker_identity = ident(protected(marker, False)) if managed else None
    marker_raw = stable_read(marker, 16384) if managed else None
    leases = generation / '.leases'
    lease_identity = ident(protected(leases, True)) if os.path.lexists(leases) else None
    def recheck():
        need(measured() == raw)
        for name, pin in captured.items():need(ident(protected(Path(name), True)) == pin)
        need(ident(protected(config, False)) == config_identity and stable_read(config, 16384) == config_raw)
        need(os.path.lexists(marker) == managed)
        if managed:
            need(ident(protected(marker, False)) == marker_identity and stable_read(marker, 16384) == marker_raw)
        nonlocal lease_identity
        if os.path.lexists(leases):
            actual = ident(protected(leases, True))
            if lease_identity is None:lease_identity = actual
            need(actual == lease_identity)
        else:need(lease_identity is None)
    def lexical(value):
        if not isinstance(value, (str, bytes, os.PathLike)):return None
        path = Path(os.fsdecode(value))
        if not path.is_absolute() or '..' in path.parts:return None
        if path.is_relative_to(logical):path = physical / path.relative_to(logical)
        return path
    def allowed(value, operation, args):
        recheck()
        path = lexical(value)
        if path is None:return False
        if operation == 'mkdir':
            if len(args) > 2 and args[2] not in (None, -1):return False
        if operation == 'remove':
            if len(args) > 1 and args[1] not in (None, -1):return False
        if path == physical:return operation == 'mkdir'
        if path == physical / '.install.lock':
            if operation != 'open':return False
            protected(path, False)
        elif path == leases:
            if not managed or operation != 'mkdir':return False
            if os.path.lexists(path):protected(path, True)
            else:protected(path.parent, True)
            return True
        elif path.parent == leases and len(path.name) == 32 and all(c in '0123456789abcdef' for c in path.name):
            if not managed or operation not in ('open', 'remove'):return False
            protected(leases, True)
            if os.path.lexists(path):protected(path, False)
            elif operation == 'remove':return False
        else:return False
        if operation == 'remove':return True
        if operation != 'open':return False
        flags = args[2] if len(args) > 2 else None
        if type(flags) is not int:return False
        extra = os.O_CLOEXEC | os.O_NOFOLLOW
        base = flags & ~extra
        if path == physical / '.install.lock':return base == os.O_CREAT | os.O_RDWR
        return base in (os.O_RDWR, os.O_CREAT | os.O_EXCL | os.O_RDWR)
    return {'logical': logical, 'physical': physical, 'allowed': allowed, 'recheck': recheck}


@contextlib.contextmanager
def _report_pm_no_bootstrap(stage='DEPENDENCY_ACTIVATION', dependency_state=None):
    """Only one pinned state alias; original install lock and selected leases."""
    state = {'active': True, 'denied': False, 'first_failure': None}
    scope = None
    def deny(failure_stage, predicate):
        state['denied'] = True
        if state['first_failure'] is None:
            state['first_failure'] = ReportNativeFailure(failure_stage, predicate)
        raise state['first_failure']
    def recheck():
        try:
            if scope is not None:scope['recheck']()
        except ReportNativeFailure as exc:
            deny(exc.stage, exc.predicate)
        except Exception:
            deny('DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    def audit(event, args):
        if not state['active']:return
        if event == 'open' and scope is not None and args and isinstance(args[0], (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(args[0])).absolute()
            journal = scope['physical'] / 'publication.json'
            if os.path.lexists(journal) and (p == scope['logical'] / 'publication.json' or
                    p == journal or p.resolve(strict=False) == journal):
                deny('DEPENDENCY_ENVIRONMENT', 'PM_PUBLICATION_PENDING')
        operation = None
        if event == 'open':
            mode = args[1] if len(args) > 1 else None
            flags = args[2] if len(args) > 2 else 0
            if (isinstance(mode, str) and any(x in mode for x in 'wax+')) or (
                    isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                operation = 'open'
        elif event in {'os.mkdir', 'os.remove'}:operation = event.split('.')[1]
        elif event in {'os.rename', 'os.rmdir', 'os.link', 'os.symlink', 'os.chmod', 'os.chown',
                       'os.truncate', 'os.utime', 'shutil.rmtree', 'os.fchmod', 'os.fchown'}:
            operation = 'forbidden'
        if operation:
            recheck()
            try:permitted = scope is not None and args and scope['allowed'](args[0], operation, args)
            except ReportNativeFailure as exc:deny(exc.stage, exc.predicate)
            except Exception:deny('DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
            if not permitted:deny('DEPENDENCY_ACTIVATION', 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn',
                'os.posix_spawnp', 'os.fork', 'os.forkpty', 'os.exec', 'pty.spawn'}:
            deny(stage, 'REPORT_DEPENDENCY_BOOTSTRAP_FORBIDDEN' if stage == 'DEPENDENCY_ACTIVATION'
                 else 'REPORT_SDK_PREFLIGHT_EFFECT_FORBIDDEN')
    if dependency_state is not None:
        try:scope = _report_pm_state_scope(dependency_state)
        except ReportNativeFailure:raise
        except Exception:
            raise ReportNativeFailure('DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE') from None
    sys.addaudithook(audit)
    try:
        yield state
        recheck()
        if state['denied']:raise state['first_failure']
    except BaseException:
        if state['denied']:raise state['first_failure'] from None
        raise
    finally:
        state['active'] = False
