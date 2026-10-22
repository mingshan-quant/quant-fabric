"""Exact actual192 + frozen Cicero R5 assembly. Offline, create-only, no publish."""
import argparse
import ast
from copy import deepcopy
from datetime import datetime, timezone
import difflib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import types
import zipfile
from prepare_baseline import HERE, RUN, SNAPSHOT, SOURCE, PINS, verify, need, read, sha, encode
import publication_definition as publication

VERSION = '1.1.23.193'
SCOPE = publication.SCOPE
R5 = RUN / 'resource-native-first-init-plan-r1/forward-r5'
R5_SHA = '8dc55d62ff816efbc4be626bf3f778b6b23601358ca4f5ef2fe9c783a200d4fb'
MAP_SHA = 'a0fa32c3b4b749cecf2c8f61dde9f70e241065518df9f4ac4038c399e8162186'
R5R2 = RUN / 'resource-native-first-init-plan-r1/forward-r5-r2'
R5R2_SHA = '1ef63f4a160f605a997df80975e85b185968aa14b6a0065e9ec0ecee54c6da1a'
R5R2_MAP_SHA = '487e20bb6c6fecab0ca83c69baff6bbf86cd593676e3f63f1e93dbf39b6961ce'
BUILD_INPUT_STATE = 'FIXED_R5_R2_SELECTED'
PACKAGE = 'local-worker-client_windows_v' + VERSION + '.zip'
META = PACKAGE.replace('.zip', '_manifest.json')
ROOT = HERE / 'release193'
PUB = HERE / 'publication193'
VERDICT = 'QUALIFIED_WORKER193_ACTUAL192_HOST_FORWARD_SOURCE_PUBLICATION_NOT_DISPATCH'
semantic = lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
DENIALS = []


def audit(event, args):
    if event.startswith(('socket.', 'subprocess.', 'ctypes.')) or event in (
            'os.system', 'os.exec', 'os.posix_spawn', 'os.fork', 'sqlite3.connect'):
        DENIALS.append(event)
        raise RuntimeError('offline_assembly_forbidden:' + event)
    if event == 'open':
        path, mode, flags = args
        write = isinstance(mode, str) and any(c in mode for c in 'wax+')
        write = write or isinstance(flags, int) and bool(flags & (
            os.O_CREAT | os.O_TRUNC | os.O_APPEND | os.O_WRONLY | os.O_RDWR))
        if write and not isinstance(path, int):
            need(Path(path).absolute().is_relative_to(HERE), 'own193_write_root_only')


def create(path, raw):
    need(path.absolute().is_relative_to(HERE), 'own193_write_root_only')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw)


def safe(name):
    p = PurePosixPath(name)
    need(str(p) == name and not p.is_absolute() and '..' not in p.parts
         and '\\' not in name and ':' not in name and bool(p.parts), 'plain_member')
    return name


def segment(raw, node):
    first = min([node.lineno] + [x.lineno for x in getattr(node, 'decorator_list', [])])
    return b''.join(raw.splitlines(keepends=True)[first - 1:node.end_lineno])


def functions(raw, klass=None):
    body = ast.parse(raw).body
    if klass:
        body = next(n for n in body if isinstance(n, ast.ClassDef) and n.name == klass).body
    return {n.name: n for n in body if isinstance(n, ast.FunctionDef)}


def literal(raw, name, value):
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    need(len(nodes) == 1, 'one_literal:' + name)
    old = segment(raw, nodes[0])
    need(raw.count(old) == 1, 'one_literal_segment:' + name)
    return raw.replace(old, (name + '=' + repr(value) + '\n').encode(), 1)


def fixed_inputs():
    verify()
    raw = read(R5 / 'MANIFEST.json', R5_SHA)
    rows = json.loads(raw)['files']
    need(len(rows) == 22 and len({r['path'].casefold() for r in rows}) == 22, 'R5_exact22')
    selected = {}
    for row in rows:
        name = safe(row['path'])
        data = read(R5 / name, row['sha256'])
        need(len(data) == row['bytes'], 'R5_member_size')
        selected[name] = data
    need(sha(selected['INPUT_MAP.json']) == MAP_SHA, 'R5_fixed_map')
    selected['MANIFEST.json'] = raw
    overlay_manifest = read(R5R2 / 'MANIFEST.json', R5R2_SHA)
    overlay_rows = json.loads(overlay_manifest)['files']
    need(len(overlay_rows) == 14 and len({r['path'].casefold() for r in overlay_rows}) == 14, 'R5R2_exact14')
    overlay = {}
    for row in overlay_rows:
        name = safe(row['path'])
        data = read(R5R2 / name, row['sha256'])
        need(len(data) == row['bytes'], 'R5R2_member_size')
        overlay[name] = data
    need(sha(overlay['INPUT_MAP.json']) == R5R2_MAP_SHA, 'R5R2_fixed_map')
    need(overlay['inputs/FORWARD_R5_MANIFEST.json'] == raw, 'R5R2_exact_R5_parent')
    overlay['MANIFEST.json'] = overlay_manifest
    meta = json.loads(read(SNAPSHOT / 'local-worker-client_windows_v1.1.23.192_manifest.json', PINS['manifest']))
    actual = {r['path']: read(SOURCE / safe(r['path']), r['sha256']) for r in meta['files']}
    return selected, meta, actual, overlay


def apply(actual, fixed, overlay):
    mapping = json.loads(fixed['INPUT_MAP.json'])
    need(mapping['original192_Worker_SHA'] == PINS['worker'], 'exact192_wire_base')
    out = dict(actual)
    seen = set()
    inverse = {}
    added = []
    for row in mapping['files']:
        name = safe(row['package_relative_path'])
        need(name not in seen, 'unique_delta_member')
        seen.add(name)
        data = fixed[row['input']]
        need(len(data) == row['bytes'] and sha(data) == row['sha256'], 'exact_mapped_bytes')
        operation = row['operation']
        if operation == 'ADD':
            need(name not in actual and row['preimage_sha256'] is None, 'new_member_only')
            added.append(name)
            out[name] = data
        elif operation in ('REPLACE', 'RETAIN_EXACT'):
            need(name in actual and sha(actual[name]) == row['preimage_sha256'], 'exact192_preimage')
            if operation == 'RETAIN_EXACT':
                need(actual[name] == data, 'retained_original_changed')
            else:
                inverse[name] = actual[name]
                out[name] = data
        else:
            raise ValueError('unknown_delta_operation')
    need(seen == {'qf_host_handoff.py', 'qf_host_handoff_readonly_7953.py',
                 'HOST_7953_FRAME_PINS.json', 'qf_system_executable_custody.py',
                 'qf_d_config_origin.py'}, 'exact_fixed_input_map_members')
    overlay_map = json.loads(overlay['INPUT_MAP.json'])
    need(overlay_map['base_manifest_sha256'] == R5_SHA and overlay_map['preserve_other_R5_inputs'] is True
         and len(overlay_map['files']) == 1, 'R5R2_one_fixed_overlay')
    row = overlay_map['files'][0]
    need(row['operation'] == 'REPLACE' and row['package_relative_path'] == 'qf_host_handoff_readonly_7953.py'
         and row['input'] == 'candidate/qf_host_handoff_readonly_7953.py', 'R5R2_only_diagnostic')
    name = row['package_relative_path']
    need(sha(out[name]) == row['preimage_sha256'], 'R5R2_exact_R5_preimage')
    data = overlay[row['input']]
    need(sha(data) == row['sha256'] and len(data) == row['bytes'], 'R5R2_exact_diagnostic_bytes')
    out[name] = data
    module = types.ModuleType('fixed_pure_R5_route_composer')
    exec(compile(fixed['wire_readonly_7953.py'], '<fixed_R5_wire>', 'exec', dont_inherit=True), vars(module))
    wired = module.compose(actual['local_worker_client.py'], PINS['worker'])
    versions = [n for n in ast.parse(wired).body if isinstance(n, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == 'VERSION' for t in n.targets)]
    need(len(versions) == 1 and ast.literal_eval(versions[0].value) == '1.1.23.192', 'actual192_VERSION')
    old = segment(wired, versions[0])
    new = old.replace(b'1.1.23.192', VERSION.encode())
    need(old != new and wired.count(old) == 1, 'single193_VERSION')
    out['local_worker_client.py'] = wired.replace(old, new, 1)
    inverse['local_worker_client.py'] = actual['local_worker_client.py']
    restored = dict(out)
    for name in added:
        del restored[name]
    restored.update(inverse)
    need(restored == actual, 'complete_actual192_inverse')
    need(len(out) == 297 and len({n.casefold() for n in out}) == 297, 'full297')
    for name, data in out.items():
        if name.endswith('.py'):
            compile(data, name, 'exec', dont_inherit=True)
    return out, inverse, added


def package(files, stamp):
    dt = datetime.fromisoformat(stamp['generated_utc'].replace('Z', '+00:00'))
    date = (dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second - dt.second % 2)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(safe(name), date)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def publisher_source():
    tree = publication.definition_tree()
    values = {'HUB': str(publication.HUB_STAGE), 'SCOPE': SCOPE, 'VERSION': VERSION, 'VERDICT': VERDICT}
    seen = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in values:
                node.value = ast.Call(func=ast.Name(id='Path', ctx=ast.Load()), args=[ast.Constant(values[name])], keywords=[]) if name == 'HUB' else ast.Constant(values[name])
                seen.add(name)
    need(seen == set(values), 'publisher_top_level_literal_contract')
    extra = {'fixed192_original169_transaction': 'fixed193_original169_transaction'}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in extra:
            node.value = extra[node.value]
    ast.fix_missing_locations(tree)
    return (ast.unparse(tree) + '\n').encode()


def compose():
    need(BUILD_INPUT_STATE == 'FIXED_R5_R2_SELECTED', 'R5_SOURCE_NO_GO_WAIT_FIXED_R5_R2_NO_BUILD_OR_FREEZE')
    stamp = json.loads(read(HERE / 'BUILD_STAMP_193.json'))
    fixed, oldmeta, actual, overlay = fixed_inputs()
    files, inverse, added = apply(actual, fixed, overlay)
    blob = package(files, stamp)
    delta = [dict(path=n, action='ADD' if n not in actual else 'REPLACE',
                  original_sha256=sha(actual[n]) if n in actual else None,
                  sha256=sha(data), bytes=len(data)) for n, data in sorted(files.items()) if actual.get(n) != data]
    meta = deepcopy(oldmeta)
    meta.update(worker_version='V' + VERSION, current_worker_version='V' + VERSION,
                manifest_id='local-worker-client_windows_v1_V' + VERSION,
                download_url=oldmeta['download_url'].rsplit('/', 1)[0] + '/' + PACKAGE,
                generated_at=stamp['generated_utc'], package_hash=sha(blob), zip_sha256=sha(blob),
                package_size_bytes=len(blob), source_hash=sha(files['local_worker_client.py']),
                files=[dict(path=n, size_bytes=len(data), sha256=sha(data)) for n, data in sorted(files.items())])
    for key in ('package_name', 'package_filename'):
        if key in meta:
            meta[key] = PACKAGE
    meta['worker193_actual192_Host_forward_r1'] = dict(
        scope=SCOPE, actual192_release_identity_sha256=PINS['release'],
        actual192_raw_manifest_sha256=PINS['manifest'], Cicero_R5_manifest_sha256=R5_SHA,
        Cicero_R5_input_map_sha256=MAP_SHA, Cicero_R5_R2_manifest_sha256=R5R2_SHA,
        Cicero_R5_R2_input_map_sha256=R5R2_MAP_SHA, install_delta=delta,
        readonly_selector='worker_host_handoff_readonly_7953_v1',
        preserved_Cloud_commit='771bbd6c41a623127bd94531934aafdb5dce6a54',
        namespace_and_loaded_checker_unchanged=True, no_new_authority=True,
        assembled_source_only=True, independent_review='PENDING_NONAUTHOR',
        native_or_IO_or_head_or_grant_proven=False, published=False)
    rawmeta = encode(meta)
    prior = dict(worker_version='1.1.23.192', package_sha256=PINS['package'],
                 manifest_sha256=PINS['manifest'], manifest_identity_hash=PINS['semantic'], source_hash=PINS['worker'])
    oldident = json.loads(read(SNAPSHOT / 'RELEASE_IDENTITY.json', PINS['release']))
    ident = dict(schema='actual192_minimal_forward193_release_identity_r1', worker_version=VERSION,
                 scope=SCOPE, source_hash=sha(files['local_worker_client.py']), package_sha256=sha(blob),
                 manifest_sha256=sha(rawmeta), manifest_identity_hash=sha(semantic(meta)),
                 package_name=PACKAGE, manifest_name=META, package_bytes=len(blob),
                 manifest_bytes=len(rawmeta), members=len(files), actual192_preimage=prior,
                 actual192_release_identity_sha256=PINS['release'], Cicero_R5_manifest_sha256=R5_SHA,
                 Cicero_R5_R2_manifest_sha256=R5R2_SHA,
                 resource_R2_SOURCE_GO_sha256=oldident['resource_R2_SOURCE_GO_sha256'],
                 private_index_sha256=oldident['private_index_sha256'],
                 private_index_members=oldident['private_index_members'],
                 loaded_checker_sha256=oldident['loaded_checker_sha256'], source_only=True,
                 composite_independent_GO=False, publication=False, execution_eligible=False,
                 remote_version_occupancy='MAIN_ORIGINAL_FRESH_NO_TAKEOVER_CHECK_REQUIRED')
    preservation = dict(schema='exact_actual192_inverse193_r1', base_members=295, final_members=297,
                        unchanged_original_members=sum(files[n] == raw for n, raw in actual.items()),
                        inverse_members=sorted(inverse), remove_only_added_members=sorted(added),
                        complete_inverse_equal_actual192=True, old_HELD_UNKNOWN_scopes_fees_retained=True,
                        recovery='Original169 transaction durable intent/pair/preimage reconciliation; no blind retry or automatic rollback.',
                        actual192_preimage=prior)
    release = {PACKAGE: blob, META: rawmeta, 'SEMANTIC_MANIFEST.json': semantic(meta),
               'RELEASE_IDENTITY.json': encode(ident), 'BUILD_IDENTITY.json': encode(ident),
               'INSTALL_DELTA.json': encode(dict(members=delta)),
               'PRESERVATION_AND_INVERSE.json': encode(preservation),
               'COMMON_COMPAT_COMPOSITION.json': read(SNAPSHOT / 'COMMON_COMPAT_COMPOSITION.json')}
    outputs = {'release193/' + name: raw for name, raw in release.items()}
    outputs.update({'release193/package-source/' + n: raw for n, raw in files.items()})
    outputs.update({'release193/inverse/' + n: raw for n, raw in inverse.items()})
    outputs['release193/WORKER_FROM_ACTUAL192.patch'] = ''.join(difflib.unified_diff(
        actual['local_worker_client.py'].decode().splitlines(True), files['local_worker_client.py'].decode().splitlines(True),
        'actual192/local_worker_client.py', 'forward193/local_worker_client.py')).encode()
    outputs.update({'inputs/cicero-r5/' + n: data for n, data in fixed.items()})
    outputs.update({'inputs/cicero-r5-r2/' + n: data for n, data in overlay.items()})
    outputs['inputs/actual192/package.zip'] = read(SNAPSHOT / 'local-worker-client_windows_v1.1.23.192.zip', PINS['package'])
    outputs['inputs/actual192/manifest.json'] = read(SNAPSHOT / 'local-worker-client_windows_v1.1.23.192_manifest.json', PINS['manifest'])
    outputs['inputs/actual192/RELEASE_IDENTITY.json'] = read(SNAPSHOT / 'RELEASE_IDENTITY.json', PINS['release'])
    pub = dict(release)
    pub['publish_next_worker.py'] = publisher_source()
    pub['reuse/publish_worker169.py'] = read(SNAPSHOT / 'reuse/publish_worker169.py', PINS['transaction'])
    subset = encode(dict(schema='next_Worker_original_transaction_fixed_subset_r1', scope=SCOPE,
                         files=[dict(path=n, bytes=len(raw), sha256=sha(raw)) for n, raw in sorted(pub.items())]))
    pub['PUBLICATION_SUBSET_MANIFEST.json'] = subset
    pub['binding-delta-MANIFEST.json'] = subset
    supervisor = read(SNAPSHOT / 'orchestration/run_next_publication.py', 'c6d996deac2189b6908edf899672c9e70566db4d08434adcfba21b9d06228794')
    oldhub = b'/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release192-integrated-Host-FT9-r1'
    need(supervisor.count(oldhub) == 1, 'supervisor_original_stage_literal')
    supervisor = supervisor.replace(oldhub, publication.HUB_STAGE.encode(), 1).replace(
        b'worker192_original_bounded_publication_supervisor_v1', b'worker193_original_bounded_publication_supervisor_v1')
    supervisor = literal(literal(supervisor, 'PUBLISHER_SHA', sha(pub['publish_next_worker.py'])), 'SUBSET_SHA', sha(subset))
    pub['orchestration/run_next_publication.py'] = supervisor
    contract = dict(schema='worker193_original_bounded_publication_supervisor_v1', script_sha256=sha(supervisor),
                    publication_subset_manifest_sha256=sha(subset), publisher_sha256=sha(pub['publish_next_worker.py']),
                    stream_limit_bytes=2097152, main_deadline_seconds=180, normal_wait_seconds=2,
                    owned_reap_grace_seconds=5, automatic_retry=False, stderr_raw_exported=False, Main_only_execution=True)
    pub['SUPERVISOR_CONTRACT.json'] = encode(contract)
    require = deepcopy(json.loads(read(SNAPSHOT / 'PUBLICATION_REVIEW_REQUIREMENTS.json')))
    expected = require['exact_fields']
    expected.update(verdict=VERDICT, scope=SCOPE, package_sha256=ident['package_sha256'], manifest_sha256=ident['manifest_sha256'],
                    source_hash=ident['source_hash'], manifest_identity_hash=ident['manifest_identity_hash'],
                    binding_delta_manifest_sha256=sha(subset), publisher_sha256=sha(pub['publish_next_worker.py']),
                    release_identity_sha256=sha(release['RELEASE_IDENTITY.json']), orchestration_support=contract)
    require['external_source_review_required']['release_identity_sha256'] = sha(release['RELEASE_IDENTITY.json'])
    pub['PUBLICATION_REVIEW_REQUIREMENTS.json'] = encode(require)
    command = deepcopy(json.loads(read(SNAPSHOT / 'MAIN_PUBLICATION_COMMAND.json')))
    command.update(target=publication.HUB_STAGE, semantic_version=VERSION, actual192_pair_CAS=prior,
                   source_inverse='release193/inverse + exact actual192 ZIP/manifest; original transaction preimage archive',
                   executed=False, review_issued=False)
    del command['actual190_pair_CAS']
    command['argv'][2] = publication.HUB_STAGE + '/orchestration/run_next_publication.py'
    command['outer_argv_template'][2] = '--unit=MAIN_FRESH_UNIQUE_193_PUBLICATION_UNIT'
    pub['MAIN_PUBLICATION_COMMAND.json'] = encode(command)
    outputs.update({'publication193/' + n: raw for n, raw in pub.items()})
    outputs['LEGACY_MANIFEST_ALIAS_193.json'] = encode(dict(schema='original_publisher_manifest_alias193_r1',
        names=['PUBLICATION_SUBSET_MANIFEST.json', 'binding-delta-MANIFEST.json'], sha256=sha(subset), bytes=len(subset),
        distinct_regular_single_link=True, original_consumer='publish_worker169.review_binding', transaction_unchanged=True))
    modules = {}
    for n, raw in files.items():
        if n.endswith('.py'):
            name = n.removeprefix('resource191/runtime/').removesuffix('.py').replace('/', '.').removesuffix('.__init__')
            need(name not in modules, 'namespace_collision')
            modules[name] = dict(path=n, bytes=len(raw), sha256=sha(raw))
    edges = []
    for name, row in modules.items():
        for node in ast.walk(ast.parse(files[row['path']])):
            if isinstance(node, ast.Import):
                targets = [v.name for v in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ''
                if node.level:
                    parts = name.split('.') if row['path'].endswith('/__init__.py') else name.split('.')[:-1]
                    base = '.'.join(parts[:len(parts) - node.level + 1] + ([base] if base else []))
                targets = [base + '.' + v.name for v in node.names]
            else:
                continue
            for target in targets:
                resolved = target
                while resolved and resolved not in modules:
                    resolved = resolved.rpartition('.')[0]
                edges.append(dict(source=name, line=node.lineno, target=target, resolved=resolved or None,
                                  source_sha256=row['sha256'], target_sha256=modules[resolved]['sha256'] if resolved else None))
    outputs['NAMESPACE_DEPENDENCY_MAP_193.json'] = encode(dict(schema='exact193_namespace_dependency_map_r1',
        modules=modules, import_edges=edges, original_private_index_unchanged=True,
        conditional_imports_not_all_selected=True, native_loaded_receipt=False))
    outputs['CICERO_EXACT_RELEASE_BINDING_193.json'] = encode(dict(schema='actual_full193_caller_binding_r1',
        identity=ident, release_identity_sha256=sha(release['RELEASE_IDENTITY.json']),
        release_identity_path=str(ROOT / 'RELEASE_IDENTITY.json'), Worker_path=str(ROOT / 'package-source/local_worker_client.py'),
        package_path=str(ROOT / PACKAGE), external_manifest_path=str(ROOT / META), semantic_manifest_path=str(ROOT / 'SEMANTIC_MANIFEST.json'),
        publication_path=str(PUB), no_version_normalization_or_whitelist=True, independent_GO=False, published=False))
    return outputs, actual, files


TOOLING = ('OWNER.json', 'BASELINE_LOCK.json', 'prepare_baseline.py', 'assemble_forward193.py',
           'publication_definition.py', 'README.md', 'POST_FIRST_INIT_IO_WIRING_READONLY.json',
           'build_fixed193.py', 'test_fixed193.py', 'BUILD_STAMP_193.json', 'ASSEMBLY_193.md',
           'R5_NO_GO_ASSEMBLY_HOLD.json')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('build', 'verify', 'freeze'))
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.addaudithook(audit)
    need(BUILD_INPUT_STATE == 'FIXED_R5_R2_SELECTED', 'R5_SOURCE_NO_GO_WAIT_FIXED_R5_R2_NO_BUILD_OR_FREEZE')
    if args.mode == 'build' and not (HERE / 'BUILD_STAMP_193.json').exists():
        create(HERE / 'BUILD_STAMP_193.json', encode(dict(schema='one_real_UTC193_r1',
            generated_utc=datetime.now(timezone.utc).isoformat(), old_timestamp_reconstruction=False)))
    outputs, _, _ = compose()
    if args.mode == 'build':
        need(not any((HERE / n).exists() for n in outputs), 'create_only_no_partial_overwrite')
        for name, raw in outputs.items():
            create(HERE / name, raw)
    else:
        for name, raw in outputs.items():
            need(read(HERE / name) == raw, 'exact193_rebuild:' + name)
    if args.mode == 'freeze':
        tests = json.loads(read(HERE / 'AFFECTED_TEST_RESULTS_193.json'))
        need(tests['failures'] == tests['errors'] == 0 and tests['tests'] >= 20, 'actual_affected_tests_required')
        need(tests['builder_sha256'] == sha(read(HERE / 'build_fixed193.py')) and
             tests['tests_source_sha256'] == sha(read(HERE / 'test_fixed193.py')), 'tests_bind_current_tooling')
        names = sorted(set(outputs) | set(TOOLING) | {'AFFECTED_TEST_RESULTS_193.json', 'AFFECTED_TEST_OUTPUT_193.txt'})
        rows = [dict(path=n, bytes=len(read(HERE / n)), sha256=sha(read(HERE / n))) for n in names]
        manifest = encode(dict(schema='fixed193_actual192_R5_source_manifest_r1', files=rows,
                               selection='explicit_fixed_output_and_tooling_set_not_rglob'))
        create(HERE / 'MANIFEST_193.json', manifest)
        create(HERE / 'FREEZE_193.json', encode(dict(schema='fixed193_source_freeze_r1',
            UTC=json.loads(read(HERE / 'BUILD_STAMP_193.json'))['generated_utc'], manifest_sha256=sha(manifest),
            members=len(rows), release_identity_sha256=sha(outputs['release193/RELEASE_IDENTITY.json']),
            author_tests=tests['tests'], independent_GO=False, publication=False, native=False, grant=False, fees='UNKNOWN_NOT_ZERO')))
    if args.mode == 'verify' and (HERE / 'FREEZE_193.json').exists():
        raw = read(HERE / 'MANIFEST_193.json')
        need(json.loads(read(HERE / 'FREEZE_193.json'))['manifest_sha256'] == sha(raw), 'frozen_manifest')
        for row in json.loads(raw)['files']:
            need(len(read(HERE / row['path'], row['sha256'])) == row['bytes'], 'frozen_member')
    print(json.dumps(dict(mode=args.mode, identity=json.loads(outputs['release193/RELEASE_IDENTITY.json']),
                         release_identity_sha256=sha(outputs['release193/RELEASE_IDENTITY.json']), published=False)))


if __name__ == '__main__':
    main()
