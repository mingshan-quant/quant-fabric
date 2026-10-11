"""Offline actual182 plus the exact source-reviewed v5 three-member delta."""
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
BASE = HERE.parent / 'release182-preflight-diagnostic-v4-r1'
SOURCE = WORK / 'deterministic-grant-intake-20261011/cloud-d-native-directory-eof-v5-r1'
ORIGINAL_BUILDER_SHA = '9ed103911cc9306164d6dd0ef4acf2dab6047fcf613b45d70ffcd44a58579c2e'
original_path = BASE / 'build_release182.py'
for part in [*reversed(original_path.parents), original_path]:
    info = part.lstat()
    if stat.S_ISLNK(info.st_mode):
        raise ValueError('original_builder_alias')
original_raw = original_path.read_bytes()
if hashlib.sha256(original_raw).hexdigest() != ORIGINAL_BUILDER_SHA:
    raise ValueError('original_builder_changed')
original = importlib.util.module_from_spec(importlib.util.spec_from_loader('original_builder182', loader=None))
original.__file__ = str(original_path)
exec(compile(original_raw, str(original_path), 'exec', dont_inherit=True), original.__dict__)
need, sha, encode, semantic = original.need, original.sha, original.encode, original.semantic
relative, ancestors, read, methods = original.relative, original.ancestors, original.read, original.methods
SHARED180 = dict(original.SHARED180)
PACKAGE = 'local-worker-client_windows_v1.1.23.183.zip'
MANIFEST = PACKAGE.replace('.zip', '_manifest.json')
SCOPE = 'worker183_actual182_preserving_directory_eof_diagnostic_v5_r1'
OLD = {
    'worker_version': '1.1.23.182',
    'package_sha256': '0b0638db08eabb58e27b099c1aab472a6d4dff88a8d2991db7452e805d2fbfb4',
    'manifest_sha256': '950dd8fde3466f2bcaff860eb6ff9dbaa57a7bde33097bec0b5036f53a669c69',
    'manifest_identity_hash': '496e0032a199a19ecbd9f9c9ce287ce7565fdc44172cd9509f7e9efbf88c00df',
    'source_hash': '041365df7a1ccb38ca2491cd965e89e597d9f7b538f5b8d136b4ae721a9cc2ed',
}
SOURCE_MANIFEST = 'bb7a7028c131c8e58f850bb98085667e04cb9708fb63c3f4b7c32c4d68183633'
REVIEW_PATH = 'review-v5/SOURCE_REVIEW_NATIVE_DIRECTORY_EOF_V5_R1.json'
SOURCE_REVIEW = '4c8d8393d9789e3b8eb9ada019f1aeade203617c2ef55f930ae8bb77968e41d4'
DELTA_PATH = 'metadata/diagnostic-v5/INSTALL_DELTA.json'
DELTA_SHA = '7bb44a859236e7a59b31d4914889306387156cf0ac7eceb7aa29d7ac4723c7af'
CONTRACT_PATH = 'metadata/diagnostic-v5/DIAGNOSTIC_CONTRACT_FINAL.json'
CONTRACT_SHA = '4cc0b9294e58b3a82fa470d9b0592ba972254456892176fddfbacd6d361a7a5a'
BRANCH_PATH = 'integration/qf_d_ft2026_8_preflight_diagnostic_insert_v5.py'
BRANCH_SHA = '3a4a52f49d815092f603d8c769c5c014c4cb18849b1ef6fad1010bf23b58dbe6'
MODE = 'original_ft2026_8_claimed_source_preflight_v5_shared180'
QUALIFICATION_PATH = 'metadata/diagnostic-v5/SOURCE_QUALIFICATION_FINAL.json'
QUALIFICATION_SHA = 'f2353cec26236a50ecae15cf52e285db52a2553d6d4fae75309d2ea606b03771'
RECEPTION_SHA = '78cfe16e6f2394c3f1e1fb4f7dad77e7e53bd8da5d587ce73d05b8dec993b672'
ADDED = {'qf_d_ft2026_8_unadopted_preflight_v5.py',
         'qf_d_project_native_pages_diagnostic_v5.py', 'qf_d_project_readonly_diagnostic_v5.py'}
META_CHANGED = {'worker_version', 'current_worker_version', 'manifest_id', 'generated_at',
                'package_hash', 'zip_sha256', 'package_size_bytes', 'source_hash', 'download_url',
                'files', 'worker183_claimed_preflight_diagnostic'}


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
         and 'qf_d_ft2026_8_unadopted_preflight_v4' in ast.unparse(block.body[2]),
         'actual182_v4_priority_preimage')
    inserted = ast.parse(branch).body
    need(len(inserted) == 2 and isinstance(inserted[0], ast.Expr) and
         isinstance(inserted[0].value, ast.Constant) and isinstance(inserted[0].value.value, str)
         and isinstance(inserted[1], ast.If), 'fixed_docstring_and_branch_required')
    addition = textwrap.indent(branch.decode(), ' ' * anchor.col_offset)
    lines = source.splitlines(keepends=True)
    lines.insert(anchor.end_lineno, addition)
    new = ''.join(lines)
    need(new.count('VERSION = "1.1.23.182"') == 1, 'unique_VERSION')
    new = new.replace('VERSION = "1.1.23.182"', 'VERSION = "1.1.23.183"', 1)
    need(new.replace(addition, '', 1).replace('VERSION = "1.1.23.183"',
         'VERSION = "1.1.23.182"', 1) == source, 'whole_source_reversal')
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
    need(reception['manifest_sha256'] == SOURCE_MANIFEST and reception['files'] == 116
         and reception['bytes'] == 1047365 and reception['all_sha_size_gitblob_verified'] is True, 'completed_reception')
    rows = json.loads(read(SOURCE / 'MANIFEST.json', SOURCE_MANIFEST))
    need(len(rows) == 116 and sum(r['size_bytes'] for r in rows) == 1047365, 'source_inventory')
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
    need(review['verdict'] == 'LIMITED_SOURCE_GO' and review['must_fix'] == [], 'source_not_GO')
    delta, contract = json.loads(carried[DELTA_PATH]), json.loads(carried[CONTRACT_PATH])
    need(delta['actual_worker_preimage_sha256'] == OLD['source_hash'] and delta['selector'] == MODE,
         'delta_wrong_base_or_mode')
    need(delta['new_members'] == contract['producer_source_pins'], 'final_contract_member_pins')
    # Preserve the received FINAL metadata conflict; INSTALL_DELTA and actual
    # reviewed source bind v5. This is not permission to use its stale caller.
    need(contract['worker_insertion_sha256'] == original.BRANCH_SHA and
         contract['caller_contract']['params']['D_source_preflight'] == original.MODE,
         'unreviewed_contract_binding_difference')
    conflicts = [
        {'field': 'worker_insertion_sha256', 'received': contract['worker_insertion_sha256'],
         'install_and_source': BRANCH_SHA},
        {'field': 'caller_contract.params.D_source_preflight',
         'received': contract['caller_contract']['params']['D_source_preflight'],
         'install_and_source': MODE}]
    qualification = json.loads(carried[QUALIFICATION_PATH])
    need(sha(carried[QUALIFICATION_PATH]) == QUALIFICATION_SHA and
         qualification['verdict'] == 'LIMITED_SOURCE_GO' and
         qualification['non_author_review']['sha256'] == SOURCE_REVIEW and
         qualification['install_definition']['sha256'] == DELTA_SHA and
         qualification['contract']['sha256'] == CONTRACT_SHA, 'final_source_qualification')
    need(delta['actual_package_preimage_sha256'] == OLD['package_sha256'], 'delta_package_preimage')
    need(delta['worker_insertion']['source'] == BRANCH_PATH and
         delta['worker_insertion']['sha256'] == BRANCH_SHA and
         delta['worker_insertion']['size_bytes'] == len(carried[BRANCH_PATH]), 'insertion_binding')
    oldraw = read(BASE / 'local-worker-client_windows_v1.1.23.182_manifest.json', OLD['manifest_sha256'])
    oldmeta = json.loads(oldraw)
    need(sha(semantic(oldmeta)) == OLD['manifest_identity_hash'], 'base_canonical_manifest')
    oldzip = read(BASE / 'local-worker-client_windows_v1.1.23.182.zip', OLD['package_sha256'])
    with zipfile.ZipFile(io.BytesIO(oldzip)) as archive:
        infos = archive.infolist()
        pins = {r['path']: r for r in oldmeta['files']}
        need(len(infos) == len(pins) == len(oldmeta['files']) == 126, 'base_member_count')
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
        need(set(files) - set(before) == ADDED and len(files) == 129 <= 256, 'delta_not_exact3')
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
    meta.update(worker_version='V1.1.23.183', current_worker_version='V1.1.23.183',
        manifest_id='local-worker-client_windows_v1_V1.1.23.183', generated_at=stamp,
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package), source_hash=sha(worker),
        download_url='https://47.239.19.85:18080/api/package/' + PACKAGE,
        files=[{'path': n, 'size_bytes': len(raw), 'sha256': sha(raw)} for n, raw in sorted(files.items())],
        worker183_claimed_preflight_diagnostic={'scope': SCOPE, 'base_identity': OLD,
            'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
            'source_review_qualification': 'LIMITED_SOURCE_GO_NOT_PACKAGE_OR_WINDOWS_GO',
            'install_delta_sha256': DELTA_SHA, 'final_contract_sha256': CONTRACT_SHA, 'branch_sha256': BRANCH_SHA,
            'entrypoint': 'LocalWorker.execute_task after normalized_type before unchanged v4 and v3 selectors',
            'final_source_qualification_sha256': QUALIFICATION_SHA,
            'received_FINAL_contract_binding_conflicts': conflicts,
            'caller_release_status': 'NOT_AUTHORIZED_CONFLICT_REQUIRES_EXPLICIT_REVIEWED_BINDING',
            'old7427_and7463_retained_not_replayed': True, 'shared180_preserved_sha256': SHARED180,
            'adopt': False, 'grant': False, 'engine': False, 'FT_switch': False, 'Host_changes': False,
            'config_changes': False, 'native_Windows_observed': False})
    need({k for k in set(meta) | set(oldmeta) if meta.get(k) != oldmeta.get(k)} == META_CHANGED, 'manifest_scope')
    rawmanifest, canonical = encode(meta), semantic(meta)
    need(len(rawmanifest) <= 256 * 1024, 'manifest_native_read_bound')
    identity = {'worker_version': '1.1.23.183', 'scope': SCOPE, 'state': 'OFFLINE_CANDIDATE_FINAL_PACKAGE_REVIEW_PENDING',
        'package_sha256': sha(package), 'package_bytes': len(package), 'source_hash': sha(worker),
        'manifest_sha256': sha(rawmanifest), 'manifest_bytes': len(rawmanifest),
        'manifest_identity_hash': sha(canonical), 'member_count': len(files), 'base_identity': OLD,
        'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
        'install_delta_sha256': DELTA_SHA, 'final_contract_sha256': CONTRACT_SHA,
        'final_source_qualification_sha256': QUALIFICATION_SHA,
        'caller_contract_binding_conflicts': conflicts,
        'publication': False, 'dispatch': False, 'activation': 'NOT_OBSERVED_FOR_183',
        'future_Hub_version_occupancy_CAS': 'MAIN_FRESH_CHECK_REQUIRED', 'native_Windows_executed': False,
        'engine': False, 'grant': False, 'first_adopt': False}
    new_by_name = {r['install_path']: r for r in delta['new_members']}
    mapping = [{'member': n, 'action': 'ADD' if n not in before else 'REPLACE' if files[n] != before[n] else 'PRESERVE',
        'before_sha256': sha(before[n]) if n in before else None, 'sha256': sha(files[n]), 'size_bytes': len(files[n]),
        'source': str(SOURCE / new_by_name[n]['source']) if n in ADDED else
                  'exact182 + pinned v5 insertion + VERSION' if n == 'local_worker_client.py' else str(BASE / 'local-worker-client_windows_v1.1.23.182.zip') + '::' + n}
        for n in sorted(files)]
    preservation = {'base_members': len(before), 'final_members': len(files), 'byte_identical_original_members': sum(before[n] == files[n] for n in before),
        'changed_members': ['local_worker_client.py'], 'added_members': sorted(ADDED), 'removed_members': [],
        'Worker_method_count': len(methods(worker)), 'all_other_methods_AST_unchanged': True,
        'legacy_execute_task_AST_recovered': True, 'entire_worker_reversed_by_exact_insertion_and_VERSION': True,
        'v3_v4_and_shared180_cost_core_unchanged': True, 'shared180_pins': SHARED180,
        'manifest_changed_fields_only': sorted(META_CHANGED)}
    fixed = json.loads(carried['metadata/FIXED_CONFIG.json'])
    caller = contract['caller_contract']
    params = fixed['params_template']
    params['D_source_preflight'] = delta['selector']
    for key, value in caller['params'].items():
        if key == 'D_source_preflight':
            need(params[key] == MODE and value == original.MODE, 'known_received_stale_v4_selector')
        else:
            need(params[key] in value if isinstance(value, list) else params[key] == value, 'caller_contract:' + key)
    params['D_readonly_bundle_ref'].update(package_hash=sha(package), source_hash=sha(worker),
        manifest_identity_hash=sha(canonical), worker_version='1.1.23.183')
    fixed.update(qualification='ASSEMBLY_PARAMS_ONLY_CALLER_HELD_RECEIVED_FINAL_BINDING_CONFLICT',
        final_contract_sha256=CONTRACT_SHA, template_correction='Preserved received FINAL metadata unchanged; v5 selector from INSTALL_DELTA and exact reviewed runtime, two FINAL binding conflicts recorded',
        caller_authorized=False, received_FINAL_contract_binding_conflicts=conflicts,
        diagnostic_location=caller['result_location'])
    preimage = {'base_identity': OLD, 'base_zip': str(BASE / 'local-worker-client_windows_v1.1.23.182.zip'),
        'raw_manifest': 'preimage/worker182-manifest.json', 'source_preimage': 'base ZIP::local_worker_client.py',
        'no_duplicate_base_zip': True, 'no_native_state_migration': True,
        'recovery': 'Main original dual-lock/CAS publisher desired182 pair only against actual183 postimage; no automatic Windows rollback or activation claim',
        'old7427_private_result_unchanged_sha256': '108593e5ad653b41b31a68f6cf3106c3d873d659fae790ad2efea17284505c0d',
        'old7463_private_result_reference_only_sha256': 'cbe7673a819fd3828c1dc961adcce5ec4d90c199b822086c4f372d61ef6e2624'}
    origin = {'source': str(original_path), 'sha256': ORIGINAL_BUILDER_SHA,
        'directly_reused_functions': ['need', 'sha', 'encode', 'semantic', 'relative', 'ancestors', 'read', 'methods'],
        'retained_algorithms': ['create-only/no-follow ancestry guards', 'exact ZIP info preservation', 'canonical manifest', 'deterministic double composition'],
        'necessary_delta': ['actual182 preimage', 'three INSTALL_DELTA sources only', 'two-node docstring+v5 selector insertion', 'received FINAL conflict explicit; INSTALL v5 assembly params only', '183 metadata'],
        'not_invoked': 'original182 main/compose; no old source overlay or old builder output writes'}
    patch_text = ''.join(difflib.unified_diff(before['local_worker_client.py'].decode().splitlines(True),
        worker.decode().splitlines(True), fromfile='actual182/local_worker_client.py', tofile='prospective183/local_worker_client.py'))
    outputs = {PACKAGE: package, MANIFEST: rawmanifest, 'SEMANTIC_MANIFEST.json': canonical,
        'BUILD_IDENTITY.json': encode(identity), 'PRESERVATION.json': encode(preservation),
        'INSTALL_MAP.json': encode(mapping), 'PREIMAGE_INDEX.json': encode(preimage), 'BUILDER_ORIGIN.json': encode(origin),
        'FIXED_CONFIG_RELEASE_BOUND.json': encode(fixed), 'FROM_182.patch': patch_text.encode(),
        'BUILD_STAMP.json': encode({'generated_at': stamp}), 'preimage/worker182-manifest.json': oldraw}
    outputs.update({'delta/' + n: files[n] for n in sorted(ADDED | {'local_worker_client.py'})})
    return outputs, files


def main():
    need(sys.argv[1:] in ([], ['--verify-only']), 'usage: build_release183.py [--verify-only]')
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
