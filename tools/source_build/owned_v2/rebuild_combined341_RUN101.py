"""Create-only Source reconstruction of frozen RUN341 and Native391; no authority."""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def need(value, reason):
    if not value:
        raise ValueError('combined341_rebuild:' + reason)


def rebuild(root, output):
    root = Path(root).resolve(strict=True)
    output = Path(output).absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists() and
         not output.is_symlink(), 'CREATE_ONLY_OUTPUT')
    need(not output.is_relative_to(root), 'OUTPUT_OUTSIDE_REPOSITORY')
    current = load(root/'tools/validate_combined341_source.py', '_finite_combined341')
    closure = current.forward_map(root)
    helper_path = root/'tools/source_build/owned_v2/rebuild_A3_RUN101.py'
    current.checked(root, str(helper_path.relative_to(root)), dict(bytes=11740,
        sha256='ce2f6acbcdcdf8085f859e79ef60faef7345aefbe77d667ec815068de86c93f9'))
    original = load(helper_path, '_original_A3_algorithm_helpers_only')
    run, native = closure['run'], closure['native']
    sources = {n: current.checked(root, current.runtime_member(n), ref) for n, ref in run['files'].items()}
    for name, raw in sources.items():
        compile(raw, '<Source syntax only:' + name + '>', 'exec', dont_inherit=True)
    need(sum(map(len, sources.values())) == run['source_bytes'] == 2053700, 'SOURCE_TOTAL')
    deps, compact = original.original_algorithm(original.read_exact(root, original.ALGORITHM, original.ALGORITHM_PIN))
    sha = lambda raw: hashlib.sha256(raw).hexdigest()
    index = {'schema': 'typed_private_implementation_pins_integrated_r1', 'members': {
        n[:-3].removesuffix('/__init__').replace('/', '.'): {'bytes': len(b), 'path': 'runtime/' + n,
        'sha256': sha(b)} for n, b in sorted(sources.items()) if n != original.LOADER}}
    index_raw = original.enc(index)
    need(index_raw == closure['bodies']['RUN-index.original.json'], 'EXACT_ORIGINAL_INDEX_ALGORITHM')
    need(sources[original.LOADER].count(sha(index_raw).encode()) == 1, 'ONE_LOADER_INDEX_LITERAL')
    profile = json.loads(closure['bodies']['RUN-profile.original.json'])
    groups = {role: {name: sha(sources[name]) for name in members} for role, members in profile['profiles'].items()}
    dependencies = {name: deps(raw, sources) for name, raw in sorted(sources.items())}
    directory = '11_packages/research_supply/run-source-' + sha(compact({'profiles': groups,
        'dependencies': dependencies})) + '/runtime'
    need(directory == run['source_directory'], 'EXACT_ORIGINAL_CONTENT_ADDRESS')
    derived = copy.deepcopy(profile)
    derived.update(profiles=groups, dependencies=dependencies, source_directory=directory)
    profile_raw = original.enc(derived)
    need(profile_raw == closure['bodies']['RUN-profile.original.json'], 'EXACT_ORIGINAL_PROFILE')
    current.checked(root, 'runtime/api/main.py', run['service_API_separate'])
    data_ref = next(iter(run['immutable_data_artifacts'].values()))
    data = current.checked(root, 'runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json', data_ref)
    native_pins = {name: sha(sources[name]) for name in sorted(native['source_pins'])}
    ndir = '11_packages/research_supply/issuer-source-' + sha(compact(native_pins)) + '/runtime'
    need(ndir == native['source_directory'], 'EXACT_NATIVE_CONTENT_ADDRESS')
    publication = json.loads(closure['bodies']['Native-publication.original.json'])
    need(publication['replacement_source_pins'] == native_pins and publication['source_directory'] == ndir,
         'NATIVE_PUBLICATION_PINS')
    owner = {'schema_version': 'research_consumer_owner_scope_v1', 'entrypoints': {
        '/opt/quant-fabric/' + ndir + '/hermes_deterministic_intake.py': native_pins['hermes_deterministic_intake.py']},
        'import_modules': {}}
    need(original.enc(owner) == closure['bodies']['Native-owners.original.json'], 'EXACT_NATIVE_OWNERS')
    files = {directory + '/' + name: raw for name, raw in sources.items()}
    files.update({ndir + '/' + name: sources[name] for name in native_pins})
    files.update({'RUN/profile.json': profile_raw,
        str(Path(directory).parent/'TYPED_IMPLEMENTATION_PINS.json'): index_raw,
        directory + '/OWNED_V2_STRATEGY_BUILD_FACTS.json': data,
        'RUN/SOURCE_BUILD_MANIFEST.json': closure['bodies']['RUN-build.original.json'],
        'Native/publication.json': closure['bodies']['Native-publication.original.json'],
        'Native/owners.json': closure['bodies']['Native-owners.original.json'],
        'Native/SOURCE_BUILD_MANIFEST.json': closure['bodies']['Native-build.original.json']})
    output.mkdir(mode=0o700)
    for name, raw in files.items():
        original._put(output, name, raw)
    verify = original.original_profile_verifier(sources['research_run_profile.py'])
    _, pins = verify(output, profile, profile['profiles']['control'], loaded=False)
    need(len(pins) == 101, 'ORIGINAL_PROFILE_101_VERIFY')
    return {'Source_only': True, 'RUN_sources': 101, 'Native_sources': 10,
            'RUN': directory, 'Native': ndir, 'output_files': len(files), 'runtime_GO': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))
