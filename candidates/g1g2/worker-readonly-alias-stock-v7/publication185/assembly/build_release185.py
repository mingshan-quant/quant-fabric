"""Offline actual184 plus the exact source-reviewed v7 four-member readonly stock delta."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import fcntl
import hashlib
import importlib.util
import io
import inspect
import json
import os
from pathlib import Path
import stat
import sys
import textwrap
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
WORK = HERE.parents[2]
BASE = HERE.parent / 'release184-preflight-diagnostic-v6-r1'
SOURCE = WORK / 'deterministic-grant-intake-20261011/cloud-d-readonly-alias-stock-v7-r1'
ORIGINAL_BUILDER_SHA = '87c6ed432693830e36c8fcd110694bd86b52f4c94d0fe94335ef29032a3a478d'
original_path = BASE / 'build_release184.py'
for part in [*reversed(original_path.parents), original_path]:
    info = part.lstat()
    if stat.S_ISLNK(info.st_mode):
        raise ValueError('original_builder_alias')
original_raw = original_path.read_bytes()
if hashlib.sha256(original_raw).hexdigest() != ORIGINAL_BUILDER_SHA:
    raise ValueError('original_builder_changed')
original = importlib.util.module_from_spec(importlib.util.spec_from_loader('original_builder184', loader=None))
original.__file__ = str(original_path)
exec(compile(original_raw, str(original_path), 'exec', dont_inherit=True), original.__dict__)
need, sha, encode, semantic = original.need, original.sha, original.encode, original.semantic
relative, ancestors, read, methods = original.relative, original.ancestors, original.read, original.methods
SHARED180 = dict(original.SHARED180)
PACKAGE = 'local-worker-client_windows_v1.1.23.185.zip'
MANIFEST = PACKAGE.replace('.zip', '_manifest.json')
SCOPE = 'worker185_actual184_preserving_readonly_alias_stock_v7_r1'
OLD = {
    'worker_version': '1.1.23.184',
    'package_sha256': '3d3a30154acd05cb67f98473e4d73feff6129494a17ce66ab8830b5b1de45a77',
    'manifest_sha256': 'd435513e5dc9e7e4e49e20bffe6a91501c146eeccaab34163e0d7b3916518458',
    'manifest_identity_hash': '030fec3b7ab416cbffbfa299c91cc26a6ae83d192399eceb4adc1d5e05075b9e',
    'source_hash': '51957af40747fed6bea83f1b15dba5b0c630f9586ae8cd4d16497080fdc333f2',
}
SOURCE_MANIFEST = 'dc14f541223c61b15161cd6bae8a5342ae4e0a424f27901e6606e8b0b6c5c416'
REVIEW_PATH = 'review/native-v7/SOURCE_REVIEW_FINAL_R3.json'
SOURCE_REVIEW = 'bc98538c4ebca18d661f7f57cc6a61a5bbf17beaf8478d3a74905a1e1fff816d'
DELTA_PATH = 'metadata/diagnostic-v7/INSTALL_DELTA.json'
DELTA_SHA = '80af32aaf8460bd4e26401ab6fd3525d09d1f70c8f296f2aaf0ecefcfdf01c1b'
CONTRACT_PATH = 'metadata/diagnostic-v7/DIAGNOSTIC_CONTRACT_FINAL.json'
CONTRACT_SHA = '22cc268909adc16b4c812448c4b766a147a9c2058b29235ae2975fc4c064abd8'
BRANCH_PATH = 'integration/qf_d_ft2026_8_preflight_diagnostic_insert_v7.py'
BRANCH_SHA = '46dc5123ea4d4092a402c5f8b74068f6b197d8df5a4f29d5512a608fdd1d15d1'
MODE = 'original_ft2026_8_claimed_source_preflight_v7_shared180'
RECEPTION_SHA = '5ffaa69503901f4d075b840f30eb49ace5c53833addf71067ce0d13c06e0750c'
ADDED = {'qf_d_ft2026_8_unadopted_preflight_v7.py',
         'qf_d_project_native_pages_diagnostic_v7.py', 'qf_d_project_readonly_diagnostic_v7.py',
         'qf_d_readonly_alias_inventory_v1.py'}
META_CHANGED = {'worker_version', 'current_worker_version', 'manifest_id', 'generated_at',
                'package_hash', 'zip_sha256', 'package_size_bytes', 'source_hash', 'download_url',
                'files', 'worker185_claimed_preflight_diagnostic'}


def create(path, raw):
    need(path.is_relative_to(HERE) and 'main-transport' not in path.relative_to(HERE).parts,
         'outside_builder_write_surface')
    ancestors(path)
    need(not path.exists() and not path.is_symlink(), 'create_only:' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    ancestors(path)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, 'wb') as target:
        target.write(raw)
        target.flush()
        os.fsync(target.fileno())


def insert_branch(raw, branch):
    need(sha(raw) == OLD['source_hash'] and sha(branch) == BRANCH_SHA, 'exact_preimage_and_branch_required')
    source = raw.decode()
    method = methods(raw)['execute_task']
    block = next(n for n in method.body if isinstance(n, ast.Try))
    anchor = block.body[0]
    need(isinstance(anchor, ast.Assign) and ast.unparse(anchor.targets[0]) == 'normalized_type', 'dispatch_anchor')
    need(isinstance(block.body[1], ast.Expr) and isinstance(block.body[2], ast.If)
         and 'qf_d_ft2026_8_unadopted_preflight_v6' in ast.unparse(block.body[2]),
         'actual184_v6_priority_preimage')
    inserted = ast.parse(branch).body
    need(len(inserted) == 2 and isinstance(inserted[0], ast.Expr) and
         isinstance(inserted[0].value, ast.Constant) and isinstance(inserted[0].value.value, str)
         and isinstance(inserted[1], ast.If), 'fixed_docstring_and_branch_required')
    addition = textwrap.indent(branch.decode(), ' ' * anchor.col_offset)
    lines = source.splitlines(keepends=True)
    lines.insert(anchor.end_lineno, addition)
    new = ''.join(lines)
    need(new.count('VERSION = "1.1.23.184"') == 1, 'unique_VERSION')
    new = new.replace('VERSION = "1.1.23.184"', 'VERSION = "1.1.23.185"', 1)
    need(new.replace(addition, '', 1).replace('VERSION = "1.1.23.185"',
         'VERSION = "1.1.23.184"', 1) == source, 'whole_source_reversal')
    updated = methods(new)['execute_task']
    body = next(n for n in updated.body if isinstance(n, ast.Try)).body
    need(ast.dump(body[2]) == ast.dump(inserted[1]) and isinstance(body[1], ast.Expr)
         and inspect.cleandoc(body[1].value.value) == inspect.cleandoc(inserted[0].value.value), 'insertion_AST')
    del body[1:3]
    need(ast.dump(updated) == ast.dump(method), 'old_execute_task_AST_changed')
    before, after = methods(raw), methods(new)
    need(before.keys() == after.keys() and all(ast.dump(before[n]) == ast.dump(after[n])
         for n in before if n != 'execute_task'), 'other_Worker_methods_changed')
    return new.encode()


def compose(stamp):
    need(datetime.fromisoformat(stamp).utcoffset() is not None, 'aware_build_time')
    reception = json.loads(read(SOURCE / 'MAIN_RECEPTION.json', RECEPTION_SHA))
    need(reception['manifest_sha256'] == SOURCE_MANIFEST and reception['files'] == 252
         and reception['bytes'] == 2047272 and reception['every_size_sha256_git_blob_matches'] is True, 'completed_reception')
    rows = json.loads(read(SOURCE / 'MANIFEST.json', SOURCE_MANIFEST))
    need(len(rows) == 252 and sum(r['size_bytes'] for r in rows) == 2047272, 'source_inventory')
    carried = {}
    for row in rows:
        name = str(relative(row['path']))
        need(name not in carried, 'duplicate_source_path')
        raw = read(SOURCE / name, row['sha256'])
        need(len(raw) == row['size_bytes'], 'source_size')
        need(hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == row['git_blob_sha1'],
             'source_gitblob')
        carried[name] = raw
    for name, pin in ((REVIEW_PATH, SOURCE_REVIEW), (DELTA_PATH, DELTA_SHA),
                      (CONTRACT_PATH, CONTRACT_SHA), (BRANCH_PATH, BRANCH_SHA)):
        need(sha(carried[name]) == pin, 'fixed_contract_or_review_changed:' + name)
    review = json.loads(carried[REVIEW_PATH])
    need(review['verdict'] == 'LIMITED_READONLY_SOURCE_GO' and review['must_fix'] == [], 'source_not_GO')
    delta, contract = json.loads(carried[DELTA_PATH]), json.loads(carried[CONTRACT_PATH])
    preimage = contract['assembly_preimage_reported_by_Main']
    need(preimage['worker_version'] == OLD['worker_version'] and
         preimage['runtime_source_hash'] == OLD['source_hash'] and
         preimage['package_hash'] == OLD['package_sha256'] and
         preimage['manifest_identity_hash'] == OLD['manifest_identity_hash'], 'actual184_contract_preimage')
    need(delta['new_members'] == contract['producer_source_pins'] and
         contract['worker_insertion_sha256'] == BRANCH_SHA and
         contract['caller_contract']['params']['D_source_preflight'] == MODE and
         contract['caller_contract']['D_project_observer_mode_source_sha256'] ==
         next(r['sha256'] for r in delta['new_members'] if r['install_path'] ==
              'qf_d_ft2026_8_unadopted_preflight_v7.py'), 'final_contract_bindings')
    reviewed_metadata = {r['sha256'] for r in review['evidence']}
    reviewed_sources = {r['candidate_path'].rsplit('/', 1)[-1]: r for r in review['sources']}
    need(CONTRACT_SHA in reviewed_metadata and DELTA_SHA in reviewed_metadata
         and delta['shared_modules_replaced'] == [], 'review_install_binding')
    for row in delta['new_members'] + [delta['insertion']]:
        r = reviewed_sources[row['install_path']]
        need((r['sha256'], r['size_bytes']) == (row['sha256'], row['size_bytes']),
             'source_review_member_binding')
    insertion = delta['insertion']
    need(insertion['source'] == BRANCH_PATH and insertion['sha256'] == BRANCH_SHA
         and insertion['size_bytes'] == len(carried[BRANCH_PATH]), 'exact_insertion_source_mapping')
    mapping_note = {'declared_source': insertion['source'], 'actual_source': BRANCH_PATH,
        'sha256': BRANCH_SHA, 'size_bytes': len(carried[BRANCH_PATH]),
        'resolution': 'EXACT_DECLARED_INTEGRATION_PATH', 'source_original_modified': False}
    oldraw = read(BASE / 'local-worker-client_windows_v1.1.23.184_manifest.json', OLD['manifest_sha256'])
    oldmeta = json.loads(oldraw)
    need(sha(semantic(oldmeta)) == OLD['manifest_identity_hash'], 'base_canonical_manifest')
    oldzip = read(BASE / 'local-worker-client_windows_v1.1.23.184.zip', OLD['package_sha256'])
    with zipfile.ZipFile(io.BytesIO(oldzip)) as archive:
        infos = archive.infolist()
        pins = {r['path']: r for r in oldmeta['files']}
        need(len(infos) == len(pins) == len(oldmeta['files']) == 132, 'base_member_count')
        before = {}
        for info in infos:
            name = str(relative(info.filename))
            need(name not in before and not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16), 'base_alias')
            raw = archive.read(name)
            need(len(raw) == pins[name]['size_bytes'] and sha(raw) == pins[name]['sha256'], 'base_member_pin')
            before[name] = raw
        need(set(before) == set(pins), 'base_inventory')
        files = dict(before)
        for row in delta['new_members']:
            name = str(relative(row['install_path']))
            raw = carried[row['source']]
            need(name not in before and name not in files and sha(raw) == row['sha256']
                 and len(raw) == row['size_bytes'], 'new_member_binding')
            files[name] = raw
        files['local_worker_client.py'] = worker = insert_branch(before['local_worker_client.py'], carried[BRANCH_PATH])
        need(set(files) - set(before) == ADDED and len(files) == 136 <= 256, 'delta_not_exact4')
        need({n for n in before if before[n] != files[n]} == {'local_worker_client.py'}, 'original_bytes_changed')
        for name, pin in SHARED180.items():
            need(sha(files[name]) == pin and files[name] == before[name], 'shared_guard_changed:' + name)
        for name in ADDED | {'local_worker_client.py'}:
            compile(files[name], name, 'exec', dont_inherit=True)
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as target:
            target.comment = archive.comment
            for info in infos:
                target.writestr(copy.copy(info), files[info.filename])
            for name in sorted(ADDED):
                info = zipfile.ZipInfo(name, infos[0].date_time)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                target.writestr(info, files[name])
    package = output.getvalue()
    meta = copy.deepcopy(oldmeta)
    meta.update(worker_version='V1.1.23.185', current_worker_version='V1.1.23.185',
        manifest_id='local-worker-client_windows_v1_V1.1.23.185', generated_at=stamp,
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package), source_hash=sha(worker),
        download_url='https://47.239.19.85:18080/api/package/' + PACKAGE,
        files=[{'path': n, 'size_bytes': len(raw), 'sha256': sha(raw)} for n, raw in sorted(files.items())],
        worker185_claimed_preflight_diagnostic={'scope': SCOPE, 'base_identity': OLD,
            'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
            'source_review_qualification': 'LIMITED_READONLY_SOURCE_GO_NOT_PACKAGE_OR_WINDOWS_GO',
            'install_delta_sha256': DELTA_SHA, 'final_contract_sha256': CONTRACT_SHA, 'branch_sha256': BRANCH_SHA,
            'entrypoint': 'LocalWorker.execute_task after normalized_type before unchanged v6/v5/v4/v3 selectors',
            'insertion_source_mapping': mapping_note,
            'caller_release_status': 'PARAMS_BOUND_NATIVE_ACTIVATION_AND_INDEPENDENT_CALLER_REVIEW_PENDING',
            'old7427_7463_7493_7523_retained_not_replayed': True, 'shared180_preserved_sha256': SHARED180,
            'adopt': False, 'grant': False, 'engine': False, 'FT_switch': False, 'Host_changes': False,
            'config_changes': False, 'native_Windows_observed': False})
    need({k for k in set(meta) | set(oldmeta) if meta.get(k) != oldmeta.get(k)} == META_CHANGED, 'manifest_scope')
    rawmanifest, canonical = encode(meta), semantic(meta)
    need(len(rawmanifest) <= 256 * 1024, 'manifest_native_read_bound')
    identity = {'worker_version': '1.1.23.185', 'scope': SCOPE, 'state': 'OFFLINE_CANDIDATE_FINAL_PACKAGE_REVIEW_PENDING',
        'package_sha256': sha(package), 'package_bytes': len(package), 'source_hash': sha(worker),
        'manifest_sha256': sha(rawmanifest), 'manifest_bytes': len(rawmanifest),
        'manifest_identity_hash': sha(canonical), 'member_count': len(files), 'base_identity': OLD,
        'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
        'install_delta_sha256': DELTA_SHA, 'final_contract_sha256': CONTRACT_SHA,
        'insertion_source_mapping': mapping_note,
        'publication': False, 'dispatch': False, 'activation': 'NOT_OBSERVED_FOR_185',
        'future_Hub_version_occupancy_CAS': 'MAIN_FRESH_CHECK_REQUIRED', 'native_Windows_executed': False,
        'engine': False, 'grant': False, 'first_adopt': False}
    new_by_name = {r['install_path']: r for r in delta['new_members']}
    mapping = [{'member': n, 'action': 'ADD' if n not in before else 'REPLACE' if files[n] != before[n] else 'PRESERVE',
        'before_sha256': sha(before[n]) if n in before else None, 'sha256': sha(files[n]), 'size_bytes': len(files[n]),
        'source': str(SOURCE / new_by_name[n]['source']) if n in ADDED else
                  'exact184 + pinned v7 insertion + VERSION' if n == 'local_worker_client.py' else str(BASE / 'local-worker-client_windows_v1.1.23.184.zip') + '::' + n}
        for n in sorted(files)]
    preservation = {'base_members': len(before), 'final_members': len(files), 'byte_identical_original_members': sum(before[n] == files[n] for n in before),
        'changed_members': ['local_worker_client.py'], 'added_members': sorted(ADDED), 'removed_members': [],
        'Worker_method_count': len(methods(worker)), 'all_other_methods_AST_unchanged': True,
        'legacy_execute_task_AST_recovered': True, 'entire_worker_reversed_by_exact_insertion_and_VERSION': True,
        'v3_v4_v5_v6_and_shared180_cost_core_unchanged': True, 'shared180_pins': SHARED180,
        'manifest_changed_fields_only': sorted(META_CHANGED)}
    fixed = json.loads(read(BASE / 'FIXED_CONFIG_RELEASE_BOUND.json',
        '4476c16a956ddf68b291cd319b4f566ae27de05ae83ac96a36d75997a05a277b'))
    caller = contract['caller_contract']
    params = fixed['params_template']
    params['D_source_preflight'] = MODE
    for key, value in caller['params'].items():
        need(params[key] in value if isinstance(value, list) else params[key] == value, 'caller_contract:' + key)
    params['D_readonly_bundle_ref'].update(package_hash=sha(package), source_hash=sha(worker),
        manifest_identity_hash=sha(canonical), worker_version='1.1.23.185')
    fixed.update(qualification='ASSEMBLY_PARAMS_ONLY_NOT_CALLER_OR_NATIVE_AUTHORITY',
        final_contract_sha256=CONTRACT_SHA, insertion_source_mapping=mapping_note,
        caller_authorized=False, diagnostic_location=caller['result_location'],
        D_project_observer_mode_source_sha256=caller['D_project_observer_mode_source_sha256'])
    preimage = {'base_identity': OLD, 'base_zip': str(BASE / 'local-worker-client_windows_v1.1.23.184.zip'),
        'raw_manifest': 'preimage/worker184-manifest.json', 'source_preimage': 'base ZIP::local_worker_client.py',
        'no_duplicate_base_zip': True, 'no_native_state_migration': True,
        'recovery': 'Main original dual-lock/CAS publisher desired184 pair only against actual185 postimage; no automatic Windows rollback or activation claim',
        'old7427_private_result_unchanged_sha256': '108593e5ad653b41b31a68f6cf3106c3d873d659fae790ad2efea17284505c0d',
        'old7463_private_result_reference_only_sha256': 'cbe7673a819fd3828c1dc961adcce5ec4d90c199b822086c4f372d61ef6e2624',
        'old7523_reference': {'source': str(SOURCE / CONTRACT_PATH),
            'sha256': CONTRACT_SHA, 'commits': [7520, 7522, 7523],
            'predicate': 'native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN',
            'raw_failure_locally_verified': False, 'retained_not_replayed': True}}
    origin = {'source': str(original_path), 'sha256': ORIGINAL_BUILDER_SHA,
        'directly_reused_functions': ['need', 'sha', 'encode', 'semantic', 'relative', 'ancestors', 'read', 'methods'],
        'retained_algorithms': ['create-only/no-follow ancestry guards', 'exact ZIP info preservation', 'canonical manifest', 'deterministic double composition'],
        'necessary_delta': ['actual184 preimage', 'four INSTALL_DELTA sources only', 'two-node docstring+v7 selector insertion', 'exact INSTALL integration path and final v7 caller bindings agree', '185 metadata'],
        'not_invoked': 'original184 main/compose; no old source overlay or old builder output writes'}
    patch_text = ''.join(difflib.unified_diff(before['local_worker_client.py'].decode().splitlines(True),
        worker.decode().splitlines(True), fromfile='actual184/local_worker_client.py', tofile='prospective185/local_worker_client.py'))
    outputs = {PACKAGE: package, MANIFEST: rawmanifest, 'SEMANTIC_MANIFEST.json': canonical,
        'BUILD_IDENTITY.json': encode(identity), 'PRESERVATION.json': encode(preservation),
        'INSTALL_MAP.json': encode(mapping), 'PREIMAGE_INDEX.json': encode(preimage), 'BUILDER_ORIGIN.json': encode(origin),
        'FIXED_CONFIG_RELEASE_BOUND.json': encode(fixed), 'FROM_184.patch': patch_text.encode(),
        'SOURCE_PATH_MAPPING.json': encode(mapping_note),
        'BUILD_STAMP.json': encode({'generated_at': stamp}), 'preimage/worker184-manifest.json': oldraw}
    outputs.update({'delta/' + n: files[n] for n in sorted(ADDED | {'local_worker_client.py'})})
    return outputs, files


def main():
    need(sys.argv[1:] in ([], ['--verify-only']), 'usage: build_release185.py [--verify-only]')
    if sys.argv[1:]:
        outputs, _ = compose(json.loads(read(HERE / 'BUILD_STAMP.json'))['generated_at'])
        for name, raw in outputs.items():
            need(read(HERE / name) == raw, 'rebuild_mismatch:' + name)
        print(json.dumps({'verified_generated_files': len(outputs), 'write': False, 'package_sha256': sha(outputs[PACKAGE])}))
        return
    ancestors(HERE / 'build.lock')
    fd = os.open(HERE / 'build.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w'):
        info = os.fstat(fd)
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'build_lock_not_private_file')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stamp = datetime.now(timezone.utc).isoformat()
        outputs, files = compose(stamp)
        repeat, repeated = compose(stamp)
        need(outputs == repeat and files == repeated, 'nonreproducible_build')
        for name in outputs:
            ancestors(HERE / name)
            need(not (HERE / name).exists() and not (HERE / name).is_symlink(), 'existing_output:' + name)
        for name, raw in outputs.items():
            create(HERE / name, raw)
        print(outputs['BUILD_IDENTITY.json'].decode())


if __name__ == '__main__':
    main()
