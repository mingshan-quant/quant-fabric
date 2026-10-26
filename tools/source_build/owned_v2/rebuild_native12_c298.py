"""Reconstruct the frozen twelve-member Native Source, without executing it."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat

FORWARD = 'evidence/native12-c298-source-forward.json'
FORWARD_PIN = {'bytes': 6868, 'sha256': '740268756689b18189363417e506070ca04bb1790b4026f53ea8dc94320118ea'}
DELTA_ROOT = 'tools/source_build/owned_v2/native12/overrides/'


def need(value, code):
    if not value:
        raise ValueError('Native12_Source:' + code)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def archived_input(root,name):
    import importlib.util
    p=Path(__file__).with_name('archived_recovery_inputs_v1.py')
    spec=importlib.util.spec_from_file_location('_fixed_recovery_inputs',p)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.read_archived(root,name)

def required_bytes(root,name):
    # Test/rebuild fixtures retain original paths and bytes. A present bad input
    # is never replaced from archive; normal make_plan still validates all pins.
    import os
    path=Path(root)/name
    return path.read_bytes()if os.path.lexists(path)else archived_input(root,name)

def read_exact(root, name, expected):
    rel = PurePosixPath(name)
    need(type(name) is str and not rel.is_absolute() and '\\' not in name and
         all(p not in ('', '.', '..') for p in name.split('/')), 'RELATIVE_MEMBER')
    path = root / name
    import os
    if not os.path.lexists(path):
        raw=archived_input(root,name)
        need(pin(raw)==expected,'WHOLE_SOURCE:'+name)
        return raw
    before = path.lstat()
    ident = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(path.resolve(strict=True) == path and stat.S_ISREG(before.st_mode) and
         0 < before.st_size <= 262144, 'PHYSICAL_BOUNDED_SOURCE')
    raw = path.read_bytes()
    need(ident(before) == ident(path.lstat()) and pin(raw) == expected, 'WHOLE_SOURCE:' + name)
    return raw


def make_plan(root):
    root = Path(root).resolve(strict=True)
    forward = json.loads(read_exact(root, FORWARD, FORWARD_PIN))
    need(forward['schema'] == 'qf.native12-c298-source-forward.v1' and
         forward['source_files'] == 12 and forward['reused_Git_sources'] == 5 and
         forward['new_Git_source_members'] == 7, 'FROZEN_TWELVE')
    members, refs = forward['members'], forward['refs']
    sources, required = {}, [FORWARD]
    for name, row in members.items():
        need('/' not in name and name.endswith('.py') and row['kind'] in
             ('reuse_existing', 'exact_adopted_delta'), 'SOURCE_MEMBER')
        prefix = 'runtime/hub/' if row['kind'] == 'reuse_existing' else DELTA_ROOT
        need(row['path'] == prefix + name, 'EXISTING_SOURCE_MAPPING')
        sources[name] = read_exact(root, row['path'], {k: row[k] for k in ('bytes', 'sha256')})
        compile(sources[name], '<inert Native12 Source:' + name + '>', 'exec', dont_inherit=True)
        required.append(row['path'])
    need(len(sources) == 12 and sum(map(len, sources.values())) == forward['source_bytes'] == 470206 and
         sum(r['kind'] == 'reuse_existing' for r in members.values()) == 5, 'EXACT_TWELVE_TOTAL')
    bodies = {}
    for label, row in refs.items():
        bodies[label] = read_exact(root, row['path'], {k: row[k] for k in ('bytes', 'sha256')})
        required.append(row['path'])
    publication = json.loads(bodies['publication'])
    pins = {name: pin(raw)['sha256'] for name, raw in sources.items()}
    compact = json.dumps(pins, sort_keys=True, separators=(',', ':')).encode()
    directory = '11_packages/research_supply/issuer-source-' + hashlib.sha256(compact).hexdigest() + '/runtime'
    need(publication['replacement_source_pins'] == pins and
         directory == publication['source_directory'] == forward['source_directory'], 'ORIGINAL_CONTENT_ADDRESS')
    owners = {'schema_version': 'research_consumer_owner_scope_v1', 'entrypoints': {
        '/opt/quant-fabric/' + directory + '/hermes_deterministic_intake.py':
        pins['hermes_deterministic_intake.py']}, 'import_modules': {}}
    need((json.dumps(owners, sort_keys=True, indent=2) + '\n').encode() == bodies['owners'],
         'ORIGINAL_OWNER_EXACT')
    files = {directory + '/' + name: raw for name, raw in sources.items()}
    files.update({'publication.json': bodies['publication'], 'owners.json': bodies['owners']})
    return {'files': files, 'sources': sources, 'required_paths': sorted(required),
            'forward': forward, 'summary': {'source_files': 12, 'source_bytes': 470206,
            'reused_Git_sources': 5, 'new_Git_source_members': 7, 'output_files': 14,
            'source_directory': directory, 'business_modules_executed': False,
            'deployment_or_Native_or_research_acceptance': False}}


def rebuild(root, output):
    root = Path(root).resolve(strict=True)
    output = Path(output).absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists() and
         not output.is_symlink() and not output.is_relative_to(root), 'CREATE_ONLY_EXTERNAL_OUTPUT')
    plan = make_plan(root)
    output.mkdir(mode=0o700)
    for name, raw in plan['files'].items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(raw)
    return plan['summary']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))
