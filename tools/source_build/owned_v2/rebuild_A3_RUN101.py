#!/usr/bin/env python3
"""Reproduce frozen A3 RUN101 from repository Sources, with create-only output.

No service, Worker, issuer, task, signing, network or business entry is imported.
Only original whole-pinned deps/compact and profile-verifier declarations run.
The output must be outside the repository and its parent must already exist.
"""
import argparse
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys


SUPPORTS = {
    'evidence/root101-owned-v2-local10-build.original.json':
        (17167, '86971da35ced83cb22f2123530a806b2f27f98dd4387c3b76b165aeee763c4cd'),
    'evidence/root101-owned-v2-local10-profile.original.json':
        (26398, 'c38871faa0947b2e46361bcc7747c9e738de02dc4973b601ee063283f0971845'),
    'evidence/root101-owned-v2-local10-index.original.json':
        (20683, '77447858b13633f73e2d4627be2e0a5982fb6db09f43580bce99413454aae3fc'),
    'evidence/root101-owned-v2-local10-freeze.original.json':
        (3571, '9a7dd2a10bc89a43bc08764a0fd672168a15c826d40f7812972204421a8c9a7c'),
}
ALGORITHM = 'tools/source_build/owned_v2/original/prepare_final197_shared95_Source_only_r1.py'
ALGORITHM_PIN = (12174, '935fb9df423461099df9d373a31bf57ab7cd581e5befe9d1c99a7a0076ad4671')
LOADER = 'qf_typed_migration_r2/loaded.py'
CHANGED = {
    'qf_current_eligible_p_r8.py':
        (67939, '91397d1b25d9d7b702418a89cc619477dfe60ddc5e7e3664722ad2a4c1cb2c93'),
    'qf_current_eligible_issuer_r8.py':
        (18269, 'c29ed3a5e88c2e82cee32642e83487dc0981aaaaa3b9e9b32fef90bb63287185'),
    LOADER: (13142, '71eb91668f1076a13c704a037f7738bd575be98e969b21a2474792cbd5a5bca6'),
}
RUN_DIRECTORY = ('11_packages/research_supply/run-source-'
                 '451bb37009c468f3f238001d109c26aa74a609557ff6bcbb50f0ef831055d071/runtime')
EXPECTED = {
    'index': (20683, '17db8a518e94489bac7861afe4447451836b7dcc987cea8c340ccd8cb7b5bca0'),
    'profile': (26398, '745ac78a8b415d5c2dac6745267c6374072691ab68faf164413c1dab824c7f80'),
    'manifest': (17387, '0586d784cf6512dd09a3531d7845904f8c5ddeb1314011fc552f5f686783d9b6'),
}


def need(value, reason):
    if not value:
        raise ValueError('A3_Source_rebuild:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(raw):
    return len(raw), sha(raw)


def enc(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False) + '\n').encode()


def read_exact(root, name, expected):
    relative = Path(name)
    need(not relative.is_absolute() and '..' not in relative.parts,
         'INPUT_RELATIVE_PATH')
    path = root / relative
    need(path.resolve(strict=True) == path, 'PHYSICAL_INPUT:' + name)
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= 524288,
         'INPUT_BOUND:' + name)
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    raw = path.read_bytes()
    need(identity(before) == identity(path.stat()) and pin(raw) == expected,
         'INPUT_WHOLE:' + name)
    need(raw.decode('utf-8').encode('utf-8') == raw, 'INPUT_UTF8:' + name)
    return raw


def original_algorithm(raw):
    need(pin(raw) == ALGORITHM_PIN, 'ORIGINAL_ALGORITHM_WHOLE')
    nodes = [n for n in ast.parse(raw).body
             if isinstance(n, ast.FunctionDef) and n.name in {'deps', 'compact'}]
    need({n.name for n in nodes} == {'deps', 'compact'} and len(nodes) == 2,
         'ORIGINAL_ALGORITHM_DECLARATIONS')
    scope = {'ast': ast, 'json': json}
    exec(compile(ast.Module(body=nodes, type_ignores=[]),
                 '<whole-pinned original deps/compact>', 'exec'), scope)
    return scope['deps'], scope['compact']


def original_profile_verifier(raw):
    """Extract original verifier only; never import the RUN module or install it."""
    functions = {'source_name', 'module_name', 'import_sources', 'need',
                 'encoded', 'contract', 'read_source', 'verify'}
    constants = {'SCHEMA', 'ROLES', 'SHA', 'MAX_SOURCE', 'MAX_TOTAL'}
    nodes = []
    for node in ast.parse(raw).body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            nodes.append(node)
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1 and
              isinstance(node.targets[0], ast.Name) and node.targets[0].id in constants):
            nodes.append(node)
    need({n.name for n in nodes if isinstance(n, ast.FunctionDef)} == functions and
         len(nodes) == len(functions) + len(constants), 'ORIGINAL_VERIFIER_DECLARATIONS')
    scope = dict(ast=ast, hashlib=hashlib, json=json, os=os, Path=Path, re=re, sys=sys)
    exec(compile(ast.Module(body=nodes, type_ignores=[]),
                 '<whole-pinned original profile verifier>', 'exec'), scope)
    return scope['verify']


def _plan(root):
    frozen = {name: read_exact(root, name, expected)
              for name, expected in SUPPORTS.items()}
    parent = json.loads(frozen['evidence/root101-owned-v2-local10-build.original.json'])
    profile = json.loads(frozen['evidence/root101-owned-v2-local10-profile.original.json'])
    parent_index = frozen['evidence/root101-owned-v2-local10-index.original.json']
    need(parent['source_files'] == 101 and len(parent['files']) == 101,
         'PARENT101')
    deps, compact = original_algorithm(read_exact(root, ALGORITHM, ALGORITHM_PIN))
    sources = {}
    for name, old in sorted(parent['files'].items()):
        need(name.endswith('.py') and '..' not in Path(name).parts and
             not Path(name).is_absolute(), 'SOURCE_NAME')
        expected = CHANGED.get(name, (old['bytes'], old['sha256']))
        sources[name] = read_exact(root, 'runtime/hub/' + name, expected)
        compile(sources[name], '<Source syntax only:' + name + '>', 'exec', dont_inherit=True)
    need(sum(map(len, sources.values())) == 2010300, 'SOURCE_TOTAL')
    read_exact(root, 'runtime/api/main.py',
               (parent['service_API_separate']['bytes'], parent['service_API_separate']['sha256']))
    need(len(parent['immutable_data_artifacts']) == 1, 'ONE_DATAFACT')
    old_data_name, data_pin = next(iter(parent['immutable_data_artifacts'].items()))
    need(Path(old_data_name).name == 'OWNED_V2_STRATEGY_BUILD_FACTS.json', 'DATAFACT_NAME')
    data_raw = read_exact(root, 'runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json',
                          (data_pin['bytes'], data_pin['sha256']))
    index = {'schema': 'typed_private_implementation_pins_integrated_r1', 'members': {
        name[:-3].removesuffix('/__init__').replace('/', '.'):
            {'bytes': len(raw), 'path': 'runtime/' + name, 'sha256': sha(raw)}
        for name, raw in sorted(sources.items()) if name != LOADER}}
    index_raw = enc(index)
    need(pin(index_raw) == EXPECTED['index'], 'EXACT_A3_INDEX')
    need(sha(parent_index) == parent['index']['sha256'], 'PARENT_INDEX_LINK')
    # Recover the pinned parent loader from the canonical A3 loader, then apply
    # the original one-literal operation. Both complete byte strings are pinned.
    current_loader = sources[LOADER]
    need(current_loader.count(sha(index_raw).encode()) == 1, 'ONE_A3_LOADER_LITERAL')
    old_loader = current_loader.replace(sha(index_raw).encode(), sha(parent_index).encode(), 1)
    old_pin = parent['files'][LOADER]
    need(pin(old_loader) == (old_pin['bytes'], old_pin['sha256']), 'PARENT_LOADER_WHOLE')
    sources[LOADER] = old_loader.replace(sha(parent_index).encode(), sha(index_raw).encode(), 1)
    need(sources[LOADER] == current_loader, 'EXACT_A3_LOADER')
    groups = {role: {name: sha(sources[name]) for name in members}
              for role, members in profile['profiles'].items()}
    dependencies = {name: deps(raw, sources) for name, raw in sorted(sources.items())}
    directory = ('11_packages/research_supply/run-source-' +
                 sha(compact({'profiles': groups, 'dependencies': dependencies})) + '/runtime')
    need(directory == RUN_DIRECTORY and {r: len(v) for r, v in groups.items()} ==
         {'control': 35, 'material': 32, 'result': 34}, 'EXACT_A3_RUN_AND_ROLES')
    profile = copy.deepcopy(profile)
    profile.update(profiles=groups, dependencies=dependencies, source_directory=directory)
    profile_raw = enc(profile)
    need(pin(profile_raw) == EXPECTED['profile'], 'EXACT_A3_PROFILE')
    changed = {name: {'old': old['sha256'], 'new': sha(sources[name])}
               for name, old in parent['files'].items() if sha(sources[name]) != old['sha256']}
    need(set(changed) == set(CHANGED), 'EXACT_THREE_SOURCE_DELTA')
    data = {directory + '/OWNED_V2_STRATEGY_BUILD_FACTS.json': data_pin}
    manifest = dict(schema='ownedv2_API_compile_once_candidate_A_RUN101_Source_build_v1',
                    Source_only=True, source_directory=directory, source_files=101,
                    source_bytes=sum(map(len, sources.values())),
                    roles={r: len(v) for r, v in groups.items()},
                    profile={'bytes': len(profile_raw), 'sha256': sha(profile_raw)},
                    index={'bytes': len(index_raw), 'sha256': sha(index_raw)},
                    changed=changed, unchanged_sources=98, immutable_data_artifacts=data,
                    original_dependency_algorithm=True, original_profile_verify_loaded_false=True,
                    service_API_separate=parent['service_API_separate'], Worker213_rebuild=False,
                    Native10_rebuild=False, strategy_or_data_recomputed=False,
                    Root_or_Windows_actions=False, runtime_GO=False, new_grant=False,
                    files={name: {'bytes': len(raw), 'sha256': sha(raw)}
                           for name, raw in sorted(sources.items())})
    manifest_raw = enc(manifest)
    need(pin(manifest_raw) == EXPECTED['manifest'], 'EXACT_A3_MANIFEST')
    output = {directory + '/' + name: raw for name, raw in sources.items()}
    output.update({'profile.json': profile_raw,
                   str(Path(directory).parent / 'TYPED_IMPLEMENTATION_PINS.json'): index_raw,
                   next(iter(data)): data_raw})
    return output, manifest_raw, profile, original_profile_verifier(sources['research_run_profile.py'])


def _put(root, name, raw):
    path = root / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    need(path.read_bytes() == raw, 'OUTPUT_READBACK:' + name)


def rebuild(root: Path, output: Path):
    root = Path(root).resolve(strict=True)
    output = Path(output).absolute()
    need(output.parent.resolve(strict=True) == output.parent and
         not output.exists() and not output.is_symlink(), 'CREATE_ONLY_OUTPUT')
    need(not output.is_relative_to(root), 'OUTPUT_OUTSIDE_REPOSITORY')
    files, manifest_raw, profile, verify = _plan(root)
    output.mkdir(mode=0o700)  # No overwrite, merge, automatic cleanup or retry.
    for name, raw in files.items():
        _put(output, name, raw)
    _, pins = verify(output, profile, profile['profiles']['control'], loaded=False)
    need(len(pins) == 101, 'ORIGINAL_PROFILE_VERIFY_LOADED_FALSE')
    _put(output, 'SOURCE_BUILD_MANIFEST.json', manifest_raw)
    return json.loads(manifest_raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', type=Path, required=True,
                        help='Absent directory outside repo; existing physical parent required')
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))


if __name__ == '__main__':
    main()
