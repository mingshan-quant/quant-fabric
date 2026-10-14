"""Fresh-process entry for the explicitly versioned three-role RUN profile.

Identity loading only. Original signed delegation/Registry and all execution
gates remain in the original consumer functions; this entry grants nothing.
"""
import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import stat
from pathlib import Path
import sys


def checked(path, pin, limit):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError('research_run_bootstrap:physical_or_bound')
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
        raise ValueError('research_run_bootstrap:physical_or_bound')
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(fd)
        if identity(before) != identity(opened):
            raise ValueError('research_run_bootstrap:identity')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        if identity(opened) != identity(os.fstat(fd)):
            raise ValueError('research_run_bootstrap:identity')
    finally:
        os.close(fd)
    after = path.lstat()
    if identity(before) != identity(after) or len(raw) != before.st_size or len(raw) > limit or hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('research_run_bootstrap:identity')
    return raw


def main():
    parser = argparse.ArgumentParser()
    for name in ('root', 'profile', 'profile-sha256', 'owner-scope', 'owner-scope-sha256', 'entry', 'entry-sha256'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    root, profile = Path(args.root), Path(args.profile)
    if not root.is_absolute() or root.resolve() != root or not profile.is_relative_to(root):
        raise ValueError('research_run_bootstrap:root_or_profile')
    value = json.loads(checked(profile, args.profile_sha256, 131072))
    if not Path(args.owner_scope).is_relative_to(root):
        raise ValueError('research_run_bootstrap:owner_scope_path')
    owners = json.loads(checked(Path(args.owner_scope), args.owner_scope_sha256, 131072))
    if set(owners) != {'schema_version', 'entrypoints', 'import_modules'} or owners['schema_version'] != 'research_consumer_owner_scope_v1':
        raise ValueError('research_run_bootstrap:owner_fields')
    for path, pin in owners['entrypoints'].items():
        if not Path(path).is_relative_to(root):
            raise ValueError('research_run_bootstrap:owner_entry_scope')
        checked(Path(path), pin, 524288)
    directory = root / value['source_directory']
    core = value['core_profile'] if value.get('schema_version') == 'deterministic_RUN_private_resource_bundle_profile_v2' else value
    primary = core['profiles']['control']
    own = directory / 'research_run_bootstrap.py'
    checked(own, primary['research_run_bootstrap.py'], 524288)
    if Path(__file__) != own:
        raise ValueError('research_run_bootstrap:loaded_entry')
    source = directory / 'research_run_profile.py'
    raw = checked(source, primary['research_run_profile.py'], 524288)
    spec = importlib.util.spec_from_file_location('_qf_run_profile_entry', source)
    helper = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(source), 'exec', dont_inherit=True), helper.__dict__)
    helper.install(root, value, primary, owners['import_modules'])
    entry = Path(args.entry)
    if entry.parent != directory:
        if owners['entrypoints'].get(str(entry)) != args.entry_sha256:
            raise ValueError('research_run_bootstrap:entry_scope')
        raw = checked(entry, args.entry_sha256, 524288)
        sys.argv = [str(entry), *(args.args[1:] if args.args[:1] == ['--'] else args.args)]
        namespace = {'__name__':'__main__', '__file__':str(entry), '__package__':None,
            '__spec__':None, '_QF_VERIFIED_SOURCE_SHA':args.entry_sha256}
        exec(compile(raw, str(entry), 'exec', dont_inherit=True), namespace)
        return 0
    if (entry.name not in helper.contract(value, primary) or
        helper.contract(value, primary)[entry.name] != args.entry_sha256):
        raise ValueError('research_run_bootstrap:entry_scope')
    module = importlib.import_module(entry.stem)
    if not callable(getattr(module, 'main', None)):
        raise ValueError('research_run_bootstrap:entry_main')
    sys.argv = [str(entry), *(args.args[1:] if args.args[:1] == ['--'] else args.args)]
    return module.main()


if __name__ == '__main__':
    raise SystemExit(main())
