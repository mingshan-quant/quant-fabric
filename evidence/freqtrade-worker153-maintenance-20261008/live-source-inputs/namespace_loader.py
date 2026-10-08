"""Candidate scope-pinned source namespace; independent source review pending.

Derived from qualified loader83e98; this source-root change is NOT prequalified.
Canonical Root, owner/entry paths and consumer governance checks are unchanged.
Only the hashed scope can select a separate physical source directory.
"""
import argparse
import hashlib
import importlib.abc
import importlib.util
import json
from pathlib import Path
import sys


# The cost-custody closure needs 36 files; retain the old 32-file byte budget.
MAX_SOURCE_FILES = 36
MAX_CLOSURE_BYTES = 32 * 524288


def checked(path, pin, limit):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path or not path.is_file():
        raise RuntimeError("research_bootstrap:physical_source")
    if path.stat().st_size > limit:
        raise RuntimeError("research_bootstrap:source_bound")
    raw = path.read_bytes()
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != pin:
        raise RuntimeError("research_bootstrap:source_identity:" + str(path))
    return raw


class VerifiedLoader(importlib.abc.Loader):
    def __init__(self, path, pin):
        self.path, self.pin = path, pin

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raw = checked(self.path, self.pin, 524288)
        module.__file__ = str(self.path)
        module._QF_VERIFIED_SOURCE_SHA = self.pin
        exec(compile(raw, str(self.path), "exec", dont_inherit=True), module.__dict__)


def physical_source_root(root, source_root=None):
    path = root / '10_scripts' if source_root is None else Path(source_root)
    if not path.is_absolute() or path.resolve() != path or root not in path.parents or not path.is_dir():
        raise RuntimeError('research_bootstrap:physical_source_root')
    return path


class VerifiedFinder(importlib.abc.MetaPathFinder):
    def __init__(self, root, pins, owners=None, source_root=None):
        self.root, self.pins, self.owners = root, pins, owners or {}
        self.source_root = physical_source_root(root, source_root)

    def find_spec(self, fullname, path=None, target=None):
        name = fullname + ".py"
        if fullname in self.owners:
            ref = self.owners[fullname]
            file = Path(ref['path'])
            pin = ref['sha256']
            checked(file, pin, 1048576)
            package = file.name == '__init__.py'
            return importlib.util.spec_from_file_location(fullname, file,
                loader=VerifiedLoader(file, pin),
                submodule_search_locations=[str(file.parent)] if package else None)
        if name not in self.pins:
            return None
        file = self.source_root / name
        checked(file, self.pins[name], 524288)
        return importlib.util.spec_from_file_location(fullname, file,
                    loader=VerifiedLoader(file, self.pins[name]))


def install(root, pins, owners=None, *, source_root=None):
    root = Path(root)
    if root.resolve() != root or not 1 <= len(pins) <= MAX_SOURCE_FILES:
        raise RuntimeError("research_bootstrap:closure_bound")
    sources = physical_source_root(root, source_root)
    total_bytes = 0
    for name, pin in pins.items():
        if Path(name).name != name or not name.endswith(".py") or not name[:-3].isidentifier():
            raise RuntimeError("research_bootstrap:source_name")
        total_bytes += len(checked(sources / name, pin, 524288))
        if total_bytes > MAX_CLOSURE_BYTES:
            raise RuntimeError("research_bootstrap:closure_bytes")
        if name[:-3] in sys.modules:
            raise RuntimeError("research_bootstrap:module_already_loaded:" + name)
    for name, ref in (owners or {}).items():
        if name not in {'main','uvicorn'} or name in sys.modules:
            raise RuntimeError('research_bootstrap:owner_module')
        path = Path(ref['path'])
        if root not in path.parents:
            raise RuntimeError('research_bootstrap:owner_path')
        checked(path, ref['sha256'], 1048576)
    finder = VerifiedFinder(root, dict(pins), owners, sources)
    sys.meta_path.insert(0, finder)
    return finder


def execute_entry(root, entry, owners, tail):
    entry = Path(entry)
    if root not in entry.parents or entry.resolve() != entry:
        raise RuntimeError('research_bootstrap:entry_scope')
    pin = owners.get('entrypoints',{}).get(str(entry))
    if not pin:
        raise RuntimeError('research_bootstrap:entry_not_pinned')
    raw = checked(entry, pin, 1048576)
    sys.path.insert(0, str(entry.parent))
    sys.argv = [str(entry), *tail]
    namespace = {'__name__':'__main__','__file__':str(entry),
                 '__package__':None,'__spec__':None,'__cached__':None}
    exec(compile(raw, str(entry), 'exec', dont_inherit=True), namespace)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--scope", required=True, type=Path)
    parser.add_argument("--scope-sha256", required=True)
    parser.add_argument('--owner-scope', required=True, type=Path)
    parser.add_argument('--owner-scope-sha256', required=True)
    parser.add_argument("--entry", required=True, type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    scope = json.loads(checked(args.scope, args.scope_sha256, 1048576))
    pins = scope["replacement_source_pins"]
    owners = json.loads(checked(args.owner_scope, args.owner_scope_sha256, 1048576))
    if (set(owners) != {'schema_version','entrypoints','import_modules'} or
        owners['schema_version'] != 'research_consumer_owner_scope_v1'):
        raise RuntimeError('research_bootstrap:owner_scope')
    for path, pin in owners['entrypoints'].items():
        if args.root not in Path(path).parents:
            raise RuntimeError('research_bootstrap:entry_scope')
        checked(Path(path), pin, 1048576)
    source_root = scope.get('source_root')
    if 'source_root' in scope and (type(source_root) is not str or not source_root):
        raise RuntimeError('research_bootstrap:scope_source_root')
    install(args.root, pins, owners['import_modules'], source_root=source_root)
    tail = args.args[1:] if args.args[:1] == ["--"] else args.args
    execute_entry(args.root, args.entry, owners, tail)


if __name__ == "__main__":
    main()
