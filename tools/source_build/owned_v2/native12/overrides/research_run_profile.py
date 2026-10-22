"""Versioned RUN source identity; no signing, scheduling or authority creation.

The existing bootstrap's 32-member contract remains unchanged. This explicit
forward contract separates the control, material and result callable closures,
each capped at 32 sources; the signed delegation binds the complete profile.
Every member still has one immutable source pin and fresh loader identity.
"""
import hashlib
import ast
import importlib.abc
import importlib.machinery
from importlib.machinery import PathFinder as _StdlibPathFinder
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import types

SCHEMA = 'deterministic_RUN_role_source_profile_v1'
ROLES = ('control', 'material', 'result')
SHA = re.compile('[0-9a-f]{64}')
MAX_SOURCE = 524288
MAX_TOTAL = 4194304


def source_name(name):
    return (type(name) is str and not name.startswith('/') and
            1 <= len(name.split('/')) <= 2 and name.endswith('.py') and
            all(p.isidentifier() for p in name[:-3].split('/')))


def module_name(name):
    return name[:-3].removesuffix('/__init__').replace('/', '.')


def import_sources(imported, pins):
    parts = imported.split('.')
    result = set()
    for i in range(1, len(parts) + 1):
        prefix = '/'.join(parts[:i])
        for name in (prefix + '.py', prefix + '/__init__.py'):
            if name in pins:
                result.add(name)
    return result


def need(ok, code):
    if not ok:
        raise ValueError('research_run_profile:' + code)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def contract(value, primary):
    need(type(value) is dict and set(value) == {'schema_version', 'mission',
         'profiles', 'dependencies', 'source_directory'}, 'fields')
    need(value['schema_version'] in {SCHEMA,'deterministic_RUN_role_source_profile_v2_owned_leaf','deterministic_RUN_role_source_profile_v3_daily'} and
         value['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909', 'scope')
    profiles = value['profiles']
    need(type(profiles) is dict and set(profiles) == set(ROLES), 'roles')
    pins = {}
    for role in ROLES:
        members = profiles[role]
        bound=(37 if role=='control' else 36)if value['schema_version']=='deterministic_RUN_role_source_profile_v3_daily'else(36 if value['schema_version']=='deterministic_RUN_role_source_profile_v2_owned_leaf'else 32)
        need(type(members) is dict and 1 <= len(members) <= bound, 'role_bound:' + role)
        for name, pin in members.items():
            need(source_name(name) and
                 type(pin) is str and SHA.fullmatch(pin), 'member')
            need(name not in pins, 'overlapping_role')
            pins[name] = pin
    need(type(primary) is dict and profiles['control'] == primary, 'primary_binding')
    deps = value['dependencies']
    need(type(deps) is dict and set(deps) == set(pins), 'dependency_inventory')
    for name, names in deps.items():
        need(type(names) is list and names == sorted(set(names)) and
             all(n in pins for n in names), 'uncovered_dependency:' + name)
    identity = hashlib.sha256(encoded({'profiles': profiles, 'dependencies': deps})).hexdigest()
    expected = '11_packages/research_supply/run-source-' + identity + '/runtime'
    need(value['source_directory'] == expected, 'content_directory')
    return pins


def read_source(path, pin):
    import stat
    need(path.is_absolute() and path.resolve(strict=True) == path, 'physical_source')
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= MAX_SOURCE, 'source_bound')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(fd)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        need(identity(before) == identity(opened), 'source_changed:' + path.name)
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(MAX_SOURCE + 1)
        need(identity(opened) == identity(os.fstat(fd)), 'source_changed:' + path.name)
    finally:
        os.close(fd)
    after = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(identity(before) == identity(after) and len(raw) == before.st_size and
         hashlib.sha256(raw).hexdigest() == pin, 'source_changed:' + path.name)
    return raw


def verified_bootstrap_main(module, path, directory, pins):
    """Bind the native script cache to the exact pinned bootstrap body.

    The script remains __main__ when it later changes argv for a consumer.
    The stdlib multiprocessing alias must be this same verified object.
    No other project script, alias, or caller-supplied exemption is accepted.
    """
    file = directory / 'research_run_bootstrap.py'
    pin = pins.get(file.name)
    loader = getattr(module, '__loader__', None)
    need(pin is not None and path == file and
         getattr(module, '__name__', None) == '__main__' and
         getattr(module, '__spec__', None) is None and
         getattr(module, '__package__', None) is None and
         type(loader) is importlib.machinery.SourceFileLoader and
         loader.name == '__main__' and loader.path == str(file) and
         getattr(module, '__cached__', None) is None,
         'cached_bootstrap_identity')
    raw = read_source(file, pin)
    compiled = compile(raw, str(file), 'exec', dont_inherit=True)
    codes = {c.co_name: c for c in compiled.co_consts if type(c) is types.CodeType}
    for name in ('checked', 'main'):
        function = getattr(module, name, None)
        need(type(function) is types.FunctionType and
             function.__globals__ is module.__dict__ and
             function.__closure__ is None and function.__defaults__ is None and
             function.__kwdefaults__ is None and
             function.__code__.co_filename == str(file) and
             function.__code__ == codes.get(name),
             'cached_bootstrap_body:' + name)


def check_project_cache(root, directory, pins, owners=None):
    """Import caches bypass MetaPathFinder; inspect those origins as well."""
    owners = owners or {}
    for name, module in tuple(sys.modules.items()):
        if module is None:
            continue
        origins = [getattr(module, '__file__', None),
                   getattr(getattr(module, '__spec__', None), 'origin', None)]
        for origin in origins:
            if not isinstance(origin, str) or origin in {'built-in', 'frozen'}:
                continue
            path = Path(origin).resolve()
            if not (path.is_relative_to(directory) or path.is_relative_to(root / '10_scripts')):
                continue
            if name in {'__main__', '__mp_main__'}:
                need(module is sys.modules.get('__main__'), 'cached_bootstrap_alias_identity')
                verified_bootstrap_main(module, path, directory, pins)
                continue
            matched = next((n for n in pins if module_name(n) == name), None)
            file = directory / (matched or (name + '.py'))
            pin = pins.get(matched)
            if name in owners:
                file, pin = Path(owners[name]['path']), owners[name]['sha256']
            loader = getattr(module, '__loader__', None)
            need(pin is not None and path == file and
                 getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) == pin and
                 type(loader).__name__ == 'RunLoader' and
                 loader.exec_module.__func__.__code__.co_filename == str(directory / 'research_run_profile.py') and
                 loader.path == file and loader.pin == pin,
                 'cached_project_origin:' + name)


def verify(root, value, primary, *, loaded=True):
    root = Path(root)
    need(root.is_absolute() and root.resolve() == root, 'root')
    pins = contract(value, primary)
    directory = root / value['source_directory']
    if loaded:
        check_project_cache(root, directory, pins)
    total = 0
    for name, pin in pins.items():
        file = directory / name
        raw = read_source(file, pin)
        total += len(raw)
        need(total <= MAX_TOTAL, 'aggregate_source_bound')
        actual = set()
        for node in ast.walk(ast.parse(raw, filename=str(file))):
            names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module else
                [n.name for n in node.names] if isinstance(node, ast.Import) else [])
            for imported in names:
                actual.update(import_sources(imported, pins))
        need(sorted(actual) == value['dependencies'][name], 'dependency_body:' + name)
        module = sys.modules.get(module_name(name))
        if loaded and module is not None:
            loader = getattr(module, '__loader__', None)
            need(Path(getattr(module, '__file__', '')) == file and
                 getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) == pin and
                 type(loader).__name__ == 'RunLoader' and
                 loader.exec_module.__func__.__code__.co_filename == str(directory/'research_run_profile.py') and
                 loader.path == file and loader.pin == pin,
                 'loaded_source:' + name)
    return directory, pins


class RunLoader(importlib.abc.Loader):
    def __init__(self, path, pin, context=None):
        self.path, self.pin, self.context = path, pin, context

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raw = read_source(self.path, self.pin)
        module.__file__ = str(self.path)
        module._QF_VERIFIED_SOURCE_SHA = self.pin
        if self.context is not None:
            check_project_cache(*self.context)
        exec(compile(raw, str(self.path), 'exec', dont_inherit=True), module.__dict__)


class RunFinder(importlib.abc.MetaPathFinder):
    def __init__(self, root, directory, pins, owners=None):
        self.root, self.directory, self.pins = root, directory, dict(pins)
        self.owners = dict(owners or {})

    def find_spec(self, fullname, path=None, target=None):
        if fullname in self.owners:
            value = self.owners[fullname]
            file = Path(value['path'])
            package = file.name == '__init__.py'
            return importlib.util.spec_from_file_location(fullname, file,
                loader=RunLoader(file, value['sha256'], (self.root, self.directory, self.pins, self.owners)),
                submodule_search_locations=[str(file.parent)] if package else None)
        name = fullname.replace('.', '/') + '.py'
        if name not in self.pins and fullname.replace('.', '/') + '/__init__.py' in self.pins:
            name = fullname.replace('.', '/') + '/__init__.py'
        if name in self.pins:
            file = self.directory / name
            return importlib.util.spec_from_file_location(fullname, file,
                loader=RunLoader(file, self.pins[name], (self.root, self.directory, self.pins, self.owners)),
                submodule_search_locations=[str(file.parent)] if file.name == '__init__.py' else None)
        # An unlisted project import must not fall back to healthy legacy code
        # and silently mix generations. Third-party/stdlib imports are unchanged.
        spec = _StdlibPathFinder.find_spec(fullname, path)
        if spec and spec.origin and spec.origin not in {'built-in', 'frozen'}:
            origin = Path(spec.origin)
            need(not origin.is_relative_to(self.directory) and
                 not origin.is_relative_to(self.root / '10_scripts'),
                 'unpinned_project_import:' + fullname)
        return None


def install(root, value, primary, owners=None):
    root = Path(root)
    directory, pins = verify(root, value, primary, loaded=False)
    check_project_cache(root, directory, pins, owners)
    need(all(module_name(n) not in sys.modules for n in pins), 'cached_project_module')
    for name, binding in (owners or {}).items():
        need(name in {'main', 'uvicorn'} and name not in sys.modules and
             type(binding) is dict and set(binding) == {'path', 'sha256'}, 'owner_module')
        file = Path(binding['path'])
        need(file.is_relative_to(root) and type(binding['sha256']) is str and
             SHA.fullmatch(binding['sha256']), 'owner_scope')
        read_source(file, binding['sha256'])
    finder = RunFinder(Path(root), directory, pins, owners)
    sys.meta_path.insert(0, finder)
    return finder
