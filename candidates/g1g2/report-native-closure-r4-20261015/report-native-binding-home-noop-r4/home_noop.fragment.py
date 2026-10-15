_REPORT_HOME_NOOP_BINDING = None


def _report_home_noop_scope():
    """Capture current protected HOME; historical config hashes are not authority."""
    import ast
    import stat
    binding = _REPORT_HOME_NOOP_BINDING
    home = Path(binding['home'])
    sdk = Path(_REPORT_NATIVE_BINDING['sdk_root'])
    owner = binding['owner_uid']
    observation = {'existing_mkdir': 0, 'same_mode_chmod': 0, 'ctime_changed_roles': [],
                   'native_nonlegacy_SOUL_checked': False, 'content_permissions_preserved': False}
    def need(ok, predicate='HOME_NOOP_IDENTITY_DRIFT'):
        _native_need(ok, 'DEPENDENCY_ENVIRONMENT', predicate)
    def ident(st):
        return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid)
    def shape(st):
        return (*ident(st), st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    def protected(path, directory):
        need(os.path.lexists(path))
        need(path.is_absolute() and path.resolve(strict=True) == path)
        for parent in (path, *path.parents):
            st = parent.lstat()
            need(not stat.S_ISLNK(st.st_mode) and not getattr(st, 'st_file_attributes', 0) & 1024 and
                 st.st_uid in (0, owner) and not st.st_mode & 0o022)
        st = path.lstat()
        need(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
        need(st.st_uid == owner)
        return st
    def read(path, maximum):
        before = protected(path, False)
        need(0 <= before.st_size <= maximum)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            need(shape(os.fstat(stream.fileno())) == shape(before))
            raw = stream.read(maximum + 1)
            need(len(raw) == before.st_size and shape(os.fstat(stream.fileno())) == shape(before))
        need(shape(path.lstat()) == shape(before))
        return raw, shape(before)
    def environment():
        need(os.environ.get('HERMES_HOME') == str(home), 'HOME_NOOP_REPAIR_REQUIRED')
        need(all(os.environ.get(k) is None for k in binding['unset_environment']), 'HOME_NOOP_REPAIR_REQUIRED')
        need(not os.path.lexists(home / '.managed'), 'HOME_NOOP_REPAIR_REQUIRED')
    environment()
    skeleton = ('', *binding['subdirectories'])
    roles = (*skeleton, 'backups', 'backups/config')
    directories = {role: protected(home / role, True) for role in roles}
    need(all(stat.S_IMODE(directories[r].st_mode) == 0o700 for r in skeleton), 'HOME_NOOP_REPAIR_REQUIRED')
    ancestors = {p: ident(protected(p, True)) for p in home.parents if p.stat().st_uid == owner}
    files = {role: read(home / role, 1048576) for role in ('config.yaml', 'SOUL.md')}
    need(files['config.yaml'][0] and files['SOUL.md'][0], 'HOME_NOOP_REPAIR_REQUIRED')
    soul = files['SOUL.md'][0].decode('utf-8-sig')
    legacy_patterns = ('config.yaml.bak.[0-9]*', 'config.yaml.corrupt.*.bak', 'config.yaml.bak-pre-migrate-*')
    def no_legacy():
        need(not any(any(home.glob(p)) for p in legacy_patterns), 'HOME_NOOP_REPAIR_REQUIRED')
    def newest():
        names = []
        for p in (home / 'backups/config').iterdir():
            if p.name.startswith('config.yaml.good.'):
                protected(p, False); names.append(p.name)
        need(bool(names), 'HOME_NOOP_REPAIR_REQUIRED')
        return max(names)
    no_legacy()
    good = newest()
    files['backups/config/' + good] = read(home / 'backups/config' / good, 1048576)
    need(files['config.yaml'][0] == files['backups/config/' + good][0], 'HOME_NOOP_REPAIR_REQUIRED')
    sources = {}
    for relative, pin in binding['init_sources'].items():
        raw, st = read(sdk / relative, 524288)
        need(len(raw) == pin['bytes'] and hashlib.sha256(raw).hexdigest() == pin['sha256'], 'HOME_NOOP_SOURCE_DRIFT')
        sources[relative] = (raw, st)
    history = globals().setdefault('_REPORT_HOME_NOOP_OBSERVATIONS', [])
    need(type(history) is list, 'HOME_NOOP_SOURCE_DRIFT')
    history.append(observation)
    del history[:-8]
    config_raw = sources['hermes_cli/config.py'][0]
    checking_native = False
    captured_predicate = None
    def native_soul(required):
        nonlocal checking_native, captured_predicate
        config = sys.modules.get('hermes_cli.config')
        if config is None:
            need(not required, 'HOME_NOOP_SOURCE_DRIFT'); return
        need(not checking_native, 'HOME_NOOP_SOURCE_DRIFT')
        checking_native = True
        try:
            # No SDK replacement: compare actual loaded code with protected source.
            ensure = _native_symbol(config, '_ensure_default_soul_md', config_raw, sdk / 'hermes_cli/config.py')
            predicate = ensure.__globals__['is_legacy_template_soul']
            imports = [n for n in ast.parse(config_raw).body if isinstance(n, ast.ImportFrom)
                       and any((a.asname or a.name) == 'is_legacy_template_soul' for a in n.names)]
            own = any(isinstance(n, ast.FunctionDef) and n.name == 'is_legacy_template_soul'
                      for n in ast.parse(config_raw).body)
            if own:
                module_name, symbol = 'hermes_cli.config', 'is_legacy_template_soul'
            else:
                need(len(imports) == 1, 'HOME_NOOP_SOURCE_DRIFT')
                imp = imports[0]
                prefix = ['hermes_cli'][:2 - imp.level] if imp.level else []
                module_name = '.'.join([*prefix, imp.module] if imp.module else prefix)
                symbol = next(a.name for a in imp.names if (a.asname or a.name) == 'is_legacy_template_soul')
            origin = sys.modules.get(module_name)
            need(origin is not None, 'HOME_NOOP_SOURCE_DRIFT')
            path = Path(origin.__file__)
            candidates = (sdk.joinpath(*module_name.split('.')).with_suffix('.py'),
                          sdk.joinpath(*module_name.split('.')) / '__init__.py')
            need(path in candidates, 'HOME_NOOP_SOURCE_DRIFT')
            raw, st = read(path, 524288)
            need(_native_symbol(origin, symbol, raw, path) is predicate, 'HOME_NOOP_SOURCE_DRIFT')
            pin = (str(path), hashlib.sha256(raw).hexdigest(), st)
            need(captured_predicate is None or captured_predicate == pin, 'HOME_NOOP_SOURCE_DRIFT')
            captured_predicate = pin
            need(predicate(soul) is False, 'HOME_NOOP_REPAIR_REQUIRED')
            observation['native_nonlegacy_SOUL_checked'] = True
            for relative, symbols in binding['loaded_abi'].items():
                name = relative[:-3].replace('/', '.') if not relative.endswith('/__init__.py') else relative[:-12].replace('/', '.')
                loaded = sys.modules.get(name)
                if loaded is not None:
                    for symbol in symbols:_native_symbol(loaded, symbol, sources[relative][0], sdk / relative)
        finally:checking_native = False
    def recheck():
        need(not checking_native, 'HOME_NOOP_SOURCE_DRIFT')
        environment(); no_legacy()
        for p, pin in ancestors.items():need(ident(protected(p, True)) == pin)
        for role, before in directories.items():
            after = protected(home / role, True)
            # Shared directories can gain unrelated children from native writers.
            need(ident(after) == ident(before))
            if after.st_ctime_ns != before.st_ctime_ns and role not in observation['ctime_changed_roles']:
                observation['ctime_changed_roles'].append(role or 'HOME')
        need(newest() == good, 'HOME_NOOP_IDENTITY_DRIFT')
        for role, expected in files.items():need(read(home / role, 1048576) == expected)
        for relative, (_, before) in sources.items():need(shape(protected(sdk / relative, False)) == before, 'HOME_NOOP_SOURCE_DRIFT')
    def allowed(value, operation, args):
        if not isinstance(value, (str, bytes, os.PathLike)):return False
        path = Path(os.fsdecode(value))
        if not path.is_absolute() or '..' in path.parts:return False
        try:role = str(path.relative_to(home))
        except ValueError:return False
        role = '' if role == '.' else role
        if role not in directories:return False
        if len(args) > 2 and args[2] not in (None, -1):return False
        if operation not in ('mkdir', 'home-chmod'):return False
        recheck(); native_soul(True)
        if operation == 'home-chmod':
            if role not in skeleton or len(args) < 2 or type(args[1]) is not int or args[1] != 0o700:return False
            observation['same_mode_chmod'] += 1
        else:observation['existing_mkdir'] += 1
        return True
    def finish():
        recheck()
        native_soul(bool(observation['existing_mkdir'] or observation['same_mode_chmod']))
        observation['content_permissions_preserved'] = True
    return {'allowed': allowed, 'recheck': recheck, 'finish': finish, 'observation': observation}
