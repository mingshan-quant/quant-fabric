"""Fresh-process source loader for the qualified research consumer closure.

Main validates the signed scope and fences deployment before invocation.
The live consumer still verifies the original signature and Registry event;
this loader supplies load-time identity, not additional authority.
"""
import argparse
import hashlib
import importlib.abc
import importlib.util
import json
from pathlib import Path
import sys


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


class VerifiedFinder(importlib.abc.MetaPathFinder):
    def __init__(self, root, pins, owners=None):
        self.root, self.pins, self.owners = root, pins, owners or {}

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
        file = getattr(self,'source_directory',self.root/'10_scripts') / name
        checked(file, self.pins[name], 524288)
        return importlib.util.spec_from_file_location(fullname, file,
                    loader=VerifiedLoader(file, self.pins[name]))


def install(root, pins, owners=None, source_directory=None):
    root = Path(root)
    if root.resolve() != root or not 1 <= len(pins) <= 32:
        raise RuntimeError("research_bootstrap:closure_bound")
    directory=root/'10_scripts' if source_directory is None else Path(source_directory)
    if directory.resolve()!=directory or root not in directory.parents:
        raise RuntimeError('research_bootstrap:source_directory')
    for name, pin in pins.items():
        if Path(name).name != name or not name.endswith(".py") or not name[:-3].isidentifier():
            raise RuntimeError("research_bootstrap:source_name")
        checked(directory / name, pin, 524288)
        if name[:-3] in sys.modules:
            raise RuntimeError("research_bootstrap:module_already_loaded:" + name)
    for name, ref in (owners or {}).items():
        if name not in {'main','uvicorn'} or name in sys.modules:
            raise RuntimeError('research_bootstrap:owner_module')
        path = Path(ref['path'])
        if root not in path.parents:
            raise RuntimeError('research_bootstrap:owner_path')
        checked(path, ref['sha256'], 1048576)
    finder = VerifiedFinder(root, dict(pins), owners)
    finder.source_directory=directory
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
    if entry.name == 'hermes_deterministic_intake.py':
        # One compiled module owns both main() execution state and imports by
        # the original signer/Registry. A separate __main__ dictionary would
        # split this invocation's audit state from native_intake's imports.
        matches=[f for f in sys.meta_path if isinstance(f,VerifiedFinder)
                 and getattr(f,'source_directory',f.root/'10_scripts')==entry.parent
                 and f.pins.get(entry.name)==pin and f.root==root]
        if len(matches)!=1:
            raise RuntimeError('research_bootstrap:intake_entry_finder_identity')
        import importlib
        module=importlib.import_module(entry.stem)
        loader=getattr(module,'__loader__',None)
        if (not isinstance(loader,VerifiedLoader) or loader.path!=entry or loader.pin!=pin
            or Path(module.__file__)!=entry or getattr(module,'_QF_VERIFIED_SOURCE_SHA',None)!=pin):
            raise RuntimeError('research_bootstrap:intake_entry_module_identity')
        checked(entry,pin,1048576)
        sys.argv=[str(entry),*tail]
        raise SystemExit(module.main())
    sys.path.insert(0, str(entry.parent))
    sys.argv = [str(entry), *tail]
    namespace = {'__name__':'__main__','__file__':str(entry),
                 '__package__':None,'__spec__':None,'__cached__':None,
                 '_QF_VERIFIED_SOURCE_SHA':pin}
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
    directory=None
    if scope.get('schema_version')in {'hermes_intake_source_publication_v1','hermes_intake_fixed_D_probe_source_publication_v1','hermes_intake_daily_research_source_publication_v1'}:
        if set(scope)!={'schema_version','mission','source_directory','replacement_source_pins'} or scope['mission']!='CODEX-QUANT-ROOT-ASCENT-20260909':
            raise RuntimeError('research_bootstrap:intake_publication_fields')
        control_members={'active_root_contract.py','canonical_delivery_registry.py',
            'deterministic_delegation_review.py','deterministic_intake_sources.py',
            'hermes_deterministic_intake.py','hub_canonical_accept.py',
            'research_consumer_bootstrap.py','research_deterministic_grant.py',
            'research_development_supply.py','research_development_supply_contract.py'}
        if scope['schema_version']=='hermes_intake_fixed_D_probe_source_publication_v1':
            control_members|={'owned_D_interpreter_review_v1.py','deterministic_preengine_snapshot.py','deterministic_snapshot_query.py','deterministic_snapshot_sandbox.py'}
        if scope['schema_version']=='hermes_intake_daily_research_source_publication_v1':
            control_members|={'research_daily_envelope_v1.py','research_run_profile.py'}
        if type(pins) is not dict or set(pins)!=control_members:
            raise RuntimeError('research_bootstrap:exact_control_closure')
        digest=hashlib.sha256(json.dumps(pins,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        expected='11_packages/research_supply/issuer-source-'+digest+'/runtime'
        directory=args.root/expected
        if scope['source_directory']!=expected or Path(__file__)!=directory/'research_consumer_bootstrap.py' or owners['import_modules'] or owners['entrypoints']!={str(directory/'hermes_deterministic_intake.py'):pins.get('hermes_deterministic_intake.py')}:
            raise RuntimeError('research_bootstrap:isolated_intake_owner')
    install(args.root, pins, owners['import_modules'],directory)
    tail = args.args[1:] if args.args[:1] == ["--"] else args.args
    execute_entry(args.root, args.entry, owners, tail)


if __name__ == "__main__":
    main()
