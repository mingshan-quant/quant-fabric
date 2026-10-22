"""Additive frozen RUN102-R25 Source reconstruction; no runtime or issuer entry."""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import stat

FORWARD = 'evidence/R25-RUN102-source-forward.json'
FORWARD_PIN = {'bytes': 8593, 'sha256': '1b932931b4f52df1592e12fa710d7352a0d39bb915f8fe8bbaeed37b4df18784'}
DELTAS = {'research_deterministic_grant.py', 'qf_current_eligible_issuer_r8.py',
          'research_program_controller.py', 'safe_task_ingestion.py',
          'qf_current_eligible_api_entry_r8_r2.py', 'qf_typed_migration_r2/loaded.py',
          'research_expired_unemitted.py'}


def need(ok, reason):
    if not ok:
        raise ValueError('R25_Source:' + reason)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def checked(root, name, expected):
    rel = PurePosixPath(name)
    need(type(name) is str and not rel.is_absolute() and '\\' not in name and
         all(p not in ('', '.', '..') for p in name.split('/')), 'RELATIVE_MEMBER')
    path = root / name
    before = path.lstat()
    ident = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(path.resolve(strict=True) == path and stat.S_ISREG(before.st_mode) and
         0 < before.st_size <= 524288, 'PHYSICAL_BOUNDED_SOURCE')
    raw = path.read_bytes()
    need(ident(before) == ident(path.lstat()) and pin(raw) == expected, 'WHOLE_SOURCE:' + name)
    return raw


def make_plan(root):
    root = Path(root).resolve(strict=True)
    value = json.loads(checked(root, FORWARD, FORWARD_PIN))
    need(value['schema'] == 'R25_RUN102_seven_delta_Source_forward_v1' and
         value['Source_only'] is True and value['runtime_GO'] is False and
         value['new_grant'] is False and value['production_or_Windows_actions'] is False and
         value['Task_Scope_or_ledger_copied'] is False, 'SOURCE_NOT_AUTHORITY')
    ref = value['base73_builder']
    raw = checked(root, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
    spec = importlib.util.spec_from_file_location('_R25_frozen_RUN73_Source_builder', root / ref['path'])
    old = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(root / ref['path']), 'exec', dont_inherit=True), old.__dict__)
    baseline = old.make_plan(root)
    need(baseline['summary']['source_count'] == 101, 'FROZEN101_BASE')
    refs = value['refs']
    bodies = {label: checked(root, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
              for label, ref in refs.items() if 'path' in ref}
    build, profile, native = (json.loads(bodies[n]) for n in ('RUN-build', 'RUN-profile', 'Native-publication'))
    merged = {n: h for role in profile['profiles'].values() for n, h in role.items()}
    need(len(merged) == build['source_files'] == value['source_count'] == 102 and
         build['source_bytes'] == value['source_bytes'] == 2144769 and
         build['roles'] == value['roles'] == {'control': 36, 'material': 32, 'result': 34} and
         set(merged) == set(build['files']) and set(value['deltas']) == DELTAS, 'CLOSED102_SEVEN_DELTA')
    sources = dict(baseline['sources'])
    required = set(baseline['required_paths']) | {FORWARD, value['base73_builder']['path']}
    required.update(ref['path'] for ref in refs.values() if 'path' in ref)
    for name, row in value['deltas'].items():
        previous = pin(sources[name])['sha256'] if name in sources else None
        need(previous == row['previous_RUN73_sha256'] and
             row['current'] == build['files'][name], 'ORIGINAL_BASE_DELTA_JOIN')
        sources[name] = checked(root, row['path'], row['current'])
        required.add(row['path'])
    need(set(sources) == set(merged) and sum(map(len, sources.values())) == 2144769,
         'EXACT102_SOURCE_TOTAL')
    need(sum(pin(raw)['sha256'] == pin(baseline['sources'][n])['sha256']
             for n, raw in sources.items() if n in baseline['sources']) == 95, 'REUSE95_REPLACE6_ADD1')
    for name, raw in sources.items():
        need(pin(raw) == build['files'][name] and pin(raw)['sha256'] == merged[name], 'SOURCE_PROFILE_JOIN')
        compile(raw, '<inert R25 Source:' + name + '>', 'exec', dont_inherit=True)
    helper = baseline['helper']
    deps, compact = helper.original_algorithm(helper.read_exact(root, helper.ALGORITHM, helper.ALGORITHM_PIN))
    dependencies = {n: deps(raw, sources) for n, raw in sorted(sources.items())}
    groups = {role: {n: pin(sources[n])['sha256'] for n in members}
              for role, members in profile['profiles'].items()}
    index = {'schema': 'typed_private_implementation_pins_integrated_r1', 'members': {
        n[:-3].removesuffix('/__init__').replace('/', '.'): {
            'bytes': len(raw), 'path': 'runtime/' + n, 'sha256': pin(raw)['sha256']}
        for n, raw in sorted(sources.items()) if n != helper.LOADER}}
    index_raw = helper.enc(index)
    need(index_raw == bodies['RUN-index'] and pin(index_raw) == build['index'], 'ORIGINAL_INDEX_EXACT')
    need(sources[helper.LOADER].count(pin(index_raw)['sha256'].encode()) == 1, 'LOADER_INDEX_PIN')
    directory = '11_packages/research_supply/run-source-' + hashlib.sha256(
        compact({'profiles': groups, 'dependencies': dependencies})).hexdigest() + '/runtime'
    derived = copy.deepcopy(profile)
    derived.update(profiles=groups, dependencies=dependencies, source_directory=directory)
    need(directory == value['source_directory'] == build['source_directory'] and
         helper.enc(derived) == bodies['RUN-profile'] and pin(bodies['RUN-profile']) == build['profile'],
         'ORIGINAL_PROFILE_AND_CONTENT_ADDRESS')
    native_pins = native['replacement_source_pins']
    old_native = json.loads(checked(root, baseline['forward']['refs']['Native-publication']['path'],
        {k: baseline['forward']['refs']['Native-publication'][k] for k in ('bytes', 'sha256')}))
    need(len(native_pins) == 10 and all(merged.get(n) == h for n, h in native_pins.items()) and
         set(native_pins) == set(old_native['replacement_source_pins']) and
         {n for n, h in native_pins.items() if h != old_native['replacement_source_pins'][n]} ==
         {'research_deterministic_grant.py'}, 'NATIVE10_ONE_G_REUSE9')
    native_dir = '11_packages/research_supply/issuer-source-' + hashlib.sha256(compact(native_pins)).hexdigest() + '/runtime'
    need(native_dir == native['source_directory'], 'NATIVE_CONTENT_ADDRESS')
    native_owner = {'schema_version': 'research_consumer_owner_scope_v1', 'entrypoints': {
        '/opt/quant-fabric/' + native_dir + '/hermes_deterministic_intake.py': native_pins['hermes_deterministic_intake.py']},
        'import_modules': {}}
    need(helper.enc(native_owner) == bodies['Native-owners'], 'NATIVE_OWNER_EXACT')
    nbuild = json.loads(bodies['Native-build'])
    need(nbuild['source_files'] == 10 and nbuild['source_directory'] == native_dir and
         pin(bodies['Native-publication']) == nbuild['publication'] and
         pin(bodies['Native-owners']) == nbuild['owners'], 'NATIVE_BUILD_JOIN')
    thin_owner = json.loads(bodies['thin-owner'])
    thin = '04_reports/r19-held-claim-owned-governed-thin-run102-r25/observer_owned_governed_entry.py'
    need(thin_owner['entrypoints'] == {'/opt/quant-fabric/' + thin: pin(bodies['thin-entry'])['sha256']} and
         thin_owner['import_modules'] == {'main': {'path': '/opt/quant-fabric/06_services/cloud-hub-api/main.py',
         'sha256': value['Root_API_unmodified']}}, 'THIN_OWNER_EXACT')
    data_name = 'OWNED_V2_STRATEGY_BUILD_FACTS.json'
    data = baseline['files'][baseline['summary']['source_directory'] + '/' + data_name]
    files = {directory + '/' + n: raw for n, raw in sources.items()}
    files.update({native_dir + '/' + n: sources[n] for n in native_pins})
    files.update({directory + '/' + data_name: data,
        directory.removesuffix('/runtime') + '/profile.json': bodies['RUN-profile'],
        directory.removesuffix('/runtime') + '/TYPED_IMPLEMENTATION_PINS.json': index_raw,
        'profile.json': bodies['RUN-profile'], 'SOURCE_BUILD_MANIFEST.json': bodies['RUN-build'],
        '04_reports/r19-held-claim-R25-Native10-g93732-source-r1/publication.json': bodies['Native-publication'],
        '04_reports/r19-held-claim-R25-Native10-g93732-source-r1/owners.json': bodies['Native-owners'],
        '04_reports/r19-held-claim-R25-Native10-g93732-source-r1/SOURCE_BUILD_MANIFEST.json': bodies['Native-build'],
        thin: bodies['thin-entry'], str(PurePosixPath(thin).parent / 'RUN-owner-scope.json'): bodies['thin-owner']})
    summary = {'schema': 'R25_create_only_Source_reconstruction_v1', 'source_count': 102,
        'same_RUN73_sources': 95, 'replacements': 6, 'new_helpers': 1, 'source_bytes': 2144769,
        'source_directory': directory, 'Native_source_directory': native_dir,
        'profile': pin(bodies['RUN-profile']), 'index': pin(index_raw), 'files': len(files),
        'runtime_GO': False, 'new_grant': False, 'production_or_Windows_actions': False}
    return {'files': files, 'summary': summary, 'profile': profile, 'helper': helper,
            'sources': sources, 'required_paths': sorted(required), 'forward': value}


def rebuild(root, output):
    root = Path(root).resolve(strict=True)
    output = Path(output).absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists() and
         not output.is_symlink() and not output.is_relative_to(root), 'CREATE_ONLY_EXTERNAL_OUTPUT')
    plan = make_plan(root)
    output.mkdir(mode=0o700)
    for name, raw in plan['files'].items():
        plan['helper']._put(output, name, raw)
    verify = plan['helper'].original_profile_verifier(plan['sources']['research_run_profile.py'])
    _, pins = verify(output, plan['profile'], plan['profile']['profiles']['control'], loaded=False)
    need(len(pins) == 102, 'ORIGINAL_PROFILE_LOADED_FALSE_102')
    summary = dict(plan['summary'], original_profile_verify_loaded_false=True)
    plan['helper']._put(output, 'R25_RECONSTRUCTION_RECEIPT.json', plan['helper'].enc(summary))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))
