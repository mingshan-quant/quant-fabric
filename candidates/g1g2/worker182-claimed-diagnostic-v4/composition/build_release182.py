"""Offline actual181 plus exactly the three source-reviewed v4 diagnostic files."""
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
BASE = HERE.parent / 'release181-preflight-preparation-r3'
SOURCE = WORK / 'deterministic-grant-intake-20261011/cloud-d-claimed-preflight-diagnostic-v4-r1'
ORIGINAL_BUILDER_SHA = 'bfd645a2fa78771b795d53e894e25fdde3460b5bb34fac76109ea782c448a19f'
original_path = BASE / 'build_release181.py'
for part in [*reversed(original_path.parents), original_path]:
    info = part.lstat()
    if stat.S_ISLNK(info.st_mode):
        raise ValueError('original_builder_alias')
original_raw = original_path.read_bytes()
if hashlib.sha256(original_raw).hexdigest() != ORIGINAL_BUILDER_SHA:
    raise ValueError('original_builder_changed')
original = importlib.util.module_from_spec(importlib.util.spec_from_loader('original_builder181', loader=None))
original.__file__ = str(original_path)
exec(compile(original_raw, str(original_path), 'exec', dont_inherit=True), original.__dict__)
need, sha, encode, semantic = original.need, original.sha, original.encode, original.semantic
relative, ancestors, read, methods = original.relative, original.ancestors, original.read, original.methods
SHARED180 = dict(original.SHARED180)
PACKAGE = 'local-worker-client_windows_v1.1.23.182.zip'
MANIFEST = PACKAGE.replace('.zip', '_manifest.json')
SCOPE = 'worker182_actual181_preserving_claimed_diagnostic_v4_r1'
OLD = {
    'worker_version': '1.1.23.181',
    'package_sha256': 'b4a4af459252a17a7e77f0631370e9f4324ec431d4968e818b8d3d810b4d9b82',
    'manifest_sha256': '0c5e46a96f8879e93c0a35a3c0b7d7708b9fab5bb1fb3db0eaea362ee800666b',
    'manifest_identity_hash': 'b62ba1d5b2c2d7b9d01cb6dd82cd7ccd1747204f38546b6a0eb1d8971db691fb',
    'source_hash': 'ea7ef0f21e065c41fc1c29f6f3f1be8b546b3d7197df78ef3f36e67d7ca848f7',
}
SOURCE_MANIFEST = 'd9c5f1ae99c369194c7417ae3681a94d984c7a0b83672dfbd17acda3d8104295'
REVIEW_PATH = 'review/SOURCE_REVIEW_CLAIMED_DIAGNOSTIC_V4_R1.json'
SOURCE_REVIEW = '4d2c2278ae5e09092e09b4cd356826b48dfd1a53ffbdcdb6317db6b703e7acf6'
DELTA_PATH = 'metadata/diagnostic-v4/INSTALL_DELTA.json'
DELTA_SHA = '2a23c5dc99c6254ae93a2e4eb3659fa2236728e655fc46eec3239ae5942b3c68'
CONTRACT_PATH = 'metadata/diagnostic-v4/DIAGNOSTIC_CONTRACT_FINAL.json'
CONTRACT_SHA = 'e0c0a932bbbe5da1f6923b4497c1b870308717c977bf71a7018556e2430e81c2'
BRANCH_PATH = 'integration/qf_d_ft2026_8_preflight_diagnostic_insert_v4.py'
BRANCH_SHA = '926faf1a2a822d0391266b487b539df84611aba5eca8eee5306d2de08046eaf6'
MODE = 'original_ft2026_8_claimed_source_preflight_v4_shared180'
ADDED = {'qf_d_ft2026_8_unadopted_preflight_v4.py',
         'qf_d_project_native_pages_diagnostic_v4.py', 'qf_d_project_readonly_diagnostic_v4.py'}
META_CHANGED = {'worker_version', 'current_worker_version', 'manifest_id', 'generated_at',
                'package_hash', 'zip_sha256', 'package_size_bytes', 'source_hash', 'download_url',
                'files', 'worker182_claimed_preflight_diagnostic'}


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
    need(isinstance(block.body[1], ast.If) and 'qf_d_ft2026_8_unadopted_preflight_v3' in ast.unparse(block.body[1]),
         'actual181_v3_priority_preimage')
    inserted = ast.parse(branch).body
    need(len(inserted) == 2 and isinstance(inserted[0], ast.Expr) and
         isinstance(inserted[0].value, ast.Constant) and isinstance(inserted[0].value.value, str)
         and isinstance(inserted[1], ast.If), 'fixed_docstring_and_branch_required')
    addition = textwrap.indent(branch.decode(), ' ' * anchor.col_offset)
    lines = source.splitlines(keepends=True)
    lines.insert(anchor.end_lineno, addition)
    new = ''.join(lines)
    need(new.count('VERSION = "1.1.23.181"') == 1, 'unique_VERSION')
    new = new.replace('VERSION = "1.1.23.181"', 'VERSION = "1.1.23.182"', 1)
    need(new.replace(addition, '', 1).replace('VERSION = "1.1.23.182"',
         'VERSION = "1.1.23.181"', 1) == source, 'whole_source_reversal')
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
    rows = json.loads(read(SOURCE / 'MANIFEST.json', SOURCE_MANIFEST))
    need(len(rows) == 83 and sum(r['size_bytes'] for r in rows) == 808507, 'source_inventory')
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
    need(delta['new_members'] == contract['producer_source_pins'] and
         contract['worker_insertion_sha256'] == BRANCH_SHA, 'final_contract_pins')
    need(delta['worker_insertion']['path'] == BRANCH_PATH and
         delta['worker_insertion']['sha256'] == BRANCH_SHA and
         delta['worker_insertion']['size_bytes'] == len(carried[BRANCH_PATH]), 'insertion_binding')
    oldraw = read(BASE / 'local-worker-client_windows_v1.1.23.181_manifest.json', OLD['manifest_sha256'])
    oldmeta = json.loads(oldraw)
    need(sha(semantic(oldmeta)) == OLD['manifest_identity_hash'], 'base_canonical_manifest')
    oldzip = read(BASE / 'local-worker-client_windows_v1.1.23.181.zip', OLD['package_sha256'])
    with zipfile.ZipFile(io.BytesIO(oldzip)) as archive:
        infos = archive.infolist()
        pins = {r['path']: r for r in oldmeta['files']}
        need(len(infos) == len(pins) == len(oldmeta['files']) == 123, 'base_member_count')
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
        need(set(files) - set(before) == ADDED and len(files) == 126 <= 256, 'delta_not_exact3')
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
    meta.update(worker_version='V1.1.23.182', current_worker_version='V1.1.23.182',
        manifest_id='local-worker-client_windows_v1_V1.1.23.182', generated_at=stamp,
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package), source_hash=sha(worker),
        download_url='https://47.239.19.85:18080/api/package/' + PACKAGE,
        files=[{'path': n, 'size_bytes': len(raw), 'sha256': sha(raw)} for n, raw in sorted(files.items())],
        worker182_claimed_preflight_diagnostic={'scope': SCOPE, 'base_identity': OLD,
            'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
            'source_review_qualification': 'LIMITED_SOURCE_GO_NOT_PACKAGE_OR_WINDOWS_GO',
            'install_delta_sha256': DELTA_SHA, 'final_contract_sha256': CONTRACT_SHA, 'branch_sha256': BRANCH_SHA,
            'entrypoint': 'LocalWorker.execute_task after normalized_type before unchanged v3 selector',
            'old7427_retained_not_replayed': True, 'shared180_preserved_sha256': SHARED180,
            'adopt': False, 'grant': False, 'engine': False, 'FT_switch': False, 'Host_changes': False,
            'config_changes': False, 'native_Windows_observed': False})
    need({k for k in set(meta) | set(oldmeta) if meta.get(k) != oldmeta.get(k)} == META_CHANGED, 'manifest_scope')
    rawmanifest, canonical = encode(meta), semantic(meta)
    need(len(rawmanifest) <= 256 * 1024, 'manifest_native_read_bound')
    identity = {'worker_version': '1.1.23.182', 'scope': SCOPE, 'state': 'OFFLINE_CANDIDATE_FINAL_PACKAGE_REVIEW_PENDING',
        'package_sha256': sha(package), 'package_bytes': len(package), 'source_hash': sha(worker),
        'manifest_sha256': sha(rawmanifest), 'manifest_bytes': len(rawmanifest),
        'manifest_identity_hash': sha(canonical), 'member_count': len(files), 'base_identity': OLD,
        'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
        'install_delta_sha256': DELTA_SHA, 'final_contract_sha256': CONTRACT_SHA,
        'publication': False, 'dispatch': False, 'activation': 'NOT_OBSERVED_FOR_182',
        'future_Hub_version_occupancy_CAS': 'MAIN_FRESH_CHECK_REQUIRED', 'native_Windows_executed': False,
        'engine': False, 'grant': False, 'first_adopt': False}
    new_by_name = {r['install_path']: r for r in delta['new_members']}
    mapping = [{'member': n, 'action': 'ADD' if n not in before else 'REPLACE' if files[n] != before[n] else 'PRESERVE',
        'before_sha256': sha(before[n]) if n in before else None, 'sha256': sha(files[n]), 'size_bytes': len(files[n]),
        'source': str(SOURCE / new_by_name[n]['source']) if n in ADDED else
                  'exact181 + pinned insertion + VERSION' if n == 'local_worker_client.py' else str(BASE / 'local-worker-client_windows_v1.1.23.181.zip') + '::' + n}
        for n in sorted(files)]
    preservation = {'base_members': 123, 'final_members': 126, 'byte_identical_original_members': 122,
        'changed_members': ['local_worker_client.py'], 'added_members': sorted(ADDED), 'removed_members': [],
        'Worker_method_count': len(methods(worker)), 'all_other_methods_AST_unchanged': True,
        'legacy_execute_task_AST_recovered': True, 'entire_worker_reversed_by_exact_insertion_and_VERSION': True,
        'v3_and_shared180_cost_core_unchanged': True, 'shared180_pins': SHARED180,
        'manifest_changed_fields_only': sorted(META_CHANGED)}
    fixed = json.loads(carried['metadata/FIXED_CONFIG.json'])
    caller = contract['caller_contract']
    params = fixed['params_template']
    params['D_source_preflight'] = caller['params']['D_source_preflight']
    for key, value in caller['params'].items():
        need(params[key] in value if isinstance(value, list) else params[key] == value, 'caller_contract:' + key)
    params['D_readonly_bundle_ref'].update(package_hash=sha(package), source_hash=sha(worker),
        manifest_identity_hash=sha(canonical), worker_version='1.1.23.182')
    fixed.update(qualification='PARAMETERS_ONLY_NO_TASK_CLAIM_ACTIVATION_OR_AUTHORITY',
        final_contract_sha256=CONTRACT_SHA, template_correction='Preserved upstream v3 template; derived v4 selector from FINAL caller contract',
        diagnostic_location=caller['result_location'])
    preimage = {'base_identity': OLD, 'base_zip': str(BASE / 'local-worker-client_windows_v1.1.23.181.zip'),
        'raw_manifest': 'preimage/worker181-manifest.json', 'source_preimage': 'base ZIP::local_worker_client.py',
        'no_duplicate_base_zip': True, 'no_native_state_migration': True,
        'recovery': 'Main original dual-lock/CAS publisher desired181 pair only against actual182 postimage; no automatic Windows rollback or activation claim',
        'old7427_private_result_unchanged_sha256': '108593e5ad653b41b31a68f6cf3106c3d873d659fae790ad2efea17284505c0d'}
    origin = {'source': str(original_path), 'sha256': ORIGINAL_BUILDER_SHA,
        'directly_reused_functions': ['need', 'sha', 'encode', 'semantic', 'relative', 'ancestors', 'read', 'methods'],
        'retained_algorithms': ['create-only/no-follow ancestry guards', 'exact ZIP info preservation', 'canonical manifest', 'deterministic double composition'],
        'necessary_delta': ['actual181 preimage', 'three INSTALL_DELTA sources only', 'two-node docstring+v4 selector insertion', 'FINAL v4 params', '182 metadata'],
        'not_invoked': 'original181 main/compose; no old source overlay or old builder output writes'}
    patch_text = ''.join(difflib.unified_diff(before['local_worker_client.py'].decode().splitlines(True),
        worker.decode().splitlines(True), fromfile='actual181/local_worker_client.py', tofile='prospective182/local_worker_client.py'))
    outputs = {PACKAGE: package, MANIFEST: rawmanifest, 'SEMANTIC_MANIFEST.json': canonical,
        'BUILD_IDENTITY.json': encode(identity), 'PRESERVATION.json': encode(preservation),
        'INSTALL_MAP.json': encode(mapping), 'PREIMAGE_INDEX.json': encode(preimage), 'BUILDER_ORIGIN.json': encode(origin),
        'FIXED_CONFIG_RELEASE_BOUND.json': encode(fixed), 'FROM_181.patch': patch_text.encode(),
        'BUILD_STAMP.json': encode({'generated_at': stamp}), 'preimage/worker181-manifest.json': oldraw}
    outputs.update({'delta/' + n: files[n] for n in sorted(ADDED | {'local_worker_client.py'})})
    return outputs, files


def main():
    need(sys.argv[1:] in ([], ['--verify-only']), 'usage: build_release182.py [--verify-only]')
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
