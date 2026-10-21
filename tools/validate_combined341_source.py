"""Closed forward Source map; no production imports or authority claims."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat

FORWARD = 'evidence/root101-owned-v2-combined341-source-forward.json'
FORWARD_SHA = '7749bd1f611d0db950e3c6187b2426a71a2462616edb1060f5fcedadb6ddbb92'
EXPECTED_ROOT = {
    'deterministic_preengine_snapshot.py', 'deterministic_snapshot_query.py',
    'qf_current_eligible_issuer_r8.py', 'qf_current_reader_binding_r8_r2.py',
    'qf_current_reader_r8_r2.py', 'qf_typed_migration_r2/loaded.py',
    'research_deterministic_grant.py',
}
BUILDER = 'tools/source_build/owned_v2/build_original_threeleaf_subject_R2.h_recovery.Source.py'
EXTRA = {'runtime/hub/self_operating_daemon.py',
         'tools/root_ops/original_daemon/Root_original_daemon_controlled_adoption.Source.py'}
HISTORICAL_CURRENT_MEMBERS = {
    'research_deterministic_grant.py', 'qf_current_eligible_issuer_r8.py',
    'qf_typed_migration_r2/loaded.py',
}


def runtime_member(name):
    """RUN341 remains frozen when a later Source layer owns canonical paths."""
    prefix = ('tools/source_build/owned_v2/historical/combined341/'
              if name in HISTORICAL_CURRENT_MEMBERS else 'runtime/hub/')
    return prefix + name


def need(ok, reason):
    if not ok:
        raise ValueError('combined341_Source:' + reason)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def checked(root, name, expected=None):
    rel = PurePosixPath(name)
    need(type(name) is str and not rel.is_absolute() and '\\' not in name and
         all(p not in ('', '.', '..') for p in name.split('/')), 'RELATIVE_PATH')
    path = Path(root).joinpath(*rel.parts)
    need(path.resolve(strict=True) == path, 'PHYSICAL_SOURCE')
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= 524288, 'SOURCE_BOUND')
    raw = path.read_bytes()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(identity(before) == identity(path.stat()), 'STABLE_SOURCE')
    need(expected is None or pin(raw) == expected, 'WHOLE_SOURCE')
    raw.decode('utf-8')
    return raw


def forward_map(root):
    root = Path(root).resolve(strict=True)
    raw = checked(root, FORWARD)
    need(hashlib.sha256(raw).hexdigest() == FORWARD_SHA, 'FROZEN_FORWARD')
    value = json.loads(raw)
    need(value['schema'] == 'R19_combined341_ReaderR2_g354a_Source_forward_v1' and
         value['Source_only'] is True and value['runtime_GO'] is False and
         value['old_history_modified'] is False and value['Root_Source_count'] == 101 and
         value['changed_Root_vs_A3'] == 7 and value['unchanged_Root_vs_A3'] == 94 and
         value['Native10_deduplicated_current_sources'] == 10 and
         all(value[k] is False for k in ('Worker213_changed', 'API_changed',
             'strategy_or_market_or_costfacts_recomputed')), 'SOURCE_SCOPE')
    parent = value['parent_A3_forward']
    need(set(parent) == {'path', 'bytes', 'sha256'} and
         parent['path'] == 'evidence/root101-owned-v2-A3-source-forward.json', 'PARENT_A3')
    a3 = json.loads(checked(root, parent['path'], {k: parent[k] for k in ('bytes', 'sha256')}))
    prior = json.loads(checked(root, a3['refs']['root_build']['path'],
        {k: a3['refs']['root_build'][k] for k in ('bytes', 'sha256')}))
    refs = value['refs']
    need(len(refs) == 17 and len({v['path'] for v in refs.values()}) == 17, 'CLOSED_REFS')
    bodies = {}
    for label, ref in refs.items():
        need(set(ref) == {'path', 'bytes', 'sha256'}, 'REF_SHAPE')
        bodies[label] = checked(root, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
    run = json.loads(bodies['RUN-build.original.json'])
    native = json.loads(bodies['Native-build.original.json'])
    need(set(run['files']) == set(prior['files']) and len(run['files']) == 101 and
         run['roles'] == prior['roles'] == {'control': 35, 'material': 32, 'result': 34} and
         run['service_API_separate'] == prior['service_API_separate'] and
         list(run['immutable_data_artifacts'].values()) == list(prior['immutable_data_artifacts'].values()) and
         run['runtime_GO'] is False and run['new_grant'] is False, 'SAME101_BOUNDARIES')
    changed = {name for name in run['files'] if run['files'][name] != prior['files'][name]}
    need(changed == EXPECTED_ROOT, 'EXACT7_SOURCE_DIFFERENCES')
    rows = value['programs']
    need(len(rows) == 8 and {r['target'] for r in rows} ==
         {'runtime/hub/' + n for n in EXPECTED_ROOT} | {BUILDER}, 'CLOSED8_PROGRAMS')
    overrides = {}
    for row in rows:
        need(set(row) == {'target', 'parent', 'current'}, 'PROGRAM_SHAPE')
        target = row['target']
        if target == BUILDER:
            need(row['parent'] is None and row['current'] == dict(bytes=34985,
                 sha256='f66ac070f4bcd16dcb803d60bd5617e55a5aa03ce4b6102fa99e30659af77b53'), 'NEW_BUILDER_OLD_RETAINED')
        else:
            name = target.removeprefix('runtime/hub/')
            need(row['parent'] == prior['files'][name] and row['current'] == run['files'][name],
                 'PARENT_AND_NEW_WHOLE')
            overrides[target] = dict(target=target, **row['current'])
        source_path = (runtime_member(target.removeprefix('runtime/hub/'))
                       if target.startswith('runtime/hub/') else target)
        body = checked(root, source_path, row['current'])
        compile(body, '<frozen Source:' + target + '>', 'exec', dont_inherit=True)
    for label, field in (('RUN-profile.original.json', 'profile'), ('RUN-index.original.json', 'index')):
        need(pin(bodies[label]) == run[field], 'PROFILE_INDEX_JOIN')
    need(run['source_directory'] == value['new_RUN_directory'] and native['source_directory'] ==
         value['new_Native_directory'] and native['source_files'] == 10 and len(native['source_file_records']) == 10,
         'EXACT_RUN_NATIVE_ADDRESSES')
    for name, ref in native['source_file_records'].items():
        need(ref == run['files'][name] and ref['sha256'] == native['source_pins'][name], 'NATIVE10_SAME_SOURCE')
    for label, field in (('Native-publication.original.json', 'publication'), ('Native-owners.original.json', 'owners')):
        need(pin(bodies[label]) == native[field], 'NATIVE_PUBLICATION_OWNER_JOIN')
    operational = value['operational_Source']
    need(len(operational) == 2 and {r['target'] for r in operational} == EXTRA, 'CLOSED_OPERATOR_HOOK')
    extra = []
    for row in operational:
        # R10 remains an immutable historical Source receipt; R12 owns the current canonical hook.
        source_path = ('tools/root_ops/original_daemon/historical/R10_hook_unadopted.Source.py'
                       if row['target'] == 'runtime/hub/self_operating_daemon.py' else row['target'])
        body = checked(root, source_path, row['current'])
        compile(body, '<historical operational Source>', 'exec', dont_inherit=True)
        extra.append(dict(target=row['target'], **row['current']))
    p1 = json.loads(bodies['hook-independent-P1.original.json'])
    need(p1['decision'] == 'LIMITED_SOURCE_PASS_FOR_FIXED_ACTUAL_R10_CONTROLLED_ADOPTION' and
         p1['daemon']['sha256'] == next(r['current']['sha256'] for r in operational
             if r['target'] == 'runtime/hub/self_operating_daemon.py'), 'HOOK_SOURCE_P1_NOT_RUNTIME')
    return dict(overrides=overrides, extra=extra, run=run, native=native,
                refs=refs, bodies=bodies, value=value)


if __name__ == '__main__':
    result = forward_map(Path(__file__).resolve().parents[1])
    print(json.dumps(dict(Source_only=True, changed=7, reused=94, native_deduplicated=10,
                         operational_Source=2, runtime_GO=False), sort_keys=True))
