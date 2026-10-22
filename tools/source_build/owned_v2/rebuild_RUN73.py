"""Rebuild frozen RUN73/Native10 with five overrides; no production imports."""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import stat

FORWARD = 'evidence/RUN73-source-forward.json'
FORWARD_SHA = '9e025a6518c230790af90886d02e371f1b40bda19927f314500f63739e6a955a'
FORWARD_BYTES = 8344
EXPECTED_CHANGED = {'research_deterministic_grant.py', 'qf_current_eligible_issuer_r8.py',
                    'research_program_controller.py', 'qf_current_eligible_api_entry_r8_r2.py',
                    'qf_typed_migration_r2/loaded.py'}


def need(ok, reason):
    if not ok:
        raise ValueError('RUN73_Source:' + reason)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def checked(root, name, expected):
    rel = PurePosixPath(name)
    need(type(name) is str and not rel.is_absolute() and '\\' not in name and
         all(p not in ('', '.', '..') for p in name.split('/')), 'RELATIVE_MEMBER')
    path = root / name
    before = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(path.resolve(strict=True) == path and stat.S_ISREG(before.st_mode) and
         0 < before.st_size <= 524288, 'PHYSICAL_BOUNDED_SOURCE')
    raw = path.read_bytes()
    need(identity(before) == identity(path.lstat()) and pin(raw) == expected,
         'WHOLE_SOURCE:' + name)
    return raw


def load_helper(root, ref):
    raw = checked(root, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
    spec = importlib.util.spec_from_file_location('_original_Source_algorithms', root / ref['path'])
    helper = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(root / ref['path']), 'exec', dont_inherit=True), helper.__dict__)
    return helper


def make_plan(root):
    """Read only the frozen public Source closure; all business modules stay inert."""
    root = Path(root).resolve(strict=True)
    forward_raw = checked(root, FORWARD, {'bytes': FORWARD_BYTES, 'sha256': FORWARD_SHA})
    need(hashlib.sha256(forward_raw).hexdigest() == FORWARD_SHA, 'FROZEN_FORWARD')
    value = json.loads(forward_raw)
    need(value['schema'] == 'R19_RUN73_five_override_Source_forward_v1' and
         value['Source_only'] is True and value['runtime_GO'] is False and
         value['Root_Windows_Drive_actions'] is False and
         value['Scope_resource_or_cost_ledger_copied'] is False and
         value['real_research_or_consumption_proven'] is False, 'SOURCE_NOT_AUTHORITY')
    refs = value['refs']
    bodies = {label: checked(root, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
              for label, ref in refs.items()}
    profile, build = (json.loads(bodies[n]) for n in ('RUN-profile', 'RUN-build'))
    need(build['source_files'] == value['source_count'] == 101 and
         build['source_bytes'] == value['source_bytes'] == 2091030 and
         build['source_directory'] == value['source_directory'] == profile['source_directory'] and
         build['roles'] == value['roles'] == {'control': 35, 'material': 32, 'result': 34},
         'FROZEN101_ROLES_DIRECTORY')
    merged = {name: sha for role in profile['profiles'].values() for name, sha in role.items()}
    need(set(merged) == set(build['files']) and len(merged) == 101 and
         set(value['overrides']) == EXPECTED_CHANGED, 'CLOSED101_AND_FIVE_OVERRIDES')
    sources = {}
    required = {FORWARD, value['original_helper']['path']}
    required.update(ref['path'] for ref in refs.values())
    for name, expected in build['files'].items():
        need(expected['sha256'] == merged[name], 'PROFILE_SOURCE_JOIN')
        override = value['overrides'].get(name)
        member = override['path'] if override else 'runtime/hub/' + name
        if override:
            need(override['current'] == expected and override['before']['path'] == 'runtime/hub/' + name,
                 'EXACT_OVERRIDE_JOIN')
            checked(root, override['before']['path'],
                    {k: override['before'][k] for k in ('bytes', 'sha256')})
            required.add(override['before']['path'])
        sources[name] = checked(root, member, expected)
        required.add(member)
        compile(sources[name], '<inert Source syntax:' + name + '>', 'exec', dont_inherit=True)
    need(sum(map(len, sources.values())) == 2091030, 'SOURCE_TOTAL')
    helper = load_helper(root, value['original_helper'])
    required.add(helper.ALGORITHM)
    deps, compact = helper.original_algorithm(helper.read_exact(root, helper.ALGORITHM, helper.ALGORITHM_PIN))
    dependencies = {n: deps(raw, sources) for n, raw in sorted(sources.items())}
    groups = {role: {n: hashlib.sha256(sources[n]).hexdigest() for n in members}
              for role, members in profile['profiles'].items()}
    index = {'schema': 'typed_private_implementation_pins_integrated_r1', 'members': {
        n[:-3].removesuffix('/__init__').replace('/', '.'): {
            'bytes': len(raw), 'path': 'runtime/' + n, 'sha256': hashlib.sha256(raw).hexdigest()}
        for n, raw in sorted(sources.items()) if n != helper.LOADER}}
    index_raw = helper.enc(index)
    need(index_raw == bodies['RUN-index'] and pin(index_raw) == build['index'], 'ORIGINAL_INDEX_EXACT')
    need(sources[helper.LOADER].count(hashlib.sha256(index_raw).hexdigest().encode()) == 1,
         'ORIGINAL_LOADER_INDEX_PIN')
    directory = '11_packages/research_supply/run-source-' + hashlib.sha256(
        compact({'profiles': groups, 'dependencies': dependencies})).hexdigest() + '/runtime'
    derived = copy.deepcopy(profile)
    derived.update(profiles=groups, dependencies=dependencies, source_directory=directory)
    need(directory == profile['source_directory'] and helper.enc(derived) == bodies['RUN-profile'] and
         pin(bodies['RUN-profile']) == build['profile'], 'ORIGINAL_PROFILE_CONTENT_ADDRESS')
    api_ref, data_ref = value['API'], value['data']
    checked(root, api_ref['path'], {k: api_ref[k] for k in ('bytes', 'sha256')})
    data = checked(root, data_ref['path'], {k: data_ref[k] for k in ('bytes', 'sha256')})
    required.update((api_ref['path'], data_ref['path']))
    native = json.loads(bodies['Native-publication'])
    native_pins = native['replacement_source_pins']
    need(len(native_pins) == 10 and all(merged.get(n) == sha for n, sha in native_pins.items()),
         'NATIVE10_SAME_SOURCE_NO_DUPLICATE_INPUTS')
    native_dir = '11_packages/research_supply/issuer-source-' + hashlib.sha256(compact(native_pins)).hexdigest() + '/runtime'
    need(native['source_directory'] == native_dir, 'NATIVE10_CONTENT_ADDRESS')
    native_owner = {'schema_version': 'research_consumer_owner_scope_v1', 'entrypoints': {
        '/opt/quant-fabric/' + native_dir + '/hermes_deterministic_intake.py': native_pins['hermes_deterministic_intake.py']},
        'import_modules': {}}
    need(helper.enc(native_owner) == bodies['Native-owners'], 'NATIVE10_OWNER_EXACT')
    owner = json.loads(bodies['R7-owner'])
    r7_path = '04_reports/r19-owned-governed-thin-bridge-source-r7/observer_owned_governed_entry.py'
    need(owner['entrypoints'] == {'/opt/quant-fabric/' + r7_path: pin(bodies['R7-entry'])['sha256']} and
         owner['import_modules'] == {'main': {'path': '/opt/quant-fabric/06_services/cloud-hub-api/main.py',
                                             'sha256': api_ref['sha256']}}, 'R7_OWNER_SOURCE_JOIN')
    files = {directory + '/' + n: raw for n, raw in sources.items()}
    files.update({native_dir + '/' + n: sources[n] for n in native_pins})
    files.update({directory + '/OWNED_V2_STRATEGY_BUILD_FACTS.json': data,
                  directory.removesuffix('/runtime') + '/profile.json': bodies['RUN-profile'],
                  directory.removesuffix('/runtime') + '/TYPED_IMPLEMENTATION_PINS.json': index_raw,
                  'profile.json': bodies['RUN-profile'],
                  'SOURCE_BUILD_MANIFEST.json': bodies['RUN-build'],
                  '04_reports/r19-native10-held-claim-source-r1/publication.json': bodies['Native-publication'],
                  '04_reports/r19-native10-held-claim-source-r1/owners.json': bodies['Native-owners'],
                  r7_path: bodies['R7-entry'],
                  str(PurePosixPath(r7_path).parent / 'RUN-owner-scope.json'): bodies['R7-owner']})
    summary = {'schema': 'RUN73_create_only_Source_reconstruction_v1', 'source_count': 101,
               'same_Git_sources': 96, 'override_sources': 5, 'source_bytes': 2091030,
               'source_directory': directory, 'Native_source_directory': native_dir,
               'profile': pin(bodies['RUN-profile']), 'index': pin(index_raw),
               'files': len(files), 'runtime_GO': False, 'new_grant': False,
               'Root_Windows_or_business_actions': False}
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
    need(len(pins) == 101, 'ORIGINAL_PROFILE_LOADED_FALSE')
    summary = dict(plan['summary'], original_profile_verify_loaded_false=True)
    plan['helper']._put(output, 'RUN73_RECONSTRUCTION_RECEIPT.json', plan['helper'].enc(summary))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))
